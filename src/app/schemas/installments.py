"""Schemas for rent installment requests and their review permission."""

from datetime import date
from enum import StrEnum
from uuid import UUID

from pydantic import Field

from app.schemas.base import ApiModel


class InstallmentRequestStatus(StrEnum):
    """Where a proposal is in its review."""

    PENDING = "pending"
    APPROVED = "approved"
    DECLINED = "declined"
    WITHDRAWN = "withdrawn"
    CLOSED = "closed"


class Installment(ApiModel):
    """One proposed amount and due date."""

    amount: int = Field(strict=True, description="In whole rupiah.")
    due_date: date


class InstallmentScheduleInput(ApiModel):
    """A proposed schedule for the full outstanding bill."""

    installments: list[Installment]


class InstallmentRequestVersion(ApiModel):
    """The version the caller has read and wants to act on."""

    version: int = Field(ge=1, strict=True)


class InstallmentRequestReplacement(
    InstallmentScheduleInput, InstallmentRequestVersion
):
    """A proposed replacement for the current pending schedule."""


class InstallmentRevision(InstallmentRequestReplacement):
    """A saved schedule at a particular version."""


class InstallmentRequestContext(ApiModel):
    """Identifying details for a management review queue item."""

    tenant_name: str
    room_number: str
    property_name: str


class InstallmentRequest(ApiModel):
    """A request with its current proposal and earlier versions."""

    id: UUID
    rent_bill_id: UUID
    status: InstallmentRequestStatus
    version: int
    installments: list[Installment]
    revisions: list[InstallmentRevision]
    can_decide: bool
    context: InstallmentRequestContext | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class InstallmentRequestList(ApiModel):
    """Requests that are visible to the caller."""

    items: list[InstallmentRequest]
    can_submit: bool = False


class InstallmentReviewPermission(ApiModel):
    """Whether a Manager assignment can approve and decline requests."""

    can_decide: bool = Field(strict=True)
