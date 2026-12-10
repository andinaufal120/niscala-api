"""Recording, verifying, allocating, and correcting rent installment payments."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from uuid import uuid4

import pytest
from rent_bill_support import (
    GIF_BYTES,
    JAKARTA,
    MEGABYTE,
    assert_error,
    assert_field_error,
    assert_not_found,
    assert_refused,
    bill_url,
    clear_bank_account,
    days_ago,
    days_ahead,
    jpeg,
    png,
    today,
)

PLAN = "/installment-plan"
PAYMENTS = "/installment-payments"
FIRST_AMOUNT = 400_000
SECOND_AMOUNT = 600_000
TOTAL = FIRST_AMOUNT + SECOND_AMOUNT
FIRST_DUE = today()
SECOND_DUE = days_ahead(10)


@pytest.fixture
def bill(make_rent_bill, scene):
    return make_rent_bill(scene.tenant.lease, amount=TOTAL, due_date=days_ago(5))


@pytest.fixture
def scheduled(client, scene, bill):
    requests_url = bill_url(bill, "/installment-requests")
    proposal = client.post(
        requests_url,
        headers=scene.tenant_in.headers,
        json={
            "installments": [
                {"amount": FIRST_AMOUNT, "dueDate": FIRST_DUE.isoformat()},
                {"amount": SECOND_AMOUNT, "dueDate": SECOND_DUE.isoformat()},
            ]
        },
    )
    assert proposal.status_code == 201, proposal.text
    proposal = proposal.json()
    approval = client.post(
        f"{requests_url}/{proposal['id']}/approval",
        headers=scene.owner_in.headers,
        json={"version": proposal["version"]},
    )
    assert approval.status_code == 200, approval.text
    return bill


def upload(client, headers, bill, amount, content=None):
    return client.post(
        bill_url(bill, f"{PAYMENTS}/receipts"),
        headers=headers,
        data={"amount": amount},
        files={
            "file": ("proof.jpg", png() if content is None else content, "image/jpeg")
        },
    )


def cash(client, headers, bill, amount, received_on=None):
    return client.post(
        bill_url(bill, f"{PAYMENTS}/cash"),
        headers=headers,
        json={"amount": amount, "receivedOn": (received_on or today()).isoformat()},
    )


def action(client, headers, bill, payment, name, **body):
    return client.post(
        bill_url(bill, f"{PAYMENTS}/{payment['id']}/{name}"),
        headers=headers,
        json=body or None,
    )


def read_plan(client, headers, bill):
    return ok(client.get(bill_url(bill, PLAN), headers=headers))


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def payment_state(client, scene, bill):
    return ok(client.get(bill_url(bill), headers=scene.tenant_in.headers))["payment"]


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [
        ("get", PLAN, 200),
        ("post", f"{PAYMENTS}/receipts", 201),
        ("post", f"{PAYMENTS}/cash", 201),
        ("get", f"{PAYMENTS}/{{paymentId}}/receipt", 200),
        ("post", f"{PAYMENTS}/{{paymentId}}/verification", 200),
        ("post", f"{PAYMENTS}/{{paymentId}}/rejection", 200),
        ("post", f"{PAYMENTS}/{{paymentId}}/void", 200),
    ],
)
def test_installment_payment_operations_are_declared(openapi, method, path, status):
    operation = openapi.operation(method, f"/rent-bills/{{rentBillId}}{path}")
    assert str(status) in operation["responses"]


def test_an_unscheduled_bill_has_no_installment_plan(client, scene, bill):
    response = client.get(bill_url(bill, PLAN), headers=scene.tenant_in.headers)
    assert_error(response, 404, "INSTALLMENT_PLAN_NOT_FOUND")


def test_an_approved_plan_keeps_the_original_bill_and_starts_with_zero_paid(
    client, scene, scheduled
):
    plan = read_plan(client, scene.tenant_in.headers, scheduled)
    assert plan["paidAmount"] == 0
    assert plan["remainingAmount"] == TOTAL
    assert plan["overdueAmount"] == 0
    assert plan["nextDueDate"] == FIRST_DUE.isoformat()
    assert plan["payments"] == []
    assert [
        (row["dueDate"], row["amount"], row["paidAmount"], row["remainingAmount"])
        for row in plan["installments"]
    ] == [
        (FIRST_DUE.isoformat(), FIRST_AMOUNT, 0, FIRST_AMOUNT),
        (SECOND_DUE.isoformat(), SECOND_AMOUNT, 0, SECOND_AMOUNT),
    ]
    detail = ok(client.get(bill_url(scheduled), headers=scene.tenant_in.headers))
    assert detail["amount"] == TOTAL
    assert detail["dueDate"] == days_ago(5).isoformat()
    assert detail["daysOverdue"] == 0
    assert detail["canUploadReceipt"] is False
    expected = {
        "paidAmount": 0,
        "remainingAmount": TOTAL,
        "overdueAmount": 0,
        "nextDueDate": FIRST_DUE.isoformat(),
    }
    assert expected.items() <= detail["installmentPlan"].items()
    bills = ok(client.get("/rent-bills", headers=scene.tenant_in.headers))["items"]
    summary = next(bill for bill in bills if bill["id"] == str(scheduled.id))
    assert expected.items() <= summary["installmentPlan"].items()


def test_part_payments_cover_the_earliest_due_installment_then_the_next(
    client, scene, scheduled
):
    first = ok(
        cash(client, scene.owner_in.headers, scheduled, 250_000, days_ago(1)), 201
    )
    assert (first["amount"], first["method"], first["status"], first["receivedOn"]) == (
        250_000,
        "cash",
        "recorded",
        days_ago(1).isoformat(),
    )
    transfer = ok(upload(client, scene.tenant_in.headers, scheduled, 300_000), 201)
    credited = ok(
        action(client, scene.manager_in.headers, scheduled, transfer, "verification")
    )
    assert credited["id"] == transfer["id"]
    assert (credited["amount"], credited["method"], credited["status"]) == (
        300_000,
        "transfer",
        "recorded",
    )

    plan = read_plan(client, scene.owner_in.headers, scheduled)
    assert plan["paidAmount"] == 550_000
    assert plan["remainingAmount"] == 450_000
    assert plan["nextDueDate"] == SECOND_DUE.isoformat()
    assert [row["paidAmount"] for row in plan["installments"]] == [400_000, 150_000]
    assert payment_state(client, scene, scheduled)["status"] == "unpaid"

    ok(cash(client, scene.manager_in.headers, scheduled, plan["remainingAmount"]), 201)
    paid = read_plan(client, scene.tenant_in.headers, scheduled)
    assert paid["paidAmount"] == TOTAL
    assert paid["remainingAmount"] == paid["overdueAmount"] == 0
    assert paid["nextDueDate"] is None
    assert payment_state(client, scene, scheduled)["status"] == "paid"


def test_pending_and_rejected_receipts_leave_arrears_unchanged(
    client, scene, scheduled, monkeypatch
):
    monkeypatch.setattr("app.services.rent_bills.today_jakarta", lambda: days_ahead(2))
    first = ok(upload(client, scene.tenant_in.headers, scheduled, 125_000), 201)
    second = ok(
        upload(client, scene.tenant_in.headers, scheduled, 200_000, jpeg()), 201
    )
    assert first["id"] != second["id"]
    assert first["status"] == second["status"] == "awaitingVerification"

    before = read_plan(client, scene.tenant_in.headers, scheduled)
    assert before["remainingAmount"] == TOTAL
    assert before["overdueAmount"] == FIRST_AMOUNT
    rejected = ok(
        action(
            client,
            scene.owner_in.headers,
            scheduled,
            first,
            "rejection",
            reason="Wrong account.",
        )
    )
    assert rejected["reason"] == "Wrong account."
    assert rejected["status"] == "rejected"
    after_rejection = read_plan(client, scene.tenant_in.headers, scheduled)
    assert after_rejection["overdueAmount"] == FIRST_AMOUNT
    assert after_rejection["remainingAmount"] == TOTAL

    ok(action(client, scene.manager_in.headers, scheduled, second, "verification"))
    after_verification = read_plan(client, scene.tenant_in.headers, scheduled)
    assert after_verification["overdueAmount"] == FIRST_AMOUNT - 200_000
    assert after_verification["remainingAmount"] == TOTAL - 200_000
    assert {p["id"]: p["status"] for p in after_verification["payments"]} == {
        first["id"]: "rejected",
        second["id"]: "recorded",
    }


def test_transfer_receipt_retains_upload_date_when_verified_later(
    client, scene, scheduled, monkeypatch
):
    before = datetime.now(JAKARTA).date()
    transfer = ok(upload(client, scene.tenant_in.headers, scheduled, FIRST_AMOUNT), 201)
    after = datetime.now(JAKARTA).date()
    monkeypatch.setattr("app.services.rent_bills.today_jakarta", lambda: days_ahead(2))
    verified = ok(
        action(client, scene.owner_in.headers, scheduled, transfer, "verification")
    )
    assert verified["receivedOn"] in {
        today().isoformat(),
        before.isoformat(),
        after.isoformat(),
    }


def test_each_receipt_can_be_downloaded_independently_by_authorized_readers(
    client, scene, scheduled
):
    first = ok(upload(client, scene.tenant_in.headers, scheduled, 100_000), 201)
    second = ok(
        upload(client, scene.tenant_in.headers, scheduled, 200_000, jpeg()), 201
    )
    for item, contents, media_type in (
        (first, png(), "image/png"),
        (second, jpeg(), "image/jpeg"),
    ):
        url = bill_url(scheduled, f"{PAYMENTS}/{item['id']}/receipt")
        for who in (scene.tenant_in, scene.owner_in, scene.manager_in):
            receipt = client.get(url, headers=who.headers)
            assert receipt.status_code == 200, receipt.text
            assert receipt.headers["content-type"] == media_type
            assert receipt.content == contents


def test_overpayment_from_cash_or_competing_receipts_cannot_be_credited(
    client, scene, scheduled
):
    assert_refused(
        cash(client, scene.owner_in.headers, scheduled, TOTAL + 1),
        "INSTALLMENT_PAYMENT_EXCEEDS_BALANCE",
    )
    first = ok(upload(client, scene.tenant_in.headers, scheduled, 600_000), 201)
    second = ok(upload(client, scene.tenant_in.headers, scheduled, 600_000), 201)
    ok(action(client, scene.owner_in.headers, scheduled, first, "verification"))
    before = read_plan(client, scene.owner_in.headers, scheduled)
    assert_refused(
        action(client, scene.manager_in.headers, scheduled, second, "verification"),
        "INSTALLMENT_PAYMENT_EXCEEDS_BALANCE",
    )
    assert read_plan(client, scene.owner_in.headers, scheduled) == before


def test_concurrent_cash_and_verification_cannot_both_overfill_the_balance(
    client, scene, scheduled
):
    transfer = ok(upload(client, scene.tenant_in.headers, scheduled, 600_000), 201)
    start = Barrier(2, timeout=10)

    def verify():
        start.wait()
        return action(
            client, scene.owner_in.headers, scheduled, transfer, "verification"
        )

    def record():
        start.wait()
        return cash(client, scene.manager_in.headers, scheduled, 600_000)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(verify)
        second = pool.submit(record)
        results = (first.result(timeout=20), second.result(timeout=20))
    assert sum(result.is_success for result in results) == 1
    for failed in (result for result in results if not result.is_success):
        assert_refused(failed, "INSTALLMENT_PAYMENT_EXCEEDS_BALANCE")
    assert (
        read_plan(client, scene.tenant_in.headers, scheduled)["paidAmount"] == 600_000
    )


def test_voiding_reopens_a_paid_bill_and_reallocates_surviving_payments(
    client, scene, scheduled, monkeypatch
):
    cash_payment = ok(
        cash(client, scene.owner_in.headers, scheduled, 500_000, days_ago(1)), 201
    )
    transfer = ok(upload(client, scene.tenant_in.headers, scheduled, 500_000), 201)
    ok(action(client, scene.manager_in.headers, scheduled, transfer, "verification"))
    assert payment_state(client, scene, scheduled)["status"] == "paid"

    monkeypatch.setattr("app.services.rent_bills.today_jakarta", lambda: days_ahead(12))
    voided = ok(
        action(
            client,
            scene.manager_in.headers,
            scheduled,
            cash_payment,
            "void",
            reason="Extra zero.",
        )
    )
    assert (voided["id"], voided["amount"], voided["status"], voided["reason"]) == (
        cash_payment["id"],
        500_000,
        "voided",
        "Extra zero.",
    )
    reopened = read_plan(client, scene.tenant_in.headers, scheduled)
    assert reopened["paidAmount"] == reopened["remainingAmount"] == 500_000
    assert reopened["overdueAmount"] == 500_000
    assert [row["paidAmount"] for row in reopened["installments"]] == [400_000, 100_000]
    assert payment_state(client, scene, scheduled)["status"] == "unpaid"

    replacement = ok(
        cash(client, scene.owner_in.headers, scheduled, 50_000, days_ago(1)), 201
    )
    assert replacement["receivedOn"] == days_ago(1).isoformat()
    final = read_plan(client, scene.tenant_in.headers, scheduled)
    assert final["remainingAmount"] == 450_000
    assert {p["id"]: p["status"] for p in final["payments"]} == {
        cash_payment["id"]: "voided",
        transfer["id"]: "recorded",
        replacement["id"]: "recorded",
    }


def test_rejected_and_voided_payments_cannot_be_credited_again(
    client, scene, scheduled
):
    transfer = ok(upload(client, scene.tenant_in.headers, scheduled, 100_000), 201)
    owner = scene.owner_in.headers
    assert_refused(
        action(client, owner, scheduled, transfer, "void", reason="Mistake."),
        "INSTALLMENT_PAYMENT_NOT_RECORDED",
    )
    ok(action(client, owner, scheduled, transfer, "rejection", reason="Unreadable."))
    assert_refused(
        action(client, owner, scheduled, transfer, "verification"),
        "INSTALLMENT_PAYMENT_NOT_PENDING",
    )
    payment = ok(cash(client, owner, scheduled, 100_000), 201)
    ok(action(client, owner, scheduled, payment, "void", reason="Wrong bill."))
    assert_refused(
        action(client, owner, scheduled, payment, "void", reason="Wrong bill."),
        "INSTALLMENT_PAYMENT_NOT_RECORDED",
    )


def test_duplicate_verification_cannot_credit_a_receipt_twice(client, scene, scheduled):
    transfer = ok(upload(client, scene.tenant_in.headers, scheduled, 100_000), 201)
    owner = scene.owner_in.headers
    ok(action(client, owner, scheduled, transfer, "verification"))
    assert_refused(
        action(client, owner, scheduled, transfer, "verification"),
        "INSTALLMENT_PAYMENT_NOT_PENDING",
    )
    assert read_plan(client, owner, scheduled)["paidAmount"] == 100_000


def test_restricted_manager_can_handle_receipts_cash_and_corrections(
    client, scene, scheduled, make_manager
):
    manager_record = make_manager(
        scene.owner, [scene.prop], user=scene.manager, activated=True
    )
    setting = client.put(
        f"/managers/{manager_record.id}/properties/{scene.prop.id}/installment-review-permission",
        headers=scene.owner_in.headers,
        json={"canDecide": False},
    )
    assert setting.status_code == 200, setting.text
    receipt = ok(upload(client, scene.tenant_in.headers, scheduled, FIRST_AMOUNT), 201)
    manager = scene.manager_in.headers
    ok(action(client, manager, scheduled, receipt, "verification"))
    payment = ok(cash(client, manager, scheduled, 100_000), 201)
    ok(action(client, manager, scheduled, payment, "void", reason="Duplicate entry."))
    assert read_plan(client, manager, scheduled)["paidAmount"] == FIRST_AMOUNT


def test_people_outside_the_property_cannot_read_or_change_installment_payments(
    client, scene, scheduled, make_user, make_room, make_verified_tenant, sign_in
):
    from app.schemas.auth import UserRole

    stranger = make_verified_tenant(make_room(scene.prop, number="A2"))
    manager = make_user(role=UserRole.MANAGER)
    owner = make_user(role=UserRole.OWNER)
    payment = ok(upload(client, scene.tenant_in.headers, scheduled, 100_000), 201)
    url = bill_url(scheduled, f"{PAYMENTS}/{payment['id']}/receipt")
    for user in (stranger.user, manager, owner):
        headers = sign_in(user).headers
        assert_not_found(client.get(bill_url(scheduled, PLAN), headers=headers))
        assert_not_found(client.get(url, headers=headers))
    assert_not_found(upload(client, sign_in(stranger.user).headers, scheduled, 50_000))
    assert_not_found(
        action(client, sign_in(manager).headers, scheduled, payment, "verification")
    )
    assert_not_found(cash(client, sign_in(owner).headers, scheduled, 100_000))


def test_an_authorized_reader_cannot_fetch_a_missing_installment_receipt(
    client, scene, scheduled
):
    payment = ok(cash(client, scene.owner_in.headers, scheduled, 100_000), 201)
    response = client.get(
        bill_url(scheduled, f"{PAYMENTS}/{payment['id']}/receipt"),
        headers=scene.tenant_in.headers,
    )
    assert_error(response, 404, "RECEIPT_NOT_FOUND")


def test_unknown_payment_is_not_found_for_receipt_download_or_verification(
    client, scene, scheduled
):
    unknown = {"id": str(uuid4())}
    downloaded = client.get(
        bill_url(scheduled, f"{PAYMENTS}/{unknown['id']}/receipt"),
        headers=scene.tenant_in.headers,
    )
    verified = action(
        client, scene.owner_in.headers, scheduled, unknown, "verification"
    )
    for response in (downloaded, verified):
        assert_error(response, 404, "INSTALLMENT_PAYMENT_NOT_FOUND")


@pytest.mark.parametrize("method", ["cash", "transfer"])
@pytest.mark.parametrize("amount", [0, -1])
def test_payment_amounts_must_be_positive(client, scene, scheduled, method, amount):
    if method == "cash":
        response = cash(client, scene.owner_in.headers, scheduled, amount)
    else:
        response = upload(client, scene.tenant_in.headers, scheduled, amount)
    assert response.status_code == 422, response.text
    assert response.json()["field"] == "amount"
    assert read_plan(client, scene.tenant_in.headers, scheduled)["payments"] == []


def test_cash_received_date_cannot_be_in_the_future(client, scene, scheduled):
    response = cash(
        client, scene.owner_in.headers, scheduled, FIRST_AMOUNT, days_ahead(1)
    )
    assert_field_error(response, "RECEIVED_ON_IN_FUTURE", "receivedOn")


@pytest.mark.parametrize(
    ("content", "code"),
    [(GIF_BYTES, "RECEIPT_TYPE_INVALID"), (png(5 * MEGABYTE + 1), "RECEIPT_TOO_LARGE")],
)
def test_installment_receipt_files_follow_receipt_requirements(
    client, scene, scheduled, content, code
):
    response = upload(client, scene.tenant_in.headers, scheduled, FIRST_AMOUNT, content)
    assert_field_error(response, code, "file")
    assert read_plan(client, scene.tenant_in.headers, scheduled)["payments"] == []


def test_installment_transfers_need_a_property_bank_account(
    client, database, scene, scheduled
):
    clear_bank_account(database, scene.prop)
    assert_refused(
        upload(client, scene.tenant_in.headers, scheduled, FIRST_AMOUNT),
        "PROPERTY_BANK_ACCOUNT_MISSING",
    )


def test_payment_rejection_and_void_require_a_reason(client, scene, scheduled):
    transfer = ok(upload(client, scene.tenant_in.headers, scheduled, FIRST_AMOUNT), 201)
    owner = scene.owner_in.headers
    assert_field_error(
        action(client, owner, scheduled, transfer, "rejection", reason=" "),
        "REASON_REQUIRED",
        "reason",
    )
    ok(action(client, owner, scheduled, transfer, "verification"))
    assert_field_error(
        action(client, owner, scheduled, transfer, "void", reason="   "),
        "REASON_REQUIRED",
        "reason",
    )


def test_full_bill_endpoints_cannot_bypass_an_approved_schedule(
    client, scene, scheduled
):
    owner = scene.owner_in.headers
    tenant = scene.tenant_in.headers
    responses = [
        client.put(
            bill_url(scheduled, "/receipt"),
            files={"file": ("receipt.png", png(), "image/png")},
            headers=tenant,
        ),
        client.post(bill_url(scheduled, "/verification"), headers=owner),
        client.post(
            bill_url(scheduled, "/rejection"),
            json={"reason": "Unreadable."},
            headers=owner,
        ),
        client.post(
            bill_url(scheduled, "/cash-payment"),
            json={"receivedOn": today().isoformat()},
            headers=owner,
        ),
        client.post(
            bill_url(scheduled, "/status-changes"),
            json={
                "status": "paid",
                "reason": "Corrected.",
                "method": "cash",
                "receivedOn": today().isoformat(),
            },
            headers=owner,
        ),
    ]
    for response in responses:
        assert_refused(response, "INSTALLMENT_PLAN_ACTIVE")
    assert read_plan(client, tenant, scheduled)["paidAmount"] == 0


def test_installment_plan_rejects_missing_authentication_and_admins(
    client, scene, scheduled, admin_in
):
    url = bill_url(scheduled, PLAN)
    assert_error(client.get(url), 401, "ACCESS_TOKEN_INVALID")
    assert_error(client.get(url, headers=admin_in.headers), 403, "FORBIDDEN")
    assert_error(
        cash(client, scene.tenant_in.headers, scheduled, FIRST_AMOUNT), 403, "FORBIDDEN"
    )
    assert_error(
        upload(client, scene.owner_in.headers, scheduled, FIRST_AMOUNT),
        403,
        "FORBIDDEN",
    )


def test_a_nonexistent_bill_does_not_expose_an_installment_plan(client, scene):
    response = client.get(
        f"/rent-bills/{uuid4()}{PLAN}", headers=scene.owner_in.headers
    )
    assert_not_found(response)
