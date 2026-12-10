"""Operations on approved installment schedules and individual payments."""

from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    Form,
    Path,
    Response,
    UploadFile,
    status,
)

from app.routers.rent_bills import (
    Db,
    Management,
    Reader,
    RentBillId,
    Store,
    Summarizer,
    Tenant,
)
from app.schemas.installment_payments import (
    MAX_AMOUNT,
    InstallmentCashInput,
    InstallmentPayment,
    InstallmentPlan,
)
from app.schemas.payments import ReceiptRejectionInput
from app.services import installment_payments, payment_patterns, rent_bills

router = APIRouter(
    prefix="/rent-bills/{rentBillId}",
    tags=["installment-payments"],
)

PaymentId = Annotated[UUID, Path(alias="paymentId")]
PAYMENTS = "/installment-payments"
PAYMENT = PAYMENTS + "/{paymentId}"


def _commit_and_summarize(
    db: Db,
    rent_bill_id: UUID,
    background_tasks: BackgroundTasks,
    summarizer: Summarizer,
) -> None:
    lease_id = rent_bills.lease_id_of(db, rent_bill_id)
    db.commit()
    background_tasks.add_task(payment_patterns.regenerate_summary, lease_id, summarizer)


@router.get("/installment-plan")
def get_installment_plan(
    rent_bill_id: RentBillId, caller: Reader, db: Db
) -> InstallmentPlan:
    """Return the approved schedule, balances and individual payment entries."""
    return installment_payments.get_plan(db, caller.user, rent_bill_id)


@router.post(PAYMENTS + "/receipts", status_code=status.HTTP_201_CREATED)
def upload_installment_receipt(
    rent_bill_id: RentBillId,
    caller: Tenant,
    db: Db,
    store: Store,
    file: Annotated[UploadFile, File(json_schema_extra={"format": "binary"})],
    amount: Annotated[int, Form(gt=0, le=MAX_AMOUNT, description="In rupiah.")],
) -> InstallmentPayment:
    """Upload a receipt with the transfer amount, pending management review."""
    content = file.file.read(rent_bills.MAX_RECEIPT_BYTES + 1)
    return installment_payments.upload_receipt(
        db, store, caller.user, rent_bill_id, amount, content
    )


@router.post(PAYMENTS + "/cash", status_code=status.HTTP_201_CREATED)
def record_installment_cash(
    rent_bill_id: RentBillId,
    body: InstallmentCashInput,
    caller: Management,
    db: Db,
    background_tasks: BackgroundTasks,
    summarizer: Summarizer,
) -> InstallmentPayment:
    """Record cash and apply it to the earliest unpaid amounts."""
    payment = installment_payments.record_cash(
        db, caller.user, rent_bill_id, body.amount, body.received_on
    )
    _commit_and_summarize(db, rent_bill_id, background_tasks, summarizer)
    return payment


@router.get(
    PAYMENT + "/receipt",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}},
)
def get_installment_receipt(
    rent_bill_id: RentBillId,
    payment_id: PaymentId,
    caller: Reader,
    db: Db,
    store: Store,
) -> Response:
    """Return the proof of a single transfer."""
    content, content_type = installment_payments.get_receipt(
        db, store, caller.user, rent_bill_id, payment_id
    )
    return Response(content=content, media_type=content_type)


@router.post(PAYMENT + "/verification")
def verify_installment_receipt(
    rent_bill_id: RentBillId,
    payment_id: PaymentId,
    caller: Management,
    db: Db,
    background_tasks: BackgroundTasks,
    summarizer: Summarizer,
) -> InstallmentPayment:
    """Credit a transfer after verifying its receipt."""
    payment = installment_payments.verify_receipt(
        db, caller.user, rent_bill_id, payment_id
    )
    _commit_and_summarize(db, rent_bill_id, background_tasks, summarizer)
    return payment


@router.post(PAYMENT + "/rejection")
def reject_installment_receipt(
    rent_bill_id: RentBillId,
    payment_id: PaymentId,
    body: ReceiptRejectionInput,
    caller: Management,
    db: Db,
) -> InstallmentPayment:
    """Reject one receipt with a reason without crediting the transfer."""
    return installment_payments.reject_receipt(
        db, caller.user, rent_bill_id, payment_id, body.reason
    )


@router.post(PAYMENT + "/void")
def void_installment_payment(
    rent_bill_id: RentBillId,
    payment_id: PaymentId,
    body: ReceiptRejectionInput,
    caller: Management,
    db: Db,
    background_tasks: BackgroundTasks,
    summarizer: Summarizer,
) -> InstallmentPayment:
    """Reverse recorded credit while retaining the entry and void reason."""
    payment = installment_payments.void_payment(
        db, caller.user, rent_bill_id, payment_id, body.reason
    )
    _commit_and_summarize(db, rent_bill_id, background_tasks, summarizer)
    return payment
