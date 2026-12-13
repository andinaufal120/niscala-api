"""Previewing, activating and accepting a Tenant or Manager invitation link."""

import hashlib
import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.email import EmailSender
from app.errors import ApiError
from app.google import GoogleVerifier, verify_google_token
from app.models import EmergencyContact as ContactRow
from app.models import (
    Invitation,
    Lease,
    Manager,
    ManagerAssignment,
    Property,
    Room,
    Tenant,
    UserAccount,
)
from app.schemas.auth import Account, AuthSession, AuthTokens
from app.schemas.complaints import PropertyRef
from app.schemas.invitations import (
    InvitationAcceptanceInput,
    InvitationAcceptancePreview,
    InvitationBlocker,
    InvitationGoogleActivationInput,
    InvitationLinkStatus,
    InvitationPasswordActivationInput,
    InvitationPreview,
    InvitationProperty,
    InvitationRole,
)
from app.schemas.notifications import NotificationType
from app.schemas.payments import TenantRef
from app.schemas.sessions import LoginMethod
from app.schemas.tenants import EmergencyContact, RoomRef
from app.services import notifications
from app.services.accounts import find_by_email, require_new_google_identity
from app.services.email_verification import send_code
from app.services.passwords import check_password_allowed, hash_password
from app.services.sessions import start_session
from app.services.tenants import clean_contacts

logger = logging.getLogger(__name__)

MIN_CONTACTS = 2


def notify_manager_activated(db: Session, record: Manager) -> None:
    """Tell the inviting Owner that a Manager record has been activated.

    Called once after an activation or an acceptance has succeeded. The
    notification names the account now behind the record and has no property.
    """
    manager = db.get(UserAccount, record.user_id)
    notifications.notify(
        db,
        [record.owner_id],
        NotificationType.MANAGER_ACTIVATED,
        None,
        actor_name=manager.name,
    )


def notify_tenant_activated(db: Session, tenant_id: UUID) -> None:
    """Tell the Owner and Managers of the property that a Tenant record activated.

    The notification names the account now behind the record and the room of
    the record's active lease.
    """
    row = db.execute(
        select(Tenant, UserAccount, Room, Property)
        .select_from(Lease)
        .join(Tenant, Tenant.id == Lease.tenant_id)
        .join(UserAccount, UserAccount.id == Tenant.user_id)
        .join(Room, Room.id == Lease.room_id)
        .join(Property, Property.id == Room.property_id)
        .where(Lease.tenant_id == tenant_id, Lease.ended_at.is_(None))
    ).first()
    if row is None:
        return
    record, user, room, prop = row
    notifications.notify(
        db,
        notifications.management_of(db, prop.id),
        NotificationType.TENANT_ACTIVATED,
        prop.id,
        tenant=TenantRef(id=record.id, name=user.name),
        room=RoomRef(id=room.id, number=room.number),
        property_=PropertyRef(id=prop.id, name=prop.name),
    )


def _notify_manager_activated(db: Session, record: Manager) -> None:
    # Detached, the record keeps its loaded attributes after the request commits.
    db.expunge(record)
    try:
        notify_manager_activated(db, record)
    except Exception:
        logger.exception("Manager activation notification failed")


def _notify_tenant_activated(db: Session, tenant_id: UUID) -> None:
    try:
        notify_tenant_activated(db, tenant_id)
    except Exception:
        logger.exception("Tenant activation notification failed")


def _link_status(
    invitation: Invitation, activated_at: datetime | None
) -> InvitationLinkStatus:
    if (
        invitation.used_at is not None
        or invitation.invalidated_at is not None
        or activated_at is not None
    ):
        return InvitationLinkStatus.USED
    if invitation.expires_at <= datetime.now(UTC):
        return InvitationLinkStatus.EXPIRED
    return InvitationLinkStatus.VALID


class _TenantLink:
    role = InvitationRole.TENANT

    def __init__(self, db: Session, invitation: Invitation) -> None:
        row = db.execute(
            select(Tenant, UserAccount, Room, Property)
            .join(UserAccount, UserAccount.id == Tenant.user_id)
            .join(Lease, Lease.tenant_id == Tenant.id)
            .join(Room, Room.id == Lease.room_id)
            .join(Property, Property.id == Room.property_id)
            .where(
                Tenant.id == invitation.tenant_id,
                Tenant.deleted_at.is_(None),
                Lease.ended_at.is_(None),
            )
        ).first()
        if row is None:
            raise ApiError(404, "INVITATION_NOT_FOUND")
        self.invitation = invitation
        self.tenant, self.user, self.room, self.property = row
        self.contacts = list(
            db.scalars(select(ContactRow).where(ContactRow.tenant_id == self.tenant.id))
        )

    @property
    def status(self) -> InvitationLinkStatus:
        return _link_status(self.invitation, self.tenant.activated_at)

    @property
    def contacts_required(self) -> bool:
        return len(self.contacts) < MIN_CONTACTS

    def preview(self, db: Session) -> InvitationPreview:
        owner = db.get(UserAccount, self.property.owner_id)
        return InvitationPreview(
            status=self.status,
            role=self.role,
            inviter_name=owner.name,
            properties=[
                InvitationProperty(
                    name=self.property.name, address=self.property.address
                )
            ],
            room_number=self.room.number,
            expires_at=self.invitation.expires_at,
            name=self.user.name,
            emergency_contacts_required=self.contacts_required,
        )


class _ManagerLink:
    role = InvitationRole.MANAGER

    def __init__(self, db: Session, invitation: Invitation) -> None:
        record = db.get(Manager, invitation.manager_id)
        if record is None or record.deleted_at is not None:
            raise ApiError(404, "INVITATION_NOT_FOUND")
        self.invitation = invitation
        self.record = record
        self.user = db.get(UserAccount, record.user_id)
        self.owner = db.get(UserAccount, record.owner_id)

    @property
    def status(self) -> InvitationLinkStatus:
        return _link_status(self.invitation, self.record.activated_at)

    def preview(self, db: Session) -> InvitationPreview:
        assigned = db.scalars(
            select(Property)
            .join(ManagerAssignment, ManagerAssignment.property_id == Property.id)
            .where(
                ManagerAssignment.manager_id == self.record.user_id,
                Property.owner_id == self.record.owner_id,
                Property.deleted_at.is_(None),
            )
            .order_by(Property.name, Property.id)
        )
        return InvitationPreview(
            status=self.status,
            role=self.role,
            inviter_name=self.owner.name,
            properties=[
                InvitationProperty(name=p.name, address=p.address) for p in assigned
            ],
            room_number=None,
            expires_at=self.invitation.expires_at,
            name=self.user.name,
            emergency_contacts_required=False,
        )


def _find(db: Session, token: str) -> _TenantLink | _ManagerLink:
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    invitation = db.scalars(
        select(Invitation).where(Invitation.token_hash == token_hash)
    ).first()
    if invitation is None:
        raise ApiError(404, "INVITATION_NOT_FOUND")
    if invitation.tenant_id is not None:
        return _TenantLink(db, invitation)
    return _ManagerLink(db, invitation)


def _require_usable(status: InvitationLinkStatus) -> None:
    if status == InvitationLinkStatus.USED:
        raise ApiError(409, "INVITATION_USED")
    if status == InvitationLinkStatus.EXPIRED:
        raise ApiError(409, "INVITATION_EXPIRED")


def preview_invitation(db: Session, token: str) -> InvitationPreview:
    """Describe a usable invitation link.

    Raises 404 INVITATION_NOT_FOUND for an unknown token or a deleted invitee,
    and 409 INVITATION_USED or INVITATION_EXPIRED for unusable links.
    """
    found = _find(db, token)
    _require_usable(found.status)
    preview = found.preview(db)
    preview = preview.model_copy(update={"status": found.status})
    _require_usable(preview.status)
    return preview


def activate_with_password(
    db: Session, data: InvitationPasswordActivationInput, sender: EmailSender
) -> AuthSession:
    """Complete the invited account with an email and password.

    Checks in order: link (404 INVITATION_NOT_FOUND, 409 INVITATION_USED, 409
    INVITATION_EXPIRED), email present (422 VALIDATION_FAILED), password rules
    (422 PASSWORD_TOO_COMMON), email not taken (409 EMAIL_ALREADY_REGISTERED),
    and for a Tenant, emergency contacts when fewer than two are stored (422
    VALIDATION_FAILED). A Manager's emergency contacts are ignored.
    Flushes, never commits; the caller's transaction makes it all-or-nothing.
    """
    found = _find(db, data.token)
    _require_usable(found.status)
    if data.email is None:
        raise ApiError(422, "VALIDATION_FAILED", field="email")
    name = data.name.strip()
    email = data.email.strip().lower()
    check_password_allowed(data.password, name=name, email=email)
    if find_by_email(db, email) is not None:
        raise ApiError(409, "EMAIL_ALREADY_REGISTERED", field="email")
    contacts = _required_contacts(found, data.emergency_contacts)

    user = found.user
    user.name = name
    user.email = email
    user.password_hash = hash_password(data.password)
    user.email_verified = False
    _consume_link(db, found, contacts)
    tokens = start_session(db, user, data.device, LoginMethod.PASSWORD)
    send_code(db, user, sender)
    return _finish_activation(db, found, tokens)


def activate_with_google(
    db: Session, data: InvitationGoogleActivationInput, verifier: GoogleVerifier
) -> AuthSession:
    """Complete the invited account with a Google identity.

    Checks in order: link (404 INVITATION_NOT_FOUND, 409 INVITATION_USED, 409
    INVITATION_EXPIRED), the token (401 GOOGLE_TOKEN_INVALID, 422
    GOOGLE_EMAIL_UNVERIFIED, 409 GOOGLE_ACCOUNT_ALREADY_REGISTERED, 409
    EMAIL_ALREADY_REGISTERED; the email is the token's, never the request's),
    and for a Tenant, emergency contacts when fewer than two are stored (422
    VALIDATION_FAILED). The account has no password and a verified email.
    Flushes, never commits; the caller's transaction makes it all-or-nothing.
    """
    found = _find(db, data.token)
    _require_usable(found.status)
    identity = verify_google_token(verifier, data.id_token)
    require_new_google_identity(db, identity)
    contacts = _required_contacts(found, data.emergency_contacts)

    user = found.user
    user.name = data.name.strip()
    user.email = identity.email
    user.password_hash = None
    user.email_verified = True
    user.google_subject = identity.subject
    user.google_email = identity.email
    _consume_link(db, found, contacts)
    tokens = start_session(db, user, data.device, LoginMethod.GOOGLE)
    return _finish_activation(db, found, tokens)


def _required_contacts(
    found: _TenantLink | _ManagerLink, given: list[EmergencyContact] | None
) -> list[EmergencyContact]:
    if not isinstance(found, _TenantLink) or not found.contacts_required:
        return []
    if given is None:
        raise ApiError(422, "VALIDATION_FAILED", field="emergencyContacts")
    return clean_contacts(given)


def _consume_link(
    db: Session,
    found: _TenantLink | _ManagerLink,
    contacts: list[EmergencyContact],
) -> None:
    now = datetime.now(UTC)
    if isinstance(found, _TenantLink):
        found.tenant.activated_at = now
    else:
        found.record.activated_at = now
    found.invitation.used_at = now
    db.add_all(
        ContactRow(
            tenant_id=found.tenant.id,
            name=c.name,
            relationship=c.relationship,
            phone=c.phone,
            position=position,
        )
        for position, c in enumerate(contacts)
    )
    db.flush()


def _finish_activation(
    db: Session, found: _TenantLink | _ManagerLink, tokens: AuthTokens
) -> AuthSession:
    session = AuthSession(**tokens.model_dump(), account=Account.from_user(found.user))
    if isinstance(found, _ManagerLink):
        _notify_manager_activated(db, found.record)
    else:
        _notify_tenant_activated(db, found.tenant.id)
    return session


def preview_acceptance(
    db: Session, token: str, caller: UserAccount
) -> InvitationAcceptancePreview:
    """Check whether the caller's account can accept an invitation.

    Raises 404 INVITATION_NOT_FOUND for an unknown token or a deleted invitee,
    and 409 INVITATION_USED or INVITATION_EXPIRED for unusable links. The
    blocker is ROLE_MISMATCH when the caller's role differs from the
    invitation's.
    """
    found = _find(db, token)
    _require_usable(found.status)
    invitation = found.preview(db)
    invitation = invitation.model_copy(update={"status": found.status})
    _require_usable(invitation.status)
    blocker = None
    if found.role != caller.role:
        blocker = InvitationBlocker.ROLE_MISMATCH
    return InvitationAcceptancePreview(
        invitation=invitation,
        account_name=caller.name,
        account_email=caller.email,
        account_role=caller.role,
        can_accept=invitation.status == InvitationLinkStatus.VALID and blocker is None,
        blocker=blocker,
    )


def accept_invitation(
    db: Session, data: InvitationAcceptanceInput, caller: UserAccount
) -> None:
    """Accept an invitation with the caller's existing account.

    Checks in order: link (404 INVITATION_NOT_FOUND, 409 INVITATION_USED, 409
    INVITATION_EXPIRED), role (409 INVITATION_ROLE_MISMATCH), then for a
    Tenant invitation emergency contacts when fewer than two are stored (422
    VALIDATION_FAILED), for a Manager invitation an existing live record under
    the same Owner (409 MANAGER_ALREADY_ADDED). A Tenant record moves to the
    caller with its id, lease and contacts; a Manager record and the
    assignments of the Owner's properties move to the caller. Flushes, never
    commits.
    """
    found = _find(db, data.token)
    _require_usable(found.status)
    if found.role != caller.role:
        raise ApiError(409, "INVITATION_ROLE_MISMATCH")
    if isinstance(found, _TenantLink):
        contacts = _required_contacts(found, data.emergency_contacts)
        found.tenant.user_id = caller.id
        _consume_link(db, found, contacts)
        _notify_tenant_activated(db, found.tenant.id)
        return

    record = found.record
    already_added = db.scalars(
        select(Manager).where(
            Manager.owner_id == record.owner_id,
            Manager.user_id == caller.id,
            Manager.deleted_at.is_(None),
        )
    ).first()
    if already_added is not None:
        raise ApiError(409, "MANAGER_ALREADY_ADDED")

    placeholder_id = record.user_id
    owned_properties = select(Property.id).where(Property.owner_id == record.owner_id)
    moved = list(
        db.scalars(
            select(ManagerAssignment).where(
                ManagerAssignment.manager_id == placeholder_id,
                ManagerAssignment.property_id.in_(owned_properties),
            )
        )
    )
    for assignment in moved:
        db.delete(assignment)
        if db.get(ManagerAssignment, (caller.id, assignment.property_id)) is None:
            db.add(
                ManagerAssignment(
                    manager_id=caller.id,
                    property_id=assignment.property_id,
                    can_decide_installment_requests=assignment.can_decide_installment_requests,
                )
            )
    record.user_id = caller.id
    now = datetime.now(UTC)
    record.activated_at = now
    found.invitation.used_at = now
    db.flush()
    _notify_manager_activated(db, record)
