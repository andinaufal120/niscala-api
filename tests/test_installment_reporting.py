"""Installment notifications, compatibility, and rent-bill payment patterns."""

from datetime import timedelta

import pytest
from notification_support import PUSH_TOKEN, assert_not_found, save_settings, unassign
from rent_bill_support import TODAY, at_noon_jakarta, bill_url, png
from sqlalchemy.orm import Session

from app.schemas.auth import UserRole

REQUESTS = "/installment-requests"
PAYMENTS = "/installment-payments"
CAPABILITY = {"X-Niscala-Installments": "1"}
SUBMITTED = "installmentRequestSubmitted"
DECIDED = "installmentRequestDecided"
REMINDER = "installmentDueDateReminder"
OVERDUE = "installmentOverdue"
PAYMENT_CHANGED = "installmentPaymentChanged"
RECEIPT_UPLOADED = "installmentReceiptUploaded"
CASH_RECORDED = "installmentCashPaymentRecorded"


def day(offset):
    return TODAY + timedelta(days=offset)


def response_json(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def propose(client, scene, bill, *amounts_and_offsets):
    installments = [
        {"amount": amount, "dueDate": day(offset).isoformat()}
        for amount, offset in amounts_and_offsets
    ]
    return response_json(
        client.post(
            bill_url(bill, REQUESTS),
            json={"installments": installments},
            headers=scene.tenant_in.headers,
        ),
        201,
    )


def decide(client, scene, bill, proposal, action="approval"):
    return response_json(
        client.post(
            bill_url(bill, f"{REQUESTS}/{proposal['id']}/{action}"),
            json={"version": proposal["version"]},
            headers=scene.owner_in.headers,
        )
    )


def approve(client, scene, bill, *amounts_and_offsets):
    proposal = propose(client, scene, bill, *amounts_and_offsets)
    decide(client, scene, bill, proposal)


def record_cash(client, signed_in, bill, amount, received_on):
    return response_json(
        client.post(
            bill_url(bill, f"{PAYMENTS}/cash"),
            json={"amount": amount, "receivedOn": received_on.isoformat()},
            headers=signed_in.headers,
        ),
        201,
    )


def upload_transfer(client, scene, bill, amount):
    return response_json(
        client.post(
            bill_url(bill, f"{PAYMENTS}/receipts"),
            data={"amount": str(amount)},
            files={"file": ("receipt.png", png(), "image/png")},
            headers=scene.tenant_in.headers,
        ),
        201,
    )


def payment_action(client, signed_in, bill, payment, action, **body):
    return response_json(
        client.post(
            bill_url(bill, f"{PAYMENTS}/{payment['id']}/{action}"),
            json=body or None,
            headers=signed_in.headers,
        )
    )


def inbox(client, signed_in, *, capable=True):
    headers = {**signed_in.headers, **CAPABILITY} if capable else signed_in.headers
    return response_json(client.get("/notifications", headers=headers))


def of_type(client, signed_in, event):
    return [item for item in inbox(client, signed_in)["items"] if item["type"] == event]


def register(client, signed_in, token, *, capable):
    body = {"token": token}
    if capable:
        body["supportsInstallments"] = True
    response = client.put(PUSH_TOKEN, json=body, headers=signed_in.headers)
    assert response.status_code == 204, response.text


def run_notices(database):
    from app.services.notifications import send_due_date_reminders, send_overdue_notices

    with Session(database) as db:
        send_due_date_reminders(db)
        send_overdue_notices(db)
        db.commit()


def set_today(monkeypatch, offset):
    monkeypatch.setattr("app.services.rent_bills.today_jakarta", lambda: day(offset))


def facts(client, scene):
    payload = response_json(
        client.get(
            f"/properties/{scene.prop.id}/payment-patterns",
            headers=scene.owner_in.headers,
        )
    )
    (pattern,) = payload["items"]
    return (
        pattern["countedBillCount"],
        pattern["onTimeCount"],
        pattern["averageDaysLate"],
        pattern["arrears"],
        pattern["atRisk"],
    )


@pytest.fixture
def bill(scene, make_rent_bill):
    return make_rent_bill(
        scene.tenant.lease,
        amount=1_000_000,
        due_date=day(-4),
        created_at=at_noon_jakarta(day(-14)),
    )


def test_submission_and_revision_notify_only_management_of_the_property(
    client, scene, bill, make_user, sign_in, database
):
    unrelated = sign_in(make_user(role=UserRole.MANAGER))
    pending = propose(client, scene, bill, (400_000, 4), (600_000, 8))
    replacement = [
        {"amount": 250_000, "dueDate": day(5).isoformat()},
        {"amount": 750_000, "dueDate": day(9).isoformat()},
    ]
    response_json(
        client.put(
            bill_url(bill, f"{REQUESTS}/{pending['id']}"),
            json={"version": pending["version"], "installments": replacement},
            headers=scene.tenant_in.headers,
        )
    )

    for recipient in (scene.owner_in, scene.manager_in):
        notifications = of_type(client, recipient, SUBMITTED)
        assert len(notifications) == 2
        assert {n["rentBill"]["rentBillId"] for n in notifications} == {str(bill.id)}
        assert {n["property"]["id"] for n in notifications} == {str(scene.prop.id)}
        assert {n["installmentRequestId"] for n in notifications} == {pending["id"]}
        assert {n["installmentRequestStatus"] for n in notifications} == {"pending"}
    assert of_type(client, scene.tenant_in, SUBMITTED) == []
    assert of_type(client, unrelated, SUBMITTED) == []
    unassign(database, scene.manager, scene.prop)
    assert of_type(client, scene.manager_in, SUBMITTED) == []


@pytest.mark.parametrize("action", ["approval", "decline"])
def test_management_decision_notifies_the_tenant_once(client, scene, bill, action):
    pending = propose(client, scene, bill, (500_000, 4), (500_000, 9))
    decide(client, scene, bill, pending, action)
    retried = client.post(
        bill_url(bill, f"{REQUESTS}/{pending['id']}/{action}"),
        json={"version": pending["version"]},
        headers=scene.owner_in.headers,
    )
    assert retried.status_code == 409, retried.text

    (notification,) = of_type(client, scene.tenant_in, DECIDED)
    assert notification["rentBill"]["rentBillId"] == str(bill.id)
    assert notification["installmentRequestId"] == pending["id"]
    expected = "approved" if action == "approval" else "declined"
    assert notification["installmentRequestStatus"] == expected
    assert of_type(client, scene.owner_in, DECIDED) == []
    assert of_type(client, scene.manager_in, DECIDED) == []


def test_old_client_keeps_ordinary_events_and_excludes_installment_unread_count(
    client, scene, bill, make_rent_bill
):
    ordinary = make_rent_bill(scene.tenant.lease, period_start=day(-40))
    response_json(
        client.put(
            bill_url(ordinary, "/receipt"),
            files={"file": ("receipt.png", png(), "image/png")},
            headers=scene.tenant_in.headers,
        )
    )
    propose(client, scene, bill, (500_000, 4), (500_000, 9))

    legacy = inbox(client, scene.owner_in, capable=False)
    current = inbox(client, scene.owner_in)
    assert [item["type"] for item in legacy["items"]] == ["receiptUploaded"]
    assert "installmentRequestId" not in legacy["items"][0]
    assert "installmentPaymentId" not in legacy["items"][0]
    assert legacy["unreadCount"] == 1
    assert {item["type"] for item in current["items"]} == {"receiptUploaded", SUBMITTED}
    assert current["unreadCount"] == 2


def test_only_a_capable_device_gets_new_push_types_for_the_same_account(
    client, scene, bill, make_rent_bill, sign_in, pushes
):
    newer = sign_in(scene.owner, device_name="Updated Android")
    register(client, scene.owner_in, "old-owner", capable=False)
    register(client, newer, "new-owner", capable=True)
    propose(client, scene, bill, (500_000, 4), (500_000, 9))
    assert pushes.tokens() == ["new-owner"]
    assert pushes.to("new-owner")[0].type == SUBMITTED

    ordinary = make_rent_bill(scene.tenant.lease, period_start=day(-40))
    response_json(
        client.put(
            bill_url(ordinary, "/receipt"),
            files={"file": ("receipt.png", png(), "image/png")},
            headers=scene.tenant_in.headers,
        )
    )
    assert [notice.type for notice in pushes.to("old-owner")] == ["receiptUploaded"]


def test_old_client_can_only_mark_ordinary_events_read(
    client, scene, bill, make_rent_bill
):
    ordinary = make_rent_bill(scene.tenant.lease, period_start=day(-40))
    response_json(
        client.put(
            bill_url(ordinary, "/receipt"),
            files={"file": ("receipt.png", png(), "image/png")},
            headers=scene.tenant_in.headers,
        )
    )
    propose(client, scene, bill, (500_000, 4), (500_000, 9))
    owner = scene.owner_in.headers
    (new,) = of_type(client, scene.owner_in, SUBMITTED)
    path = f"/notifications/{new['id']}/read"

    assert_not_found(client.post(path, headers=owner))
    response = client.post("/notifications/read-all", headers=owner)
    assert response.status_code == 204, response.text
    assert inbox(client, scene.owner_in, capable=False)["unreadCount"] == 0
    assert inbox(client, scene.owner_in)["unreadCount"] == 1

    marked = response_json(client.post(path, headers={**owner, **CAPABILITY}))
    assert marked["read"] is True
    assert marked["type"] == SUBMITTED
    assert inbox(client, scene.owner_in)["unreadCount"] == 0


def test_due_and_overdue_notices_follow_approved_installment_dates_once(
    client, scene, bill, database, monkeypatch
):
    approve(client, scene, bill, (400_000, 5), (600_000, 8))
    record_cash(client, scene.owner_in, bill, 400_000, TODAY)

    set_today(monkeypatch, 2)
    run_notices(database)
    assert of_type(client, scene.tenant_in, REMINDER) == []
    assert of_type(client, scene.tenant_in, OVERDUE) == []
    assert of_type(client, scene.tenant_in, "billOverdue") == []
    assert of_type(client, scene.tenant_in, "dueDateReminder") == []

    set_today(monkeypatch, 5)
    run_notices(database)
    run_notices(database)
    (reminder,) = of_type(client, scene.tenant_in, REMINDER)
    assert reminder["rentBill"]["rentBillId"] == str(bill.id)
    assert reminder["rentBill"]["dueDate"] == day(8).isoformat()
    assert of_type(client, scene.owner_in, REMINDER) == []
    assert of_type(client, scene.manager_in, REMINDER) == []

    set_today(monkeypatch, 9)
    run_notices(database)
    run_notices(database)
    for recipient in (scene.tenant_in, scene.owner_in, scene.manager_in):
        (notice,) = of_type(client, recipient, OVERDUE)
        assert notice["rentBill"]["rentBillId"] == str(bill.id)
        assert notice["rentBill"]["dueDate"] == day(8).isoformat()
        assert notice["rentBill"]["daysOverdue"] == 1
        assert of_type(client, recipient, "billOverdue") == []


def test_overdue_notices_are_deduplicated_per_installment_and_not_paused_by_receipts(
    client, scene, bill, database, monkeypatch
):
    approve(client, scene, bill, (400_000, 5), (600_000, 8))
    upload_transfer(client, scene, bill, 600_000)
    set_today(monkeypatch, 6)
    run_notices(database)
    (first,) = of_type(client, scene.tenant_in, OVERDUE)
    assert first["rentBill"]["dueDate"] == day(5).isoformat()
    set_today(monkeypatch, 9)
    run_notices(database)
    run_notices(database)
    notifications = of_type(client, scene.tenant_in, OVERDUE)
    assert len(notifications) == 2
    assert {item["rentBill"]["dueDate"] for item in notifications} == {
        day(5).isoformat(),
        day(8).isoformat(),
    }


def test_installment_notices_use_existing_push_settings(
    client, scene, bill, database, monkeypatch, pushes
):
    approve(client, scene, bill, (500_000, 5), (500_000, 10))
    register(client, scene.tenant_in, "tenant-device", capable=True)
    register(client, scene.owner_in, "owner-device", capable=True)
    register(client, scene.manager_in, "manager-device", capable=True)
    save_settings(client, scene.tenant_in, "tenant", off=("billing",))
    save_settings(client, scene.owner_in, "owner", off=("overdueBill",))

    set_today(monkeypatch, 2)
    run_notices(database)
    assert pushes.tokens() == []
    assert len(of_type(client, scene.tenant_in, REMINDER)) == 1
    set_today(monkeypatch, 6)
    run_notices(database)
    assert pushes.tokens() == ["manager-device"]
    assert pushes.to("manager-device")[0].type == OVERDUE
    assert len(of_type(client, scene.tenant_in, OVERDUE)) == 1
    assert len(of_type(client, scene.owner_in, OVERDUE)) == 1


def test_receipts_and_payment_outcomes_send_installment_payment_notifications(
    client, scene, bill
):
    approve(client, scene, bill, (400_000, 5), (600_000, 8))
    accepted = upload_transfer(client, scene, bill, 200_000)
    refused = upload_transfer(client, scene, bill, 150_000)
    payment_action(client, scene.owner_in, bill, accepted, "verification")
    payment_action(
        client, scene.owner_in, bill, refused, "rejection", reason="Wrong account."
    )
    cash = record_cash(client, scene.manager_in, bill, 100_000, TODAY)
    payment_action(
        client, scene.manager_in, bill, cash, "void", reason="Duplicate entry."
    )

    for recipient in (scene.owner_in, scene.manager_in):
        notices = of_type(client, recipient, RECEIPT_UPLOADED)
        assert len(notices) == 2
        assert {
            (item["installmentPaymentId"], item["installmentPaymentStatus"])
            for item in notices
        } == {
            (accepted["id"], "awaitingVerification"),
            (refused["id"], "awaitingVerification"),
        }
    assert of_type(client, scene.tenant_in, RECEIPT_UPLOADED) == []
    (cash_notice,) = of_type(client, scene.owner_in, CASH_RECORDED)
    assert cash_notice["rentBill"]["rentBillId"] == str(bill.id)
    assert cash_notice["installmentPaymentId"] == cash["id"]
    assert cash_notice["installmentPaymentStatus"] == "recorded"
    assert of_type(client, scene.manager_in, CASH_RECORDED) == []
    outcomes = of_type(client, scene.tenant_in, PAYMENT_CHANGED)
    assert len(outcomes) == 4
    assert {item["rentBill"]["rentBillId"] for item in outcomes} == {str(bill.id)}
    assert {
        (item["installmentPaymentId"], item["installmentPaymentStatus"])
        for item in outcomes
    } == {
        (accepted["id"], "recorded"),
        (refused["id"], "rejected"),
        (cash["id"], "recorded"),
        (cash["id"], "voided"),
    }


def test_late_installments_count_as_one_bill_and_debt_excludes_future_or_paid_amounts(
    client, scene, bill, monkeypatch
):
    assert facts(client, scene) == (1, 0, 4, 1_000_000, False)
    approve(client, scene, bill, (400_000, 3), (300_000, 5), (300_000, 9))
    assert facts(client, scene) == (0, 0, 0, 0, False)
    record_cash(client, scene.owner_in, bill, 150_000, TODAY)
    pending = upload_transfer(client, scene, bill, 500_000)

    set_today(monkeypatch, 6)
    assert facts(client, scene) == (1, 0, 3, 550_000, False)
    payment_action(
        client, scene.owner_in, bill, pending, "rejection", reason="Wrong amount."
    )
    assert facts(client, scene) == (1, 0, 3, 550_000, False)

    set_today(monkeypatch, 10)
    assert facts(client, scene) == (1, 0, 7, 850_000, False)
    set_today(monkeypatch, 11)
    assert facts(client, scene) == (1, 0, 8, 850_000, True)


def test_a_paid_bill_remembers_its_worst_late_installment(
    client, scene, bill, make_rent_bill, monkeypatch
):
    approve(client, scene, bill, (400_000, 3), (600_000, 8))
    set_today(monkeypatch, 5)
    record_cash(client, scene.owner_in, bill, 400_000, day(5))
    set_today(monkeypatch, 8)
    payoff = record_cash(client, scene.owner_in, bill, 600_000, day(8))
    assert facts(client, scene) == (1, 0, 2, 0, False)

    make_rent_bill(
        scene.tenant.lease,
        period_start=day(-40),
        due_date=day(-40),
        status="paid",
        method="cash",
        paid_on=day(-37),
    )
    assert facts(client, scene) == (2, 0, 3, 0, True)
    set_today(monkeypatch, 9)
    payment_action(
        client, scene.owner_in, bill, payoff, "void", reason="Payment not received."
    )
    assert facts(client, scene) == (2, 0, 3, 600_000, True)


def test_a_schedule_paid_on_time_counts_once_in_the_latest_six_bills(
    client, scene, bill, make_rent_bill, monkeypatch
):
    approve(client, scene, bill, (250_000, 3), (250_000, 4), (500_000, 5))
    set_today(monkeypatch, 5)
    record_cash(client, scene.owner_in, bill, 1_000_000, day(3))
    for offset in range(-10, -16, -1):
        make_rent_bill(
            scene.tenant.lease,
            period_start=day(offset),
            due_date=day(offset),
            status="paid",
            method="cash",
            paid_on=day(offset + int(offset == -15)),
        )

    assert facts(client, scene) == (6, 6, 0, 0, False)
