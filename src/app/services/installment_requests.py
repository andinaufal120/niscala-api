"""Submitting, replacing and reviewing proposals to pay rent in installments."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Select, select, update
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import InstallmentRequest as RequestRow
from app.models import ManagerAssignment, Property, RentBill, Room, UserAccount
from app.schemas.auth import UserRole
from app.schemas.installments import (
    Installment,
    InstallmentRequest,
    InstallmentRequestContext,
    InstallmentRequestList,
    InstallmentRequestStatus,
    InstallmentRevision,
)
from app.schemas.payments import PaymentStatus
from app.services import notifications, payment_patterns, rent_bills

PENDING = InstallmentRequestStatus.PENDING
APPROVED = InstallmentRequestStatus.APPROVED


def _for_bill(bill_id: UUID) -> Select[tuple[RequestRow]]:
    return select(RequestRow).where(RequestRow.rent_bill_id == bill_id)


def _revision(request: RequestRow) -> InstallmentRevision:
    return InstallmentRevision.model_validate(request.revisions[-1])


def approved_schedule(db: Session, rent_bill_id: UUID) -> list[Installment] | None:
    """Return the fixed schedule, if one was approved for the bill."""
    return approved_schedules(db, [rent_bill_id]).get(rent_bill_id)


def approved_schedules(
    db: Session, rent_bill_ids: Sequence[UUID]
) -> dict[UUID, list[Installment]]:
    """Load the fixed schedules for a collection of bills in one query."""
    if not rent_bill_ids:
        return {}
    requests = db.scalars(
        select(RequestRow).where(
            RequestRow.rent_bill_id.in_(rent_bill_ids),
            RequestRow.status == APPROVED,
        )
    )
    return {
        request.rent_bill_id: _revision(request).installments for request in requests
    }


def close_pending_request(db: Session, rent_bill_id: UUID) -> None:
    """Close any open proposal when a locked bill is paid in full."""
    db.execute(
        update(RequestRow)
        .where(RequestRow.rent_bill_id == rent_bill_id, RequestRow.status == PENDING)
        .values(status=InstallmentRequestStatus.CLOSED)
    )


def _render(
    request: RequestRow,
    can_decide: bool,
    context: InstallmentRequestContext | None = None,
) -> InstallmentRequest:
    revisions = [InstallmentRevision.model_validate(row) for row in request.revisions]
    return InstallmentRequest(
        id=request.id,
        rent_bill_id=request.rent_bill_id,
        status=InstallmentRequestStatus(request.status),
        version=request.version,
        installments=revisions[-1].installments,
        revisions=revisions,
        can_decide=can_decide and request.status == PENDING,
        context=context,
    )


def _assignments(db: Session, user: UserAccount, property_ids: set[UUID]) -> set[UUID]:
    if user.role == UserRole.OWNER:
        return property_ids
    if user.role != UserRole.MANAGER or not property_ids:
        return set()
    return set(
        db.scalars(
            select(ManagerAssignment.property_id).where(
                ManagerAssignment.manager_id == user.id,
                ManagerAssignment.property_id.in_(property_ids),
                ManagerAssignment.can_decide_installment_requests,
            )
        )
    )


def list_for_bill(
    db: Session, user: UserAccount, bill_id: UUID
) -> InstallmentRequestList:
    """Return all proposals for a visible bill, newest first."""
    bill, _, _, property_, _ = rent_bills._find(db, user, bill_id)
    requests = list(
        db.scalars(
            _for_bill(bill_id).order_by(
                RequestRow.created_at.desc(), RequestRow.id.desc()
            )
        )
    )
    can_decide = bool(_assignments(db, user, {property_.id}))
    return InstallmentRequestList(
        items=[_render(request, can_decide) for request in requests],
        can_submit=user.role == UserRole.TENANT
        and bill.payment_status != PaymentStatus.PAID
        and not any(request.status in (PENDING, APPROVED) for request in requests),
    )


def list_pending(db: Session, user: UserAccount) -> InstallmentRequestList:
    """Return open proposals on all properties the management caller can see."""
    visible = (
        rent_bills._readable_by(user)
        .with_only_columns(
            RentBill.id.label("bill_id"),
            Property.id.label("property_id"),
            UserAccount.name.label("tenant_name"),
            Room.number.label("room_number"),
            Property.name.label("property_name"),
        )
        .subquery()
    )
    rows = db.execute(
        select(
            RequestRow,
            visible.c.property_id,
            visible.c.tenant_name,
            visible.c.room_number,
            visible.c.property_name,
        )
        .join(visible, visible.c.bill_id == RequestRow.rent_bill_id)
        .where(RequestRow.status == PENDING)
        .order_by(RequestRow.created_at.desc(), RequestRow.id.desc())
    ).all()
    allowed = _assignments(db, user, {row.property_id for row in rows})
    return InstallmentRequestList(
        items=[
            _render(
                row[0],
                row.property_id in allowed,
                InstallmentRequestContext(
                    tenant_name=row.tenant_name,
                    room_number=row.room_number,
                    property_name=row.property_name,
                ),
            )
            for row in rows
        ]
    )


def _snapshot(version: int, installments: list[Installment], bill: RentBill) -> dict:
    today = rent_bills.today_jakarta()
    due_dates = {entry.due_date for entry in installments}
    if (
        len(installments) < 2
        or len(due_dates) != len(installments)
        or any(item.amount <= 0 or item.due_date < today for item in installments)
        or sum(item.amount for item in installments) != bill.amount
    ):
        raise ApiError(422, "INSTALLMENT_SCHEDULE_INVALID", field="installments")
    return InstallmentRevision(
        version=version,
        installments=sorted(installments, key=lambda item: item.due_date),
    ).model_dump(mode="json", by_alias=True)


def propose(
    db: Session, user: UserAccount, bill_id: UUID, installments: list[Installment]
) -> InstallmentRequest:
    """Propose installments for an outstanding bill."""
    row = rent_bills._find(db, user, bill_id, lock=True)
    bill = row[0]
    statuses = set(
        db.scalars(
            _for_bill(bill_id)
            .where(RequestRow.status.in_((PENDING, APPROVED)))
            .with_only_columns(RequestRow.status)
        )
    )
    if bill.payment_status == PaymentStatus.PAID or APPROVED in statuses:
        raise ApiError(409, "INSTALLMENT_BILL_NOT_ELIGIBLE")
    if PENDING in statuses:
        raise ApiError(409, "INSTALLMENT_REQUEST_ALREADY_PENDING")
    request = RequestRow(
        rent_bill_id=bill_id,
        status=PENDING,
        version=1,
        revisions=[_snapshot(1, installments, bill)],
    )
    db.add(request)
    db.flush()
    snapshot = _render(request, False)
    notifications.notify_installment_request(db, row, snapshot)
    return snapshot


def _require_pending(
    db: Session,
    bill_id: UUID,
    request_id: UUID,
    version: int,
) -> RequestRow:
    request = db.scalars(
        _for_bill(bill_id).where(RequestRow.id == request_id)
    ).one_or_none()
    if request is None:
        raise ApiError(404, "INSTALLMENT_REQUEST_NOT_FOUND")
    if request.status != PENDING:
        raise ApiError(409, "INSTALLMENT_REQUEST_NOT_PENDING")
    if request.version != version:
        raise ApiError(409, "INSTALLMENT_REQUEST_STALE")
    return request


def replace(
    db: Session,
    user: UserAccount,
    bill_id: UUID,
    request_id: UUID,
    version: int,
    installments: list[Installment],
) -> InstallmentRequest:
    """Replace the pending proposal, retaining the earlier version in history."""
    row = rent_bills._find(db, user, bill_id, lock=True)
    bill = row[0]
    request = _require_pending(db, bill_id, request_id, version)
    request.revisions = [*request.revisions, _snapshot(version + 1, installments, bill)]
    request.version += 1
    snapshot = _render(request, False)
    notifications.notify_installment_request(db, row, snapshot)
    return snapshot


def withdraw(
    db: Session,
    user: UserAccount,
    bill_id: UUID,
    request_id: UUID,
    version: int,
) -> InstallmentRequest:
    """Withdraw the Tenant's current proposal."""
    rent_bills._find(db, user, bill_id, lock=True)
    request = _require_pending(db, bill_id, request_id, version)
    request.status = InstallmentRequestStatus.WITHDRAWN
    return _render(request, False)


def _require_review_permission(
    db: Session, user: UserAccount, property_id: UUID
) -> None:
    if user.role != UserRole.MANAGER:
        return
    permission = db.scalars(
        select(ManagerAssignment.can_decide_installment_requests)
        .where(
            ManagerAssignment.manager_id == user.id,
            ManagerAssignment.property_id == property_id,
        )
        .with_for_update()
    ).one_or_none()
    if permission is None:
        raise ApiError(404, "RENT_BILL_NOT_FOUND")
    if not permission:
        raise ApiError(403, "INSTALLMENT_REVIEW_FORBIDDEN")


def decide(
    db: Session,
    user: UserAccount,
    bill_id: UUID,
    request_id: UUID,
    version: int,
    *,
    approve: bool,
) -> InstallmentRequest:
    """Approve or decline the current proposal on an accessible property."""
    row = rent_bills._find(db, user, bill_id, lock=True)
    bill, _, _, property_, _ = row
    _require_review_permission(db, user, property_.id)
    request = _require_pending(db, bill_id, request_id, version)
    if approve:
        if PaymentStatus(bill.payment_status) not in rent_bills.UPLOADABLE:
            raise ApiError(409, "INSTALLMENT_BILL_NOT_ELIGIBLE")
        today = rent_bills.today_jakarta()
        if any(item.due_date < today for item in _revision(request).installments):
            raise ApiError(409, "INSTALLMENT_DUE_DATE_PASSED")
    request.status = APPROVED if approve else InstallmentRequestStatus.DECLINED
    if approve and bill.payment_status == PaymentStatus.REJECTED:
        rent_bills._record(db, bill, user, PaymentStatus.UNPAID, notify=False)
    elif approve:
        payment_patterns.clear_summary(db, bill.lease_id)
    snapshot = _render(request, False)
    notifications.notify_installment_request(db, row, snapshot)
    return snapshot
