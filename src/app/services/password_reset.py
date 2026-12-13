"""Requesting, checking and completing password resets."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.email import EmailSender
from app.errors import ApiError
from app.models import PasswordResetToken, UserAccount
from app.schemas.user_accounts import UserAccountStatus
from app.services import sessions
from app.services.invitations import password_reset_url
from app.services.login_attempts import clear_failures
from app.services.passwords import check_password_allowed, hash_password
from app.services.user_accounts import is_deleted

RESET_LIFETIME = timedelta(minutes=30)
RESET_RESEND_INTERVAL = timedelta(seconds=60)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _is_eligible(db: Session, user: UserAccount) -> bool:
    return (
        user.password_hash is not None
        and user.status == UserAccountStatus.ACTIVE
        and not is_deleted(db, user)
    )


def _replace_open_tokens(db: Session, user_id: UUID) -> None:
    db.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.user_id == user_id,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.replaced_at.is_(None),
        )
        .values(replaced_at=datetime.now(UTC))
    )


def request_reset(db: Session, email: str, sender: EmailSender) -> None:
    """Email a reset link when the email belongs to an account that can log in.

    An account can log in when it has a password, is active and is not deleted.
    A link replaces the account's earlier open links and lasts 30 minutes.
    Requests within 60 seconds of the last link send nothing and leave that link
    unchanged. Anything else does nothing, so the caller cannot tell whether the
    email is registered. Flushes, never commits.
    """
    user = db.scalars(
        select(UserAccount)
        .where(UserAccount.email == email.strip().lower())
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()
    if user is None or not _is_eligible(db, user):
        return
    now = datetime.now(UTC)
    last_created = db.scalar(
        select(PasswordResetToken.created_at)
        .where(PasswordResetToken.user_id == user.id)
        .order_by(PasswordResetToken.created_at.desc())
        .limit(1)
    )
    if last_created is not None and now < last_created + RESET_RESEND_INTERVAL:
        return
    _replace_open_tokens(db, user.id)
    token = secrets.token_urlsafe(32)
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=_hash(token),
            created_at=now,
            expires_at=now + RESET_LIFETIME,
        )
    )
    db.flush()
    sender.send_password_reset_link(user.email, password_reset_url(token))


def _open_token(db: Session, token: str) -> tuple[PasswordResetToken, UserAccount]:
    row = db.scalars(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == _hash(token))
        .execution_options(populate_existing=True)
    ).one_or_none()
    user = row and db.get(UserAccount, row.user_id)
    if user is None or not _is_eligible(db, user):
        raise ApiError(404, "PASSWORD_RESET_NOT_FOUND")
    if row.used_at is not None or row.replaced_at is not None:
        raise ApiError(409, "PASSWORD_RESET_USED")
    if row.expires_at <= datetime.now(UTC):
        raise ApiError(409, "PASSWORD_RESET_EXPIRED")
    return row, user


def preview_reset(db: Session, token: str) -> str:
    """Return the email of the account a reset link belongs to.

    Raises 404 PASSWORD_RESET_NOT_FOUND for an unknown link or an account that
    can no longer log in, 409 PASSWORD_RESET_USED for a link already used or
    replaced, then 409 PASSWORD_RESET_EXPIRED for an old link.
    """
    _, user = _open_token(db, token)
    return user.email


def reset_password(db: Session, token: str, new_password: str) -> None:
    """Set a new password with a reset link, ending every session of the account.

    Raises the same errors as `preview_reset`, then 422 PASSWORD_TOO_COMMON for
    a guessable password; a refusal consumes nothing. The link is used up, the
    account's other open links are replaced, its failed logins are forgotten and
    its email counts as verified. Flushes, never commits.
    """
    row, user = _open_token(db, token)
    user = db.scalars(
        select(UserAccount)
        .where(UserAccount.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()
    if user is None:
        raise ApiError(404, "PASSWORD_RESET_NOT_FOUND")

    # Requesting a replacement and completing a reset both lock the account
    # first. Re-read the token after acquiring that lock so a concurrent
    # replacement or completion cannot consume a stale link.
    row, user = _open_token(db, token)
    check_password_allowed(
        new_password, name=user.name, email=user.email, field="newPassword"
    )
    user.password_hash = hash_password(new_password)
    user.email_verified = True
    row.used_at = datetime.now(UTC)
    db.flush()
    _replace_open_tokens(db, user.id)
    sessions.end_all_sessions(db, user.id)
    clear_failures(db, user.email)
    db.flush()
