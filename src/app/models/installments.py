"""Installment requests and the schedule proposed at each revision."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.schemas.installments import InstallmentRequestStatus


def _now() -> datetime:
    return datetime.now(UTC)


class InstallmentRequest(Base):
    """One rent bill request, with immutable snapshots of every proposed schedule."""

    __tablename__ = "installment_requests"
    __table_args__ = (
        CheckConstraint("version >= 1", name="version"),
        CheckConstraint(
            "status IN ("
            + ", ".join(repr(status.value) for status in InstallmentRequestStatus)
            + ")",
            name="status",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    rent_bill_id: Mapped[UUID] = mapped_column(ForeignKey("rent_bills.id"), index=True)
    status: Mapped[str]
    version: Mapped[int]
    revisions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
