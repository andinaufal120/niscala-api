"""Record installment payments and allocate credit by due date."""

import logging
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import RentBill, UserAccount
from app.models.installment_payments import InstallmentPayment as PaymentRow
from app.schemas.auth import UserRole
from app.schemas.installment_payments import (
    InstallmentBalance,
    InstallmentPayment,
    InstallmentPlan,
)
from app.schemas.installment_payments import (
    InstallmentPaymentStatus as EntryStatus,
)
from app.schemas.installments import Installment
from app.schemas.notifications import NotificationType
from app.schemas.payments import InstallmentPlanSummary, PaymentMethod, PaymentStatus
from app.services import (
    installment_requests,
    notifications,
    payment_patterns,
    rent_bills,
)
from app.storage import FileStore, save_file

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class InstallmentAllocation:
    """An installment's credited balance and the date it was fully covered."""

    amount: int
    due_date: date
    paid_amount: int
    remaining_amount: int
    paid_on: date | None


@dataclass(frozen=True)
class PlanProjection:
    """The balances for an approved schedule at a given date."""

    installments: tuple[InstallmentAllocation, ...]
    summary: InstallmentPlanSummary
    days_overdue: int


def project_plan(
    schedule: Sequence[Installment], payments: Sequence[PaymentRow], today: date
) -> PlanProjection:
    """Allocate only recorded credit, tracing payment dates across installment boundaries."""
    recorded = sorted(
        (payment for payment in payments if payment.status == EntryStatus.RECORDED),
        key=lambda payment: (payment.received_on, payment.created_at, payment.id),
    )
    payment_index = 0
    payment_credit = recorded[0].amount if recorded else 0
    allocated = []
    for installment in sorted(schedule, key=lambda item: item.due_date):
        remaining = installment.amount
        paid_on = None
        while remaining and payment_index < len(recorded):
            credit = min(remaining, payment_credit)
            remaining -= credit
            payment_credit -= credit
            if not remaining:
                paid_on = recorded[payment_index].received_on
            if not payment_credit:
                payment_index += 1
                if payment_index < len(recorded):
                    payment_credit = recorded[payment_index].amount
        allocated.append(
            InstallmentAllocation(
                amount=installment.amount,
                due_date=installment.due_date,
                paid_amount=installment.amount - remaining,
                remaining_amount=remaining,
                paid_on=paid_on,
            )
        )
    unpaid = [item for item in allocated if item.remaining_amount]
    overdue = [item for item in unpaid if item.due_date < today]
    return PlanProjection(
        installments=tuple(allocated),
        summary=InstallmentPlanSummary(
            paid_amount=sum(item.paid_amount for item in allocated),
            remaining_amount=sum(item.remaining_amount for item in unpaid),
            overdue_amount=sum(item.remaining_amount for item in overdue),
            next_due_date=unpaid[0].due_date if unpaid else None,
        ),
        days_overdue=(today - overdue[0].due_date).days if overdue else 0,
    )


def _payments_for_bills(
    db: Session, bill_ids: Sequence[UUID]
) -> dict[UUID, list[PaymentRow]]:
    payments = defaultdict(list)
    if bill_ids:
        rows = db.scalars(
            select(PaymentRow)
            .where(PaymentRow.rent_bill_id.in_(bill_ids))
            .order_by(PaymentRow.created_at, PaymentRow.id)
        )
        for row in rows:
            payments[row.rent_bill_id].append(row)
    return payments


def bill_projections(
    db: Session, rent_bill_ids: Sequence[UUID], today: date
) -> dict[UUID, PlanProjection]:
    """Return the projections of the supplied bills that have approved schedules."""
    if not rent_bill_ids:
        return {}
    schedules = installment_requests.approved_schedules(db, rent_bill_ids)
    payments = _payments_for_bills(db, list(schedules))
    return {
        bill_id: project_plan(schedule, payments[bill_id], today)
        for bill_id, schedule in schedules.items()
    }


def _require_schedule(db: Session, rent_bill_id: UUID) -> list[Installment]:
    schedule = installment_requests.approved_schedule(db, rent_bill_id)
    if schedule is None:
        raise ApiError(404, "INSTALLMENT_PLAN_NOT_FOUND")
    return schedule


def require_ordinary_bill(db: Session, rent_bill_id: UUID) -> None:
    """Refuse a legacy write to an installment-managed bill."""
    if installment_requests.approved_schedule(db, rent_bill_id) is not None:
        raise ApiError(409, "INSTALLMENT_PLAN_ACTIVE")


def _entry(payment: PaymentRow) -> InstallmentPayment:
    return InstallmentPayment(
        id=payment.id,
        amount=payment.amount,
        method=PaymentMethod(payment.method),
        status=EntryStatus(payment.status),
        received_on=payment.received_on,
        reason=payment.reason,
    )


def get_plan(db: Session, user: UserAccount, rent_bill_id: UUID) -> InstallmentPlan:
    """Read the approved schedule and full history of a bill visible to the caller."""
    _, _, _, prop, _ = rent_bills._find(db, user, rent_bill_id)
    schedule = _require_schedule(db, rent_bill_id)
    payments = _payments_for_bills(db, [rent_bill_id])[rent_bill_id]
    projection = project_plan(schedule, payments, rent_bills.today_jakarta())
    is_payable = projection.summary.remaining_amount > 0
    return InstallmentPlan(
        **projection.summary.model_dump(),
        installments=[
            InstallmentBalance(
                due_date=item.due_date,
                amount=item.amount,
                paid_amount=item.paid_amount,
                remaining_amount=item.remaining_amount,
            )
            for item in projection.installments
        ],
        payments=[_entry(payment) for payment in payments],
        can_upload_receipt=(
            user.role == UserRole.TENANT and is_payable and prop.bank_name is not None
        ),
        can_record_cash=user.role in (UserRole.OWNER, UserRole.MANAGER) and is_payable,
    )


def _get_payment(db: Session, rent_bill_id: UUID, payment_id: UUID) -> PaymentRow:
    payment = db.get(PaymentRow, payment_id)
    if payment is None or payment.rent_bill_id != rent_bill_id:
        raise ApiError(404, "INSTALLMENT_PAYMENT_NOT_FOUND")
    return payment


def get_receipt(
    db: Session,
    store: FileStore,
    user: UserAccount,
    rent_bill_id: UUID,
    payment_id: UUID,
) -> tuple[bytes, str]:
    """Return a receipt image belonging to an accessible installment payment."""
    rent_bills._find(db, user, rent_bill_id)
    _require_schedule(db, rent_bill_id)
    payment = _get_payment(db, rent_bill_id, payment_id)
    if payment.storage_key is None or payment.content_type is None:
        raise ApiError(404, "RECEIPT_NOT_FOUND")
    try:
        return store.get(payment.storage_key), payment.content_type
    except Exception:
        logger.exception("Reading installment receipt %s failed", payment.id)
        raise ApiError(500, "INTERNAL_ERROR") from None


def upload_receipt(
    db: Session,
    store: FileStore,
    user: UserAccount,
    rent_bill_id: UUID,
    amount: int,
    content: bytes,
) -> InstallmentPayment:
    """Store and queue a transfer receipt without crediting its amount."""
    row = rent_bills._find(db, user, rent_bill_id, lock=True)
    bill, _, _, prop, _ = row
    _require_schedule(db, bill.id)
    if prop.bank_name is None:
        raise ApiError(409, "PROPERTY_BANK_ACCOUNT_MISSING")
    content_type = rent_bills._receipt_type(content)
    payment_id = uuid4()
    key = f"installment-receipts/{bill.id}/{payment_id}"
    save_file(db, store, key, content, content_type)
    payment = PaymentRow(
        id=payment_id,
        rent_bill_id=bill.id,
        amount=amount,
        method=PaymentMethod.TRANSFER,
        status=EntryStatus.AWAITING_VERIFICATION,
        received_on=rent_bills.today_jakarta(),
        storage_key=key,
        content_type=content_type,
    )
    db.add(payment)
    db.flush()
    entry = _entry(payment)
    notifications.notify_installment_payment(
        db, row, entry, user, NotificationType.INSTALLMENT_RECEIPT_UPLOADED
    )
    return entry


def _require_available(
    schedule: Sequence[Installment], payments: Sequence[PaymentRow], amount: int
) -> None:
    credited = sum(
        payment.amount for payment in payments if payment.status == EntryStatus.RECORDED
    )
    if amount > sum(item.amount for item in schedule) - credited:
        raise ApiError(409, "INSTALLMENT_PAYMENT_EXCEEDS_BALANCE")


def _update_bill(
    db: Session,
    user: UserAccount,
    bill: RentBill,
    schedule: Sequence[Installment],
    payments: Sequence[PaymentRow],
    reason: str | None = None,
) -> None:
    recorded = [
        payment for payment in payments if payment.status == EntryStatus.RECORDED
    ]
    paid = sum(payment.amount for payment in recorded) == sum(
        item.amount for item in schedule
    )
    if paid and bill.payment_status != PaymentStatus.PAID:
        methods = {PaymentMethod(payment.method) for payment in recorded}
        rent_bills._record(
            db,
            bill,
            user,
            PaymentStatus.PAID,
            paid_on=max(payment.received_on for payment in recorded),
            method=next(iter(methods)) if len(methods) == 1 else None,
            notify=False,
        )
    elif not paid and bill.payment_status == PaymentStatus.PAID:
        rent_bills._record(
            db,
            bill,
            user,
            PaymentStatus.UNPAID,
            reason=reason,
            manual=True,
            notify=False,
        )
    else:
        payment_patterns.clear_summary(db, bill.lease_id)


def record_cash(
    db: Session,
    user: UserAccount,
    rent_bill_id: UUID,
    amount: int,
    received_on: date,
) -> InstallmentPayment:
    """Record received cash up to the balance available under the bill lock."""
    row = rent_bills._find(db, user, rent_bill_id, lock=True)
    bill = row[0]
    schedule = _require_schedule(db, bill.id)
    rent_bills._require_not_future(received_on)
    payments = _payments_for_bills(db, [bill.id])[bill.id]
    _require_available(schedule, payments, amount)
    payment = PaymentRow(
        rent_bill_id=bill.id,
        amount=amount,
        method=PaymentMethod.CASH,
        status=EntryStatus.RECORDED,
        received_on=received_on,
    )
    db.add(payment)
    payments.append(payment)
    _update_bill(db, user, bill, schedule, payments)
    db.flush()
    entry = _entry(payment)
    notifications.notify_installment_payment(
        db, row, entry, user, NotificationType.INSTALLMENT_PAYMENT_CHANGED
    )
    return entry


def _require_pending(payment: PaymentRow) -> None:
    if payment.status != EntryStatus.AWAITING_VERIFICATION:
        raise ApiError(409, "INSTALLMENT_PAYMENT_NOT_PENDING")


def verify_receipt(
    db: Session, user: UserAccount, rent_bill_id: UUID, payment_id: UUID
) -> InstallmentPayment:
    """Verify one pending receipt only if its amount still fits the bill."""
    row = rent_bills._find(db, user, rent_bill_id, lock=True)
    bill = row[0]
    schedule = _require_schedule(db, bill.id)
    payment = _get_payment(db, bill.id, payment_id)
    _require_pending(payment)
    payments = _payments_for_bills(db, [bill.id])[bill.id]
    _require_available(schedule, payments, payment.amount)
    payment.status = EntryStatus.RECORDED
    _update_bill(db, user, bill, schedule, payments)
    entry = _entry(payment)
    notifications.notify_installment_payment(
        db, row, entry, user, NotificationType.INSTALLMENT_PAYMENT_CHANGED
    )
    return entry


def reject_receipt(
    db: Session, user: UserAccount, rent_bill_id: UUID, payment_id: UUID, reason: str
) -> InstallmentPayment:
    """Reject a pending receipt and keep the image and reason in history."""
    row = rent_bills._find(db, user, rent_bill_id, lock=True)
    bill = row[0]
    _require_schedule(db, bill.id)
    payment = _get_payment(db, bill.id, payment_id)
    rent_bills._require_reason(reason)
    _require_pending(payment)
    payment.status = EntryStatus.REJECTED
    payment.reason = reason
    entry = _entry(payment)
    notifications.notify_installment_payment(
        db, row, entry, user, NotificationType.INSTALLMENT_PAYMENT_CHANGED
    )
    return entry


def void_payment(
    db: Session, user: UserAccount, rent_bill_id: UUID, payment_id: UUID, reason: str
) -> InstallmentPayment:
    """Void previously recorded credit and reopen the bill when it had been settled."""
    row = rent_bills._find(db, user, rent_bill_id, lock=True)
    bill = row[0]
    schedule = _require_schedule(db, bill.id)
    payment = _get_payment(db, bill.id, payment_id)
    rent_bills._require_reason(reason)
    if payment.status != EntryStatus.RECORDED:
        raise ApiError(409, "INSTALLMENT_PAYMENT_NOT_RECORDED")
    payment.status = EntryStatus.VOIDED
    payment.reason = reason
    payments = _payments_for_bills(db, [bill.id])[bill.id]
    _update_bill(db, user, bill, schedule, payments, reason=reason)
    entry = _entry(payment)
    notifications.notify_installment_payment(
        db, row, entry, user, NotificationType.INSTALLMENT_PAYMENT_CHANGED
    )
    return entry
