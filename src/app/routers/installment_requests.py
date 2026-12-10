"""Rent installment request and review operations."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Path, status

from app.routers.rent_bills import (
    Db,
    Management,
    Reader,
    RentBillId,
    Summarizer,
    Tenant,
)
from app.schemas.installments import (
    InstallmentRequest,
    InstallmentRequestList,
    InstallmentRequestReplacement,
    InstallmentRequestVersion,
    InstallmentScheduleInput,
)
from app.services import installment_requests, payment_patterns, rent_bills

router = APIRouter(tags=["installment-requests"])

RequestId = Annotated[UUID, Path(alias="requestId")]
REQUESTS = "/rent-bills/{rentBillId}/installment-requests"
REQUEST = REQUESTS + "/{requestId}"


@router.get("/installment-requests")
def list_pending_installment_requests(
    caller: Management, db: Db
) -> InstallmentRequestList:
    """List pending proposals on properties the caller manages."""
    return installment_requests.list_pending(db, caller.user)


@router.get(REQUESTS)
def list_bill_installment_requests(
    rent_bill_id: RentBillId,
    caller: Reader,
    db: Db,
) -> InstallmentRequestList:
    """List all proposals for a visible bill."""
    return installment_requests.list_for_bill(db, caller.user, rent_bill_id)


@router.post(REQUESTS, status_code=status.HTTP_201_CREATED)
def create_installment_request(
    rent_bill_id: RentBillId,
    body: InstallmentScheduleInput,
    caller: Tenant,
    db: Db,
) -> InstallmentRequest:
    """Propose a schedule for an outstanding bill."""
    return installment_requests.propose(
        db, caller.user, rent_bill_id, body.installments
    )


@router.put(REQUEST)
def replace_installment_request(
    rent_bill_id: RentBillId,
    request_id: RequestId,
    body: InstallmentRequestReplacement,
    caller: Tenant,
    db: Db,
) -> InstallmentRequest:
    """Replace the current pending schedule while keeping its history."""
    return installment_requests.replace(
        db,
        caller.user,
        rent_bill_id,
        request_id,
        body.version,
        body.installments,
    )


@router.post(REQUEST + "/withdrawal")
def withdraw_installment_request(
    rent_bill_id: RentBillId,
    request_id: RequestId,
    body: InstallmentRequestVersion,
    caller: Tenant,
    db: Db,
) -> InstallmentRequest:
    """Withdraw the Tenant's pending proposal."""
    return installment_requests.withdraw(
        db, caller.user, rent_bill_id, request_id, body.version
    )


@router.post(REQUEST + "/approval")
def approve_installment_request(
    rent_bill_id: RentBillId,
    request_id: RequestId,
    body: InstallmentRequestVersion,
    caller: Management,
    db: Db,
    background_tasks: BackgroundTasks,
    summarizer: Summarizer,
) -> InstallmentRequest:
    """Approve the pending proposal and activate its schedule."""
    result = installment_requests.decide(
        db,
        caller.user,
        rent_bill_id,
        request_id,
        body.version,
        approve=True,
    )
    lease_id = rent_bills.lease_id_of(db, rent_bill_id)
    db.commit()
    background_tasks.add_task(payment_patterns.regenerate_summary, lease_id, summarizer)
    return result


@router.post(REQUEST + "/decline")
def decline_installment_request(
    rent_bill_id: RentBillId,
    request_id: RequestId,
    body: InstallmentRequestVersion,
    caller: Management,
    db: Db,
) -> InstallmentRequest:
    """Decline the pending proposal."""
    return installment_requests.decide(
        db,
        caller.user,
        rent_bill_id,
        request_id,
        body.version,
        approve=False,
    )
