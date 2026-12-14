"""Submitting, reading, classifying and progressing complaints."""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.access import accessible_properties
from app.ai.classifier import ComplaintClassifier
from app.config import COMPLAINT_CATEGORIES
from app.db import get_engine
from app.errors import ApiError
from app.models import Complaint as ComplaintRow
from app.models import ComplaintPhoto as PhotoRow
from app.models import ComplaintStatusChange as StatusChangeRow
from app.models import Lease as LeaseRow
from app.models import Property as PropertyRow
from app.models import Room as RoomRow
from app.models import Tenant as TenantRow
from app.models import UserAccount
from app.schemas.auth import UserRole
from app.schemas.complaints import (
    AiComplaintClassification,
    Complaint,
    ComplaintClassification,
    ComplaintClassificationInput,
    ComplaintClassificationState,
    ComplaintEditInput,
    ComplaintHistoryEvent,
    ComplaintList,
    ComplaintStatus,
    ComplaintStatusChange,
    ComplaintStatusChangeInput,
    ComplaintStatusFilter,
    ComplaintSummary,
    ComplaintUrgency,
    PropertyRef,
)
from app.schemas.notifications import NotificationComplaint, NotificationType
from app.schemas.payments import TenantRef
from app.schemas.tenants import RoomRef
from app.services import notifications
from app.services.rent_bills import MAX_RECEIPT_BYTES, RECEIPT_SIGNATURES
from app.services.subscriptions import has_active_subscription
from app.storage import FileStore, save_file

logger = logging.getLogger(__name__)

# Looked up when a classification starts, so tests can change it.
CLASSIFICATION_TIMEOUT_SECONDS = 10.0

# Management sees these urgencies first, in this order; the rest follow.
URGENCY_RANK = {
    ComplaintUrgency.HIGH: 0,
    ComplaintUrgency.MEDIUM: 1,
    ComplaintUrgency.LOW: 2,
}

ORDINARY_TRANSITIONS = {
    (ComplaintStatus.NEW, ComplaintStatus.IN_PROGRESS),
    (ComplaintStatus.IN_PROGRESS, ComplaintStatus.DONE),
}
REASONED_TRANSITIONS = {
    (ComplaintStatus.NEW, ComplaintStatus.DONE),
    (ComplaintStatus.DONE, ComplaintStatus.IN_PROGRESS),
}

type Row = tuple[ComplaintRow, RoomRow, PropertyRow, UserAccount]


def _rows() -> Select[Row]:
    return (
        select(ComplaintRow, RoomRow, PropertyRow, UserAccount)
        .join(RoomRow, RoomRow.id == ComplaintRow.room_id)
        .join(PropertyRow, PropertyRow.id == RoomRow.property_id)
        .join(TenantRow, TenantRow.id == ComplaintRow.tenant_id)
        .join(UserAccount, UserAccount.id == TenantRow.user_id)
    )


def _readable_by(user: UserAccount) -> Select[Row]:
    """Select the complaints the user may read.

    A tenant reads the complaints of all their records.
    """
    if user.role == UserRole.TENANT:
        return _rows().where(TenantRow.user_id == user.id)
    properties = accessible_properties(user).subquery()
    return _rows().where(PropertyRow.id.in_(select(properties.c.id)))


def _find_readable(
    db: Session, user: UserAccount, complaint_id: UUID, *, lock: bool = False
) -> Row:
    query = _readable_by(user).where(ComplaintRow.id == complaint_id)
    if lock:
        query = query.with_for_update(of=ComplaintRow).execution_options(
            populate_existing=True
        )
    row = db.execute(query).first()
    if row is None:
        raise ApiError(404, "COMPLAINT_NOT_FOUND")
    return tuple(row)


def _require_new(complaint: ComplaintRow) -> None:
    if complaint.withdrawn_at is not None or complaint.status != ComplaintStatus.NEW:
        raise ApiError(409, "COMPLAINT_NOT_NEW")


def _classification_state(db: Session, owner_id: UUID) -> ComplaintClassificationState:
    if has_active_subscription(db, owner_id):
        return ComplaintClassificationState.CLASSIFYING
    return ComplaintClassificationState.NOT_CLASSIFIED


def _view(
    db: Session, row: Row, plans: dict[UUID, bool]
) -> tuple[ComplaintSummary, ComplaintUrgency | None]:
    """Build the summary of a complaint; also return its urgency when visible."""
    complaint, room, prop, tenant = row
    if prop.owner_id not in plans:
        plans[prop.owner_id] = has_active_subscription(db, prop.owner_id)
    has_ai = complaint.ai_category is not None
    visible_ai = has_ai and plans[prop.owner_id]
    classification = None
    urgency = None
    withheld = has_ai and not visible_ai
    state = None
    if complaint.manual_category is not None:
        urgency = ComplaintUrgency(complaint.manual_urgency)
        classifier = db.get(UserAccount, complaint.classified_by_id)
        classification = ComplaintClassification(
            category=complaint.manual_category,
            urgency=urgency,
            suggested_action=None,
            classified_by_name=classifier.name,
            original_ai_classification=AiComplaintClassification(
                category=complaint.ai_category,
                urgency=ComplaintUrgency(complaint.ai_urgency),
                suggested_action=complaint.ai_suggested_action,
            )
            if visible_ai
            else None,
        )
        withheld = False
    elif visible_ai:
        urgency = ComplaintUrgency(complaint.ai_urgency)
        classification = ComplaintClassification(
            category=complaint.ai_category,
            urgency=urgency,
            suggested_action=complaint.ai_suggested_action,
            classified_by_name=None,
            original_ai_classification=None,
        )
    elif not has_ai:
        state = complaint.classification_state
    summary = ComplaintSummary(
        id=complaint.id,
        description=complaint.description,
        status=ComplaintStatus(complaint.status),
        property=PropertyRef(id=prop.id, name=prop.name),
        room=RoomRef(id=room.id, number=room.number),
        tenant_name=tenant.name,
        created_at=complaint.created_at,
        edited_at=complaint.edited_at,
        withdrawn_at=complaint.withdrawn_at,
        tenant_urgency=complaint.tenant_urgency,
        has_photo=db.get(PhotoRow, complaint.id) is not None,
        classification=classification,
        classification_state=state and ComplaintClassificationState(state),
        classification_withheld=withheld,
    )
    return summary, urgency


def _detail(db: Session, row: Row, plans: dict[UUID, bool]) -> Complaint:
    summary, _ = _view(db, row, plans)
    changes = db.scalars(
        select(StatusChangeRow)
        .where(StatusChangeRow.complaint_id == row[0].id)
        .order_by(StatusChangeRow.changed_at, StatusChangeRow.id)
    )
    return Complaint(
        **summary.__dict__,
        status_changes=[
            ComplaintStatusChange(
                status=ComplaintStatus(change.status),
                handling_note=change.handling_note,
                changed_at=change.changed_at,
                actor_id=change.actor_id,
                event=change.event,
            )
            for change in changes
        ],
    )


def create_complaint(
    db: Session,
    tenant: UserAccount,
    description: str,
    room_id: UUID,
    tenant_urgency: ComplaintUrgency | None = None,
) -> Complaint:
    """Save a new complaint in a room the tenant has an active lease on.

    The complaint belongs to the tenant record holding that lease. The state is
    `notClassified` when the property owner has no running paid subscription,
    otherwise `classifying`. Flushes, never commits. Raises 403
    NO_ACTIVE_LEASE when the tenant has no active lease and 404 ROOM_NOT_FOUND
    (field `roomId`) when the room is not the room of one of them.
    """
    leases = list(
        db.scalars(
            select(LeaseRow)
            .join(TenantRow, TenantRow.id == LeaseRow.tenant_id)
            .where(
                TenantRow.user_id == tenant.id,
                TenantRow.deleted_at.is_(None),
                LeaseRow.ended_at.is_(None),
            )
        )
    )
    if not leases:
        raise ApiError(403, "NO_ACTIVE_LEASE")
    lease = next((item for item in leases if item.room_id == room_id), None)
    if lease is None:
        raise ApiError(404, "ROOM_NOT_FOUND", field="roomId")
    owner_id = db.scalars(
        select(PropertyRow.owner_id)
        .join(RoomRow, RoomRow.property_id == PropertyRow.id)
        .where(RoomRow.id == lease.room_id)
    ).one()
    state = _classification_state(db, owner_id)
    now = datetime.now(UTC)
    row = ComplaintRow(
        tenant_id=lease.tenant_id,
        room_id=lease.room_id,
        description=description,
        status=ComplaintStatus.NEW.value,
        classification_state=state.value,
        tenant_urgency=tenant_urgency,
        created_at=now,
    )
    db.add(row)
    db.flush()
    db.add(
        StatusChangeRow(
            complaint_id=row.id,
            status=ComplaintStatus.NEW.value,
            actor_id=tenant.id,
            changed_at=now,
        )
    )
    db.flush()
    try:
        with db.begin_nested():
            notify_complaint_submitted(db, row)
    except Exception:
        logger.exception("Notifying about the complaint %s failed", row.id)
    return get_complaint(db, tenant, row.id)


def edit_complaint(
    db: Session, tenant: UserAccount, complaint_id: UUID, data: ComplaintEditInput
) -> tuple[Complaint, int | None]:
    """Save a tenant correction and return any text revision to classify."""
    row = _find_readable(db, tenant, complaint_id, lock=True)
    complaint, _, prop, _ = row
    _require_new(complaint)
    description_changed = (
        data.description is not None and data.description != complaint.description
    )
    urgency_changed = (
        "tenant_urgency" in data.model_fields_set
        and data.tenant_urgency != complaint.tenant_urgency
    )
    revision = None
    if description_changed:
        complaint.description = data.description
        complaint.text_revision += 1
        complaint.ai_category = None
        complaint.ai_urgency = None
        complaint.ai_suggested_action = None
        state = _classification_state(db, prop.owner_id)
        complaint.classification_state = state.value
        if state == ComplaintClassificationState.CLASSIFYING:
            revision = complaint.text_revision
    if urgency_changed:
        complaint.tenant_urgency = data.tenant_urgency
    if description_changed or urgency_changed:
        complaint.edited_at = datetime.now(UTC)
        db.flush()
    return _detail(db, row, {}), revision


def withdraw_complaint(
    db: Session, tenant: UserAccount, complaint_id: UUID
) -> Complaint:
    """Close a new complaint while retaining its existing facts and photo."""
    row = _find_readable(db, tenant, complaint_id, lock=True)
    complaint = row[0]
    _require_new(complaint)
    now = datetime.now(UTC)
    complaint.withdrawn_at = now
    complaint.status = ComplaintStatus.DONE.value
    if complaint.classification_state == ComplaintClassificationState.CLASSIFYING:
        complaint.classification_state = None
    db.add(
        StatusChangeRow(
            complaint_id=complaint.id,
            status=ComplaintStatus.DONE.value,
            actor_id=tenant.id,
            event=ComplaintHistoryEvent.WITHDRAWN.value,
            changed_at=now,
        )
    )
    db.flush()
    return _detail(db, row, {})


def list_complaints(
    db: Session,
    user: UserAccount,
    property_id: UUID | None = None,
    urgency: ComplaintUrgency | None = None,
    status: ComplaintStatusFilter | None = None,
) -> ComplaintList:
    """List the complaints the user may read.

    Tenants get theirs newest first. Owners and managers get them by visible
    urgency (high, medium, low, then the rest), newest first within a group.
    """
    query = _readable_by(user)
    if property_id is not None:
        query = query.where(PropertyRow.id == property_id)
    if status == ComplaintStatusFilter.WITHDRAWN:
        query = query.where(ComplaintRow.withdrawn_at.is_not(None))
    elif status is not None:
        query = query.where(
            ComplaintRow.status == status.value, ComplaintRow.withdrawn_at.is_(None)
        )
    rows = db.execute(query.order_by(ComplaintRow.created_at.desc(), ComplaintRow.id))
    plans: dict[UUID, bool] = {}
    views = [_view(db, tuple(row), plans) for row in rows]
    if urgency is not None:
        views = [view for view in views if view[1] == urgency]
    if user.role != UserRole.TENANT:
        # The sort is stable, so the newest-first order holds within a group.
        views.sort(key=lambda view: URGENCY_RANK.get(view[1], len(URGENCY_RANK)))
    return ComplaintList(items=[summary for summary, _ in views])


def get_complaint(db: Session, user: UserAccount, complaint_id: UUID) -> Complaint:
    """Return a complaint the user may read, with its status history.

    Raises 404 COMPLAINT_NOT_FOUND for an unknown or unreadable complaint.
    """
    return _detail(db, _find_readable(db, user, complaint_id), {})


def notify_complaint_submitted(db: Session, complaint: ComplaintRow) -> None:
    """Tell the Owner and Managers of the property that a complaint was submitted."""
    row = db.execute(_rows().where(ComplaintRow.id == complaint.id)).one()
    _, room, prop, tenant = row
    notifications.notify(
        db,
        notifications.management_of(db, prop.id),
        NotificationType.COMPLAINT_SUBMITTED,
        prop.id,
        complaint=NotificationComplaint(
            complaint_id=complaint.id,
            description=complaint.description,
            status=ComplaintStatus(complaint.status),
            category=None,
            urgency=None,
            handling_note=None,
        ),
        tenant=TenantRef(id=complaint.tenant_id, name=tenant.name),
        room=RoomRef(id=room.id, number=room.number),
        property_=PropertyRef(id=prop.id, name=prop.name),
    )


def notify_complaint_status_change(
    db: Session, complaint: ComplaintRow, change: StatusChangeRow
) -> None:
    """Tell the tenant that their complaint moved to a new status.

    The notification carries the classification as the tenant sees it now.
    """
    row = tuple(db.execute(_rows().where(ComplaintRow.id == complaint.id)).one())
    summary, _ = _view(db, row, {})
    classification = summary.classification
    notifications.notify(
        db,
        [row[3].id],
        NotificationType.COMPLAINT_STATUS_CHANGED,
        summary.property.id,
        complaint=NotificationComplaint(
            complaint_id=complaint.id,
            description=complaint.description,
            status=ComplaintStatus(change.status),
            category=classification and classification.category,
            urgency=classification and classification.urgency,
            handling_note=change.handling_note,
        ),
        room=summary.room,
        property_=summary.property,
    )


def change_complaint_status(
    db: Session, user: UserAccount, complaint_id: UUID, data: ComplaintStatusChangeInput
) -> Complaint:
    """Record a permitted transition and notify the submitting tenant."""
    row = _find_readable(db, user, complaint_id, lock=True)
    complaint = row[0]
    transition = (ComplaintStatus(complaint.status), data.status)
    note = (data.handling_note or "").strip() or None
    allowed = transition in ORDINARY_TRANSITIONS or (
        transition in REASONED_TRANSITIONS and note is not None
    )
    if complaint.withdrawn_at is not None or not allowed:
        raise ApiError(409, "COMPLAINT_STATUS_NOT_NEXT", field="status")
    complaint.status = data.status.value
    change = StatusChangeRow(
        complaint_id=complaint.id,
        status=data.status.value,
        handling_note=note,
        actor_id=user.id,
        changed_at=datetime.now(UTC),
    )
    db.add(change)
    db.flush()
    # Detached rows keep their loaded values after the request session commits.
    db.expunge(complaint)
    db.expunge(change)
    try:
        with db.begin_nested():
            notify_complaint_status_change(db, complaint, change)
    except Exception:
        logger.exception("Notifying about the status change of %s failed", complaint.id)
    return _detail(db, row, {})


def classify_complaint_manually(
    db: Session,
    user: UserAccount,
    complaint_id: UUID,
    data: ComplaintClassificationInput,
) -> Complaint:
    """Set the category and urgency of a complaint by hand.

    Submitting the classification already shown changes nothing, so the actor
    and time of an earlier one are kept. Flushes, never commits. Raises 404
    COMPLAINT_NOT_FOUND for an unknown or unreadable complaint and 422
    COMPLAINT_CATEGORY_INVALID for a category outside the list.
    """
    row = _find_readable(db, user, complaint_id, lock=True)
    complaint, _, prop, _ = row
    if complaint.withdrawn_at is not None:
        raise ApiError(409, "COMPLAINT_WITHDRAWN")
    if data.category not in COMPLAINT_CATEGORIES:
        raise ApiError(422, "COMPLAINT_CATEGORY_INVALID", field="category")
    if complaint.manual_category is not None:
        shown = (complaint.manual_category, complaint.manual_urgency)
    elif complaint.ai_category is not None and has_active_subscription(
        db, prop.owner_id
    ):
        shown = (complaint.ai_category, complaint.ai_urgency)
    else:
        shown = None
    if shown != (data.category, data.urgency.value):
        complaint.manual_category = data.category
        complaint.manual_urgency = data.urgency.value
        complaint.classified_by_id = user.id
        complaint.classified_at = datetime.now(UTC)
        db.flush()
    return _detail(db, tuple(row), {})


def _photo_type(content: bytes) -> str:
    """Return the image type of the bytes, decided from their signature."""
    if len(content) > MAX_RECEIPT_BYTES:
        raise ApiError(422, "PHOTO_TOO_LARGE", field="file")
    for signature, content_type in RECEIPT_SIGNATURES.items():
        if content.startswith(signature):
            return content_type
    raise ApiError(422, "PHOTO_TYPE_INVALID", field="file")


def upload_complaint_photo(
    db: Session,
    store: FileStore,
    user: UserAccount,
    complaint_id: UUID,
    content: bytes,
) -> Complaint:
    """Store the photo of a complaint under a new key, replacing any earlier one.

    The replaced file is deleted after the commit.

    Only the tenant who submitted it gets this far. Flushes, never commits.
    Checks in order: complaint (404 COMPLAINT_NOT_FOUND), still new (409
    COMPLAINT_NOT_NEW), size (422 PHOTO_TOO_LARGE) and a PNG or JPEG signature
    (422 PHOTO_TYPE_INVALID).
    """
    row = _find_readable(db, user, complaint_id, lock=True)
    _require_new(row[0])
    content_type = _photo_type(content)
    photo = db.get(PhotoRow, complaint_id)
    key = f"complaint-photos/{complaint_id}/{uuid4()}"
    save_file(
        db, store, key, content, content_type, replaces=photo and photo.storage_key
    )
    if photo is None:
        photo = PhotoRow(complaint_id=complaint_id)
        db.add(photo)
    photo.storage_key = key
    photo.content_type = content_type
    photo.uploaded_at = datetime.now(UTC)
    db.flush()
    return _detail(db, tuple(row), {})


def get_complaint_photo(
    db: Session, store: FileStore, user: UserAccount, complaint_id: UUID
) -> tuple[bytes, str]:
    """Return the image bytes and type of the photo of a complaint the user may read.

    Raises 404 COMPLAINT_NOT_FOUND for an unknown or unreadable complaint, 404
    PHOTO_NOT_FOUND when it has no photo, and 500 INTERNAL_ERROR when the stored
    file is missing or the store fails.
    """
    get_complaint(db, user, complaint_id)
    photo = db.get(PhotoRow, complaint_id)
    if photo is None:
        raise ApiError(404, "PHOTO_NOT_FOUND")
    try:
        return store.get(photo.storage_key), photo.content_type
    except Exception:
        logger.exception("Reading the photo of %s failed", complaint_id)
        raise ApiError(500, "INTERNAL_ERROR") from None


def _classify_within_timeout(
    classifier: ComplaintClassifier, description: str
) -> AiComplaintClassification:
    """Run the blocking classifier in a worker thread and wait for its result.

    A result arriving after the timeout is discarded.
    """
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        future = executor.submit(classifier.classify, description, COMPLAINT_CATEGORIES)
        return future.result(timeout=CLASSIFICATION_TIMEOUT_SECONDS)
    finally:
        executor.shutdown(wait=False)


def _check(result: AiComplaintClassification) -> None:
    if result.category not in COMPLAINT_CATEGORIES:
        raise ValueError(f"Unknown category {result.category!r}")
    ComplaintUrgency(result.urgency)
    if not result.suggested_action.strip():
        raise ValueError("Empty suggested action")


def classify_complaint(
    complaint_id: UUID,
    description: str,
    classifier: ComplaintClassifier,
    *,
    revision: int = 0,
) -> None:
    """Classify a saved complaint with its own database session.

    A valid result is stored and the interim state cleared. Any failure,
    timeout or invalid result leaves the complaint awaiting classification.
    Never raises, and never undoes the complaint.
    """
    result = None
    try:
        result = _classify_within_timeout(classifier, description)
        _check(result)
    except Exception:
        logger.exception("Classifying complaint %s failed", complaint_id)
        result = None
    try:
        with Session(get_engine()) as db:
            row = db.get(ComplaintRow, complaint_id, with_for_update=True)
            if (
                row is None
                or row.withdrawn_at is not None
                or row.text_revision != revision
                or row.classification_state != ComplaintClassificationState.CLASSIFYING
            ):
                return
            if result is None:
                row.classification_state = (
                    ComplaintClassificationState.AWAITING_CLASSIFICATION.value
                )
            else:
                row.classification_state = None
                row.ai_category = result.category
                row.ai_urgency = ComplaintUrgency(result.urgency).value
                row.ai_suggested_action = result.suggested_action
                if (
                    row.ai_urgency == ComplaintUrgency.HIGH
                    and row.manual_urgency in (None, ComplaintUrgency.HIGH)
                    and not row.high_urgency_push_queued
                ):
                    row.high_urgency_push_queued = True
                    db.flush()
                    try:
                        with db.begin_nested():
                            notifications.push_high_urgency_complaint(db, complaint_id)
                    except Exception:
                        logger.exception(
                            "Queuing high urgency push for %s failed", complaint_id
                        )
            db.commit()
    except Exception:
        logger.exception("Storing the classification of %s failed", complaint_id)
