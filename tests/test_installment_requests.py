"""Tenant installment proposals and management decisions on rent bills."""

from datetime import timedelta
from uuid import uuid4

import pytest
from rent_bill_support import (
    TODAY,
    assert_error,
    assert_not_found,
    assert_refused,
    bill_url,
    days_ago,
    png,
    snapshot,
)

from app.schemas.auth import UserRole

REQUESTS = "/installment-requests"


def schedule(amount, first=TODAY, second=TODAY + timedelta(days=7)):
    return [
        {"amount": amount // 2, "dueDate": first.isoformat()},
        {"amount": amount - amount // 2, "dueDate": second.isoformat()},
    ]


def request_url(bill, proposal=None, action=None):
    path = bill_url(bill, REQUESTS)
    if proposal is not None:
        path = f"{path}/{proposal['id']}"
    if action is not None:
        path = f"{path}/{action}"
    return path


def propose(client, headers, bill, installments=None):
    return client.post(
        request_url(bill),
        headers=headers,
        json={
            "installments": schedule(bill.amount)
            if installments is None
            else installments
        },
    )


def accepted(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def decide(client, headers, bill, proposal, action, *, version=None):
    return client.post(
        request_url(bill, proposal, action),
        headers=headers,
        json={"version": proposal["version"] if version is None else version},
    )


def requests(client, headers, bill):
    return accepted(client.get(request_url(bill), headers=headers))["items"]


def queue(client, headers):
    return accepted(client.get(REQUESTS, headers=headers))["items"]


@pytest.fixture
def bill(scene, make_rent_bill):
    return make_rent_bill(scene.tenant.lease, amount=1_000_001)


@pytest.fixture
def pending(client, scene, bill):
    return accepted(propose(client, scene.tenant_in.headers, bill), 201)


@pytest.mark.parametrize("status", ["unpaid", "rejected"])
def test_tenant_can_propose_installments_for_an_overdue_bill(
    client, scene, make_rent_bill, database, status
):
    overdue = make_rent_bill(scene.tenant.lease, due_date=days_ago(5), status=status)
    original = snapshot(database, overdue)
    plan = schedule(overdue.amount)
    proposal = accepted(propose(client, scene.tenant_in.headers, overdue, plan), 201)

    assert proposal["rentBillId"] == str(overdue.id)
    assert proposal["status"] == "pending"
    assert proposal["version"] == 1
    assert proposal["installments"] == plan
    assert proposal["revisions"] == [{"version": 1, "installments": plan}]
    assert proposal["canDecide"] is False
    assert requests(client, scene.tenant_in.headers, overdue) == [proposal]
    assert snapshot(database, overdue) == original
    current = accepted(client.get(bill_url(overdue), headers=scene.tenant_in.headers))
    assert current["dueDate"] == days_ago(5).isoformat()
    assert current["daysOverdue"] == 5
    assert current["canUploadReceipt"] is True


def test_only_one_proposal_is_pending_for_a_bill(client, scene, bill, pending):
    assert_refused(
        propose(client, scene.tenant_in.headers, bill),
        "INSTALLMENT_REQUEST_ALREADY_PENDING",
    )
    assert requests(client, scene.tenant_in.headers, bill) == [pending]


@pytest.mark.parametrize(
    "case", ["empty", "one", "zero", "negative", "short", "excess", "duplicate", "past"]
)
def test_invalid_installment_schedules_are_rejected(client, scene, bill, case):
    plan = schedule(bill.amount)
    match case:
        case "empty":
            plan = []
        case "one":
            plan = [{**plan[0], "amount": bill.amount}]
        case "zero" | "negative":
            amount = 0 if case == "zero" else -1
            plan[0]["amount"] = amount
            plan[1]["amount"] = bill.amount - amount
        case "short":
            plan[1]["amount"] -= 1
        case "excess":
            plan[1]["amount"] += 1
        case "duplicate":
            plan[1]["dueDate"] = plan[0]["dueDate"]
        case "past":
            plan[0]["dueDate"] = days_ago(1).isoformat()
    assert_error(
        propose(client, scene.tenant_in.headers, bill, plan),
        422,
        "INSTALLMENT_SCHEDULE_INVALID",
        "installments",
    )
    assert requests(client, scene.tenant_in.headers, bill) == []


def test_fully_paid_bill_is_ineligible_to_propose(client, scene, make_rent_bill):
    bill = make_rent_bill(
        scene.tenant.lease,
        status="paid",
        method="cash",
        paid_on=TODAY,
    )
    assert_refused(
        propose(client, scene.tenant_in.headers, bill), "INSTALLMENT_BILL_NOT_ELIGIBLE"
    )


def test_a_tenant_can_propose_and_replace_while_a_full_receipt_is_pending(
    client, scene, bill
):
    tenant = scene.tenant_in.headers
    owner = scene.owner_in.headers
    accepted(
        client.put(
            bill_url(bill, "/receipt"),
            files={"file": ("rent.png", png(), "image/png")},
            headers=tenant,
        )
    )
    pending = accepted(propose(client, tenant, bill), 201)
    tomorrow = TODAY + timedelta(days=1)
    replaced = accepted(
        client.put(
            request_url(bill, pending),
            headers=tenant,
            json={"version": 1, "installments": schedule(bill.amount, first=tomorrow)},
        )
    )
    assert replaced["version"] == 2
    assert_refused(
        decide(client, owner, bill, replaced, "approval"),
        "INSTALLMENT_BILL_NOT_ELIGIBLE",
    )


def test_replacement_keeps_history_and_stale_versions_cannot_be_approved(
    client, scene, bill, pending
):
    tenant = scene.tenant_in.headers
    owner = scene.owner_in.headers
    url = request_url(bill, pending)
    updated = schedule(
        bill.amount, TODAY + timedelta(days=2), TODAY + timedelta(days=9)
    )
    body = {"version": 1, "installments": updated}
    replaced = accepted(client.put(url, headers=tenant, json=body))

    assert replaced["id"] == pending["id"]
    assert replaced["status"] == "pending"
    assert replaced["version"] == 2
    assert replaced["installments"] == updated
    assert replaced["revisions"] == [
        {"version": 1, "installments": pending["installments"]},
        {"version": 2, "installments": updated},
    ]
    assert_refused(
        client.put(url, headers=tenant, json=body), "INSTALLMENT_REQUEST_STALE"
    )
    for headers, action in [
        (owner, "approval"),
        (owner, "decline"),
        (tenant, "withdrawal"),
    ]:
        assert_refused(
            decide(client, headers, bill, pending, action), "INSTALLMENT_REQUEST_STALE"
        )
    assert requests(client, tenant, bill) == [replaced]

    approved = accepted(decide(client, owner, bill, replaced, "approval"))
    assert approved["status"] == "approved"
    assert approved["version"] == 2
    assert approved["installments"] == updated
    assert approved["revisions"] == replaced["revisions"]
    assert approved["canDecide"] is False
    assert queue(client, owner) == []
    assert_refused(
        client.put(url, headers=tenant, json={**body, "version": 2}),
        "INSTALLMENT_REQUEST_NOT_PENDING",
    )
    assert_refused(propose(client, tenant, bill), "INSTALLMENT_BILL_NOT_ELIGIBLE")


def test_a_past_installment_date_blocks_approval_until_replaced(
    client, scene, bill, pending, monkeypatch
):
    tomorrow = TODAY + timedelta(days=1)
    monkeypatch.setattr("app.services.rent_bills.today_jakarta", lambda: tomorrow)
    owner = scene.owner_in.headers
    tenant = scene.tenant_in.headers
    assert_refused(
        decide(client, owner, bill, pending, "approval"), "INSTALLMENT_DUE_DATE_PASSED"
    )
    assert requests(client, tenant, bill) == [pending]
    current = accepted(
        client.put(
            request_url(bill, pending),
            headers=tenant,
            json={"version": 1, "installments": schedule(bill.amount, first=tomorrow)},
        )
    )
    assert (
        accepted(decide(client, owner, bill, current, "approval"))["status"]
        == "approved"
    )


@pytest.mark.parametrize(
    ("action", "new_status", "actor"),
    [
        ("withdrawal", "withdrawn", "tenant_in"),
        ("decline", "declined", "owner_in"),
    ],
)
def test_closed_proposal_remains_in_history_and_tenant_can_propose_again(
    client, scene, bill, pending, action, new_status, actor
):
    tenant = scene.tenant_in.headers
    actor_headers = getattr(scene, actor).headers
    expired = accepted(decide(client, actor_headers, bill, pending, action))
    assert expired["status"] == new_status
    assert expired["version"] == 1
    assert expired["revisions"] == pending["revisions"]
    assert requests(client, tenant, bill) == [expired]
    assert queue(client, scene.owner_in.headers) == []
    assert_refused(
        decide(client, actor_headers, bill, pending, action),
        "INSTALLMENT_REQUEST_NOT_PENDING",
    )
    new = accepted(propose(client, tenant, bill), 201)
    assert new["id"] != pending["id"]
    assert {item["id"] for item in requests(client, tenant, bill)} == {
        expired["id"],
        new["id"],
    }


@pytest.mark.parametrize("action", ["verification", "rejection"])
def test_pending_full_receipt_blocks_approval_until_management_resolves_it(
    client, scene, bill, pending, action
):
    tenant = scene.tenant_in.headers
    owner = scene.owner_in.headers
    accepted(
        client.put(
            bill_url(bill, "/receipt"),
            files={"file": ("rent.png", png(), "image/png")},
            headers=tenant,
        )
    )
    assert_refused(
        decide(client, owner, bill, pending, "approval"),
        "INSTALLMENT_BILL_NOT_ELIGIBLE",
    )
    assert requests(client, tenant, bill) == [pending]
    accepted(
        client.post(
            bill_url(bill, f"/{action}"),
            headers=owner,
            json={"reason": "Wrong receipt."} if action == "rejection" else None,
        )
    )
    if action == "verification":
        assert requests(client, tenant, bill)[0]["status"] == "closed"
        assert queue(client, owner) == []
    else:
        assert (
            accepted(decide(client, owner, bill, pending, "approval"))["status"]
            == "approved"
        )


@pytest.mark.parametrize("manual", [False, True])
def test_recording_full_payment_closes_pending_request(
    client, scene, bill, pending, manual
):
    owner = scene.owner_in.headers
    tenant = scene.tenant_in.headers
    if manual:
        response = client.post(
            bill_url(bill, "/status-changes"),
            headers=owner,
            json={
                "status": "paid",
                "method": "cash",
                "receivedOn": TODAY.isoformat(),
                "reason": "Corrected payment record.",
            },
        )
        accepted(response, 201)
    else:
        accepted(
            client.post(
                bill_url(bill, "/cash-payment"),
                headers=owner,
                json={"receivedOn": TODAY.isoformat()},
            )
        )
    (closed,) = requests(client, tenant, bill)
    assert closed["id"] == pending["id"]
    assert closed["status"] == "closed"
    assert not queue(client, owner)


def test_only_tenant_can_submit_and_only_management_can_decide(
    client, scene, bill, pending, admin_in, make_user, sign_in
):
    assert_error(propose(client, {}, bill), 401, "ACCESS_TOKEN_INVALID")
    for headers in (scene.owner_in.headers, scene.manager_in.headers, admin_in.headers):
        assert_error(propose(client, headers, bill), 403, "FORBIDDEN")
    for headers in (scene.tenant_in.headers, admin_in.headers):
        assert_error(
            decide(client, headers, bill, pending, "approval"), 403, "FORBIDDEN"
        )
        assert_error(client.get(REQUESTS, headers=headers), 403, "FORBIDDEN")
    unverified = sign_in(make_user(role=UserRole.MANAGER, email_verified=False))
    assert_error(
        decide(client, unverified.headers, bill, pending, "approval"),
        403,
        "EMAIL_NOT_VERIFIED",
    )


def test_bill_and_request_ids_cannot_be_used_outside_their_scope(
    client, scene, bill, pending, make_user, sign_in, make_rent_bill
):
    for role in (UserRole.OWNER, UserRole.MANAGER, UserRole.TENANT):
        stranger = sign_in(make_user(role=role))
        assert_not_found(client.get(request_url(bill), headers=stranger.headers))
        if role == UserRole.TENANT:
            assert_not_found(propose(client, stranger.headers, bill))
        else:
            assert_not_found(
                decide(client, stranger.headers, bill, pending, "approval")
            )
            assert queue(client, stranger.headers) == []
    another = make_rent_bill(scene.tenant.lease, period_start=days_ago(40))
    owner = scene.owner_in.headers
    for target_bill, target_request in [
        (another, pending),
        (bill, {**pending, "id": str(uuid4())}),
    ]:
        assert_error(
            decide(client, owner, target_bill, target_request, "approval"),
            404,
            "INSTALLMENT_REQUEST_NOT_FOUND",
        )


def test_pending_queue_context_is_limited_to_authorized_properties(
    client,
    scene,
    bill,
    pending,
    make_user,
    make_property,
    make_room,
    make_verified_tenant,
    make_rent_bill,
    sign_in,
):
    owner_only_property = make_property(scene.owner, name="Kos Kenanga")
    owner_only_tenant = make_verified_tenant(
        make_room(owner_only_property, number="B4"), name="Dewi"
    )
    owner_only_bill = make_rent_bill(owner_only_tenant.lease)
    owner_only = accepted(
        propose(client, sign_in(owner_only_tenant.user).headers, owner_only_bill),
        201,
    )

    foreign_property = make_property(make_user(), name="Kos Anggrek")
    foreign_tenant = make_verified_tenant(
        make_room(foreign_property, number="C8"), name="Lina"
    )
    foreign_bill = make_rent_bill(foreign_tenant.lease)
    accepted(propose(client, sign_in(foreign_tenant.user).headers, foreign_bill), 201)

    assigned_context = {
        "tenantName": "Budi Tenant",
        "roomNumber": "A1",
        "propertyName": "Kos Melati",
    }
    manager_queue = queue(client, scene.manager_in.headers)
    assert {item["id"]: item["context"] for item in manager_queue} == {
        pending["id"]: assigned_context,
    }
    owner_queue = queue(client, scene.owner_in.headers)
    assert {item["id"]: item["context"] for item in owner_queue} == {
        pending["id"]: assigned_context,
        owner_only["id"]: {
            "tenantName": "Dewi",
            "roomNumber": "B4",
            "propertyName": "Kos Kenanga",
        },
    }

    for caller in (scene.owner_in, scene.manager_in, scene.tenant_in):
        (item,) = requests(client, caller.headers, bill)
        assert item["id"] == pending["id"]
        assert item.get("context") is None


def test_owner_restricts_a_manager_on_one_property_and_can_restore_permission(
    client,
    scene,
    bill,
    pending,
    make_manager,
    make_property,
    make_room,
    make_verified_tenant,
    make_rent_bill,
    sign_in,
):
    other = make_property(scene.owner, name="Kos Kenanga")
    manager = make_manager(scene.owner, [scene.prop, other], user=scene.manager)
    other_tenant = make_verified_tenant(make_room(other))
    other_bill = make_rent_bill(other_tenant.lease)
    other_proposal = accepted(
        propose(client, sign_in(other_tenant.user).headers, other_bill), 201
    )
    owner = scene.owner_in.headers
    manager_headers = scene.manager_in.headers
    permission_url = f"/managers/{manager.id}/properties/{scene.prop.id}/installment-review-permission"
    assert accepted(client.get(permission_url, headers=owner)) == {"canDecide": True}
    assert_error(client.get(permission_url, headers=manager_headers), 403, "FORBIDDEN")
    assert {
        item["id"]: item["canDecide"] for item in queue(client, manager_headers)
    } == {
        pending["id"]: True,
        other_proposal["id"]: True,
    }
    assert_error(
        client.put(permission_url, json={"canDecide": False}, headers=manager_headers),
        403,
        "FORBIDDEN",
    )
    assert accepted(
        client.put(permission_url, json={"canDecide": False}, headers=owner)
    ) == {"canDecide": False}
    assert accepted(client.get(permission_url, headers=owner)) == {"canDecide": False}

    assert {
        item["id"]: item["canDecide"] for item in queue(client, manager_headers)
    } == {
        pending["id"]: False,
        other_proposal["id"]: True,
    }
    assert requests(client, manager_headers, bill)[0]["canDecide"] is False
    for action in ("approval", "decline"):
        assert_error(
            decide(client, manager_headers, bill, pending, action),
            403,
            "INSTALLMENT_REVIEW_FORBIDDEN",
        )
    assert requests(client, owner, bill)[0]["canDecide"] is True
    assert (
        accepted(
            decide(client, manager_headers, other_bill, other_proposal, "approval")
        )["status"]
        == "approved"
    )

    assert accepted(
        client.put(permission_url, json={"canDecide": True}, headers=owner)
    ) == {"canDecide": True}
    assert (
        accepted(decide(client, manager_headers, bill, pending, "decline"))["status"]
        == "declined"
    )
