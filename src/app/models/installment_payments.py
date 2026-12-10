"""Individual payments against a scheduled rent bill."""

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.schemas.installment_payments import InstallmentPaymentStatus
from app.schemas.payments import PaymentMethod


def _now() -> datetime:
    return datetime.now(UTC)


class InstallmentPayment(Base):
    """One transfer receipt or cash record, including rejected or voided entries."""

    __tablename__ = "installment_payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "method IN (" + ", ".join(repr(item.value) for item in PaymentMethod) + ")",
            name="method",
        ),
        CheckConstraint(
            "status IN ("
            + ", ".join(repr(item.value) for item in InstallmentPaymentStatus)
            + ")",
            name="status",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    rent_bill_id: Mapped[UUID] = mapped_column(ForeignKey("rent_bills.id"), index=True)
    amount: Mapped[int]
    method: Mapped[str]
    status: Mapped[str]
    received_on: Mapped[date]
    reason: Mapped[str | None]
    storage_key: Mapped[str | None] = mapped_column(unique=True)
    content_type: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
