"""Payment entries and balances for an approved installment schedule."""

import datetime as dt
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field

from app.schemas.base import ApiModel
from app.schemas.payments import InstallmentPlanSummary, PaymentMethod

# Amounts use the same integer range as a rent bill.
MAX_AMOUNT = 2_147_483_647
Amount = Annotated[int, Field(gt=0, le=MAX_AMOUNT, description="In rupiah.")]


class InstallmentPaymentStatus(StrEnum):
    """The review or correction state of a payment entry."""

    AWAITING_VERIFICATION = "awaitingVerification"
    RECORDED = "recorded"
    REJECTED = "rejected"
    VOIDED = "voided"


class InstallmentBalance(ApiModel):
    """An approved installment with its allocated credit."""

    due_date: dt.date
    amount: int
    paid_amount: int
    remaining_amount: int


class InstallmentPayment(ApiModel):
    """One transfer receipt or cash entry in an installment payment history."""

    id: UUID
    amount: int
    method: PaymentMethod
    status: InstallmentPaymentStatus
    received_on: dt.date
    reason: str | None


class InstallmentPlan(InstallmentPlanSummary):
    """The agreed schedule, allocations, and payment history for a rent bill."""

    installments: list[InstallmentBalance]
    payments: list[InstallmentPayment]
    can_upload_receipt: bool
    can_record_cash: bool


class InstallmentCashInput(ApiModel):
    """A cash amount and the date it was received."""

    amount: Amount
    received_on: dt.date = Field(description="Not after today.")
