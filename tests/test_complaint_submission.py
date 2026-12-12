"""Submitting a complaint and reading the complaint categories."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from complaint_support import submit_complaint
from sqlalchemy import select
from sqlalchemy.orm import Session

COMPLAINTS = "/complaints"
CATEGORIES_URL = "/complaint-categories"
DESCRIPTION = "The air conditioner does not cool."
COMPLAINT_FIELDS = {
    "id",
    "description",
    "status",
    "property",
    "room",
    "tenantName",
    "createdAt",
    "hasPhoto",
    "classification",
    "classificationState",
    "classificationWithheld",
    "statusChanges",
}
CATEGORY_NAMES = [
    "Listrik",
    "Air",
    "Bangunan",
    "Perabot",
    "Kebersihan",
    "Keamanan",
    "Internet",
    "AC/Pendingin",
    "Lainnya",
]


def role(name: str):
    from app.schemas.auth import UserRole

    return UserRole(name)


def assert_error(response, status: int, code: str, field: str | None = None) -> None:
    assert response.status_code == status, response.text
    body = response.json()
    assert body["code"] == code
    assert body["field"] == field
    assert body["message"]


def parse_time(text: str) -> datetime:
    value = datetime.fromisoformat(text)
    assert value.tzinfo is not None
    return value


def stored_complaints(database) -> list:
    from app.models import Complaint

    with Session(database, expire_on_commit=False) as db:
        return list(db.scalars(select(Complaint)))


def stored_changes(database) -> list:
    from app.models import ComplaintStatusChange

    with Session(database, expire_on_commit=False) as db:
        return list(db.scalars(select(ComplaintStatusChange)))


def submit(client, headers, description: str = DESCRIPTION, room_id=None):
    return submit_complaint(client, headers, description, room_id)


@pytest.fixture
def owner(make_user):
    return make_user(name="Rina Owner")


@pytest.fixture
def prop(owner, make_property):
    return make_property(owner, name="Kos Melati")


@pytest.fixture
def room(prop, make_room):
    return make_room(prop, number="A1")


@pytest.fixture
def tenant(room, make_verified_tenant):
    return make_verified_tenant(room, name="Budi Tenant")


@pytest.fixture
def tenant_in(tenant, sign_in):
    return sign_in(tenant.user)


# Authentication and roles

REQUESTS = [
    pytest.param(
        "post",
        COMPLAINTS,
        {"description": DESCRIPTION, "roomId": str(uuid4())},
        id="create",
    ),
    pytest.param("get", COMPLAINTS, None, id="list"),
    pytest.param("get", f"{COMPLAINTS}/{uuid4()}", None, id="get"),
    pytest.param("get", CATEGORIES_URL, None, id="categories"),
]


@pytest.mark.parametrize(("method", "url", "body"), REQUESTS)
def test_a_request_without_a_token_is_rejected(client, database, method, url, body):
    assert_error(client.request(method, url, json=body), 401, "ACCESS_TOKEN_INVALID")


@pytest.mark.parametrize(("method", "url", "body"), REQUESTS)
def test_a_request_with_a_garbage_token_is_rejected(
    client, database, method, url, body
):
    response = client.request(
        method, url, json=body, headers={"Authorization": "Bearer garbage"}
    )
    assert_error(response, 401, "ACCESS_TOKEN_INVALID")


@pytest.mark.parametrize("name", ["tenant", "owner", "manager"])
@pytest.mark.parametrize(("method", "url", "body"), REQUESTS)
def test_a_request_from_an_unverified_account_is_rejected(
    client, database, make_user, sign_in, name, method, url, body
):
    session = sign_in(make_user(role=role(name), email_verified=False))
    response = client.request(method, url, json=body, headers=session.headers)
    assert_error(response, 403, "EMAIL_NOT_VERIFIED")


@pytest.mark.parametrize("name", ["owner", "manager", "admin"])
def test_only_tenants_may_submit_a_complaint(
    client, database, make_user, sign_in, name
):
    session = sign_in(make_user(role=role(name)))
    response = submit(client, session.headers)
    assert_error(response, 403, "FORBIDDEN")


@pytest.mark.parametrize("name", ["owner", "manager", "admin"])
def test_a_forbidden_account_submits_nothing(
    client, database, make_user, sign_in, name
):
    session = sign_in(make_user(role=role(name)))
    submit(client, session.headers)
    assert stored_complaints(database) == []
    assert stored_changes(database) == []


def test_admins_cannot_list_complaints(client, database, make_user, sign_in):
    session = sign_in(make_user(role=role("admin")))
    assert_error(client.get(COMPLAINTS, headers=session.headers), 403, "FORBIDDEN")


def test_admins_cannot_read_a_complaint(
    client, database, make_user, sign_in, tenant, room, make_complaint
):
    complaint = make_complaint(tenant, room)
    session = sign_in(make_user(role=role("admin")))
    response = client.get(f"{COMPLAINTS}/{complaint.id}", headers=session.headers)
    assert_error(response, 403, "FORBIDDEN")


# Description validation


@pytest.mark.parametrize(
    "description",
    [
        "",
        "          ",
        "123456789",
        "   123456789   ",
        "\n\tshort\n\t",
    ],
    ids=["empty", "whitespace", "nine", "nine_trimmed", "short_padded"],
)
def test_a_too_short_description_is_rejected_on_its_field(
    client, database, tenant_in, description
):
    response = submit(client, tenant_in.headers, description)
    assert_error(response, 422, "VALIDATION_FAILED", "description")


def test_a_rejected_description_saves_nothing(client, database, tenant_in):
    submit(client, tenant_in.headers, "short")
    assert stored_complaints(database) == []
    assert stored_changes(database) == []


@pytest.mark.parametrize(
    "description",
    [
        "1234567890",
        "   1234567890   ",
        "a" * 2000,
        "Pintu kamar rusak.\nEngsel lepas.",
    ],
    ids=["exactly_ten", "ten_trimmed", "two_thousand", "multiline"],
)
def test_a_description_of_enough_characters_is_accepted(
    client, database, tenant_in, description
):
    response = submit(client, tenant_in.headers, description)
    assert response.status_code == 201, response.text


@pytest.mark.parametrize(
    "description",
    [
        "a" * 2001,
        "a" * 5000,
        "  " + "a" * 2001 + "  ",
    ],
    ids=["two_thousand_and_one", "five_thousand", "too_long_padded"],
)
def test_a_too_long_description_is_rejected_on_its_field(
    client, database, tenant_in, description
):
    response = submit(client, tenant_in.headers, description)
    assert_error(response, 422, "VALIDATION_FAILED", "description")


def test_a_rejected_long_description_saves_nothing(client, database, tenant_in):
    submit(client, tenant_in.headers, "a" * 2001)
    assert stored_complaints(database) == []
    assert stored_changes(database) == []


def test_padding_does_not_count_toward_the_maximum_length(client, database, tenant_in):
    padded = "  \n" + "a" * 2000 + "\t  "
    response = submit(client, tenant_in.headers, padded)
    assert response.status_code == 201, response.text
    assert response.json()["description"] == "a" * 2000


def test_the_description_is_stored_and_returned_trimmed(client, database, tenant_in):
    response = submit(client, tenant_in.headers, "   Lampu mati total.   \n")
    assert response.status_code == 201, response.text
    assert response.json()["description"] == "Lampu mati total."
    (row,) = stored_complaints(database)
    assert row.description == "Lampu mati total."


def test_a_missing_description_is_rejected_on_its_field(
    client, database, tenant_in, room
):
    response = client.post(
        COMPLAINTS, json={"roomId": str(room.id)}, headers=tenant_in.headers
    )
    assert_error(response, 422, "VALIDATION_FAILED", "description")


# Room validation


def test_a_missing_room_is_rejected_on_its_field(client, database, tenant_in):
    response = client.post(
        COMPLAINTS, json={"description": DESCRIPTION}, headers=tenant_in.headers
    )
    assert_error(response, 422, "VALIDATION_FAILED", "roomId")
    assert stored_complaints(database) == []


@pytest.mark.parametrize("value", ["", "not-a-uuid", None, 5, "12345678"])
def test_an_invalid_room_id_is_rejected_on_its_field(
    client, database, tenant_in, value
):
    response = client.post(
        COMPLAINTS,
        json={"description": DESCRIPTION, "roomId": value},
        headers=tenant_in.headers,
    )
    assert_error(response, 422, "VALIDATION_FAILED", "roomId")
    assert stored_complaints(database) == []


def test_an_unknown_room_is_not_found_on_its_field(client, database, tenant_in):
    response = submit(client, tenant_in.headers, room_id=str(uuid4()))
    assert_error(response, 404, "ROOM_NOT_FOUND", "roomId")
    assert stored_complaints(database) == []
    assert stored_changes(database) == []


def test_the_room_of_another_tenant_is_not_found(
    client, database, prop, make_room, make_verified_tenant, tenant_in
):
    other_room = make_room(prop, number="B1")
    make_verified_tenant(other_room)
    response = submit(client, tenant_in.headers, room_id=str(other_room.id))
    assert_error(response, 404, "ROOM_NOT_FOUND", "roomId")
    assert stored_complaints(database) == []


def test_a_vacant_room_of_the_same_property_is_not_found(
    client, database, prop, make_room, tenant_in
):
    vacant = make_room(prop, number="B1")
    response = submit(client, tenant_in.headers, room_id=str(vacant.id))
    assert_error(response, 404, "ROOM_NOT_FOUND", "roomId")


def test_a_room_of_an_ended_lease_is_not_found(
    client, database, prop, make_room, make_verified_tenant, tenant, tenant_in
):
    past_room = make_room(prop, number="B1")
    make_verified_tenant(past_room, user=tenant.user, lease_ended=True)
    response = submit(client, tenant_in.headers, room_id=str(past_room.id))
    assert_error(response, 404, "ROOM_NOT_FOUND", "roomId")
    assert stored_complaints(database) == []


def test_a_room_of_a_deleted_record_is_not_found(
    client, database, prop, make_room, make_verified_tenant, tenant, tenant_in
):
    gone_room = make_room(prop, number="B1")
    make_verified_tenant(gone_room, user=tenant.user, deleted=True)
    response = submit(client, tenant_in.headers, room_id=str(gone_room.id))
    assert_error(response, 404, "ROOM_NOT_FOUND", "roomId")


def test_no_active_lease_is_reported_before_the_room(
    client, database, make_user, sign_in
):
    session = sign_in(make_user(role=role("tenant")))
    response = submit(client, session.headers, room_id=str(uuid4()))
    assert_error(response, 403, "NO_ACTIVE_LEASE")


def test_the_role_is_checked_before_the_room(client, database, make_user, sign_in):
    session = sign_in(make_user(role=role("owner")))
    response = submit(client, session.headers, room_id=str(uuid4()))
    assert_error(response, 403, "FORBIDDEN")


def test_a_refused_room_does_not_call_the_classifier(
    client, database, tenant_in, fake_classifier, owner, subscribe_owner
):
    subscribe_owner(owner)
    submit(client, tenant_in.headers, room_id=str(uuid4()))
    assert fake_classifier.calls == []


def test_the_room_check_does_not_depend_on_the_description(
    client, database, tenant_in, room
):
    refused = submit(client, tenant_in.headers, "x" * 20, room_id=str(uuid4()))
    assert_error(refused, 404, "ROOM_NOT_FOUND", "roomId")
    accepted = submit(client, tenant_in.headers, "x" * 20, room_id=str(room.id))
    assert accepted.status_code == 201, accepted.text


# Several leases


@pytest.fixture
def second_room(prop, make_room, make_verified_tenant, tenant):
    """A second room of the same account, in another property of the same owner."""
    elsewhere = make_room(prop, number="B2")
    make_verified_tenant(elsewhere, user=tenant.user)
    return elsewhere


def test_a_tenant_may_submit_for_either_active_lease(
    client, database, tenant_in, room, second_room
):
    first = submit(client, tenant_in.headers, room_id=str(room.id))
    second = submit(client, tenant_in.headers, room_id=str(second_room.id))
    assert first.status_code == second.status_code == 201
    assert first.json()["room"]["id"] == str(room.id)
    assert second.json()["room"]["id"] == str(second_room.id)
    assert first.json()["room"]["number"] == "A1"
    assert second.json()["room"]["number"] == "B2"


def test_the_complaint_is_stored_against_the_record_of_the_room(
    client, database, tenant, tenant_in, room, second_room, make_verified_tenant
):
    from app.models import Tenant

    with Session(database) as db:
        second_record = db.scalars(
            select(Tenant).where(
                Tenant.user_id == tenant.user.id, Tenant.id != tenant.id
            )
        ).one()
    submit(client, tenant_in.headers, room_id=str(second_room.id))
    submit(client, tenant_in.headers, room_id=str(room.id))
    rows = {row.room_id: row for row in stored_complaints(database)}
    assert rows[second_room.id].tenant_id == second_record.id
    assert rows[room.id].tenant_id == tenant.id


def test_a_complaint_about_one_room_names_that_property(
    client, database, tenant_in, prop, room, second_room
):
    body = submit(client, tenant_in.headers, room_id=str(second_room.id)).json()
    assert body["property"] == {"id": str(prop.id), "name": "Kos Melati"}
    assert body["room"] == {"id": str(second_room.id), "number": "B2"}
    assert body["tenantName"] == "Budi Tenant"


def test_the_record_id_is_not_the_account_id_of_the_stored_complaint(
    client, database, room, make_verified_tenant, sign_in
):
    stored = make_verified_tenant(room, distinct_id=True)
    submit(client, sign_in(stored.user).headers, room_id=str(room.id))
    (row,) = stored_complaints(database)
    assert row.tenant_id == stored.tenant.id
    assert row.tenant_id != stored.user.id


# Lease requirement


def test_a_tenant_whose_lease_ended_cannot_submit(
    client, database, room, make_verified_tenant, sign_in
):
    stored = make_verified_tenant(room, lease_ended=True)
    response = submit(client, sign_in(stored.user).headers)
    assert_error(response, 403, "NO_ACTIVE_LEASE")


def test_a_tenant_without_any_lease_cannot_submit(client, database, make_user, sign_in):
    session = sign_in(make_user(role=role("tenant")))
    assert_error(submit(client, session.headers), 403, "NO_ACTIVE_LEASE")


def test_a_refused_submission_saves_nothing(
    client, database, room, make_verified_tenant, sign_in, subscribe_owner, owner
):
    subscribe_owner(owner)
    stored = make_verified_tenant(room, lease_ended=True)
    submit(client, sign_in(stored.user).headers)
    assert stored_complaints(database) == []
    assert stored_changes(database) == []


def test_a_refused_submission_does_not_call_the_classifier(
    client,
    database,
    room,
    make_verified_tenant,
    sign_in,
    fake_classifier,
    subscribe_owner,
    owner,
):
    subscribe_owner(owner)
    stored = make_verified_tenant(room, lease_ended=True)
    submit(client, sign_in(stored.user).headers)
    assert fake_classifier.calls == []


# Success


def test_submitting_answers_with_the_saved_complaint(
    client, database, tenant, tenant_in, prop, room
):
    before = datetime.now(UTC)
    response = submit(client, tenant_in.headers)
    assert response.status_code == 201, response.text
    body = response.json()
    assert COMPLAINT_FIELDS <= set(body)
    (row,) = stored_complaints(database)
    assert body["id"] == str(row.id)
    assert body["description"] == DESCRIPTION
    assert body["status"] == "new"
    assert body["property"] == {"id": str(prop.id), "name": "Kos Melati"}
    assert body["room"] == {"id": str(room.id), "number": "A1"}
    assert body["tenantName"] == "Budi Tenant"
    assert body["hasPhoto"] is False
    assert body["classification"] is None
    assert body["classificationWithheld"] is False
    created = parse_time(body["createdAt"])
    assert before - timedelta(minutes=1) <= created <= datetime.now(UTC)


def test_the_complaint_is_stored_for_the_tenant_and_the_room_of_the_lease(
    client, database, tenant, tenant_in, room
):
    submit(client, tenant_in.headers)
    (row,) = stored_complaints(database)
    assert row.tenant_id == tenant.id
    assert row.room_id == room.id
    assert row.status == "new"
    assert row.ai_category is None
    assert row.ai_urgency is None
    assert row.ai_suggested_action is None


def test_the_first_status_change_is_new_without_a_note(client, database, tenant_in):
    before = datetime.now(UTC)
    response = submit(client, tenant_in.headers)
    (change,) = response.json()["statusChanges"]
    assert change["status"] == "new"
    assert change["handlingNote"] is None
    changed = parse_time(change["changedAt"])
    assert before - timedelta(minutes=1) <= changed <= datetime.now(UTC)


def test_one_status_change_row_is_stored(client, database, tenant_in):
    response = submit(client, tenant_in.headers)
    (row,) = stored_changes(database)
    assert str(row.complaint_id) == response.json()["id"]
    assert row.status == "new"
    assert row.handling_note is None


def test_a_tenant_may_submit_several_complaints(client, database, tenant_in):
    first = submit(client, tenant_in.headers).json()
    second = submit(client, tenant_in.headers, "Another problem here.").json()
    assert first["id"] != second["id"]
    assert len(stored_complaints(database)) == 2
    assert len(stored_changes(database)) == 2


def test_a_submitted_complaint_can_be_read_back(client, database, tenant_in):
    created = submit(client, tenant_in.headers).json()
    response = client.get(f"{COMPLAINTS}/{created['id']}", headers=tenant_in.headers)
    assert response.status_code == 200
    assert response.json()["id"] == created["id"]
    assert response.json()["description"] == DESCRIPTION


def test_the_complaint_belongs_to_the_room_of_the_active_lease_only(
    client, database, prop, make_room, make_verified_tenant, sign_in
):
    first_room = make_room(prop, number="B1")
    old = make_verified_tenant(first_room, lease_ended=True)
    second_room = make_room(prop, number="B2")
    current = make_verified_tenant(second_room)
    submit(client, sign_in(current.user).headers)
    (row,) = stored_complaints(database)
    assert row.room_id == second_room.id
    assert row.tenant_id != old.id


# Classification state at save time


def test_an_owner_on_the_free_plan_leaves_the_complaint_not_classified(
    client, database, tenant_in, fake_classifier
):
    response = submit(client, tenant_in.headers)
    assert response.status_code == 201
    assert response.json()["classificationState"] == "notClassified"
    assert response.json()["classification"] is None
    (row,) = stored_complaints(database)
    assert row.classification_state == "notClassified"


def test_the_classifier_is_not_called_for_an_owner_on_the_free_plan(
    client, database, tenant_in, fake_classifier
):
    submit(client, tenant_in.headers)
    assert fake_classifier.calls == []


def test_an_expired_paid_period_counts_as_no_subscription(
    client,
    database,
    tenant_in,
    fake_classifier,
    owner,
    subscribe_owner,
    expire_subscription,
):
    subscribe_owner(owner, "pro")
    expire_subscription(owner)
    response = submit(client, tenant_in.headers)
    assert response.json()["classificationState"] == "notClassified"
    assert fake_classifier.calls == []
    (row,) = stored_complaints(database)
    assert row.classification_state == "notClassified"


@pytest.mark.parametrize("plan", ["basic", "pro"])
def test_the_response_of_a_subscribed_owner_shows_the_interim_state(
    client, database, tenant_in, fake_classifier, owner, subscribe_owner, plan
):
    subscribe_owner(owner, plan)
    response = submit(client, tenant_in.headers)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["classificationState"] == "classifying"
    assert body["classification"] is None
    assert body["classificationWithheld"] is False
    assert body["status"] == "new"


def test_the_subscription_of_another_owner_does_not_enable_classification(
    client, database, tenant_in, fake_classifier, make_user, subscribe_owner
):
    subscribe_owner(make_user(name="Other Owner"), "pro")
    response = submit(client, tenant_in.headers)
    assert response.json()["classificationState"] == "notClassified"
    assert fake_classifier.calls == []


def test_a_manager_without_a_plan_does_not_stop_the_owner_plan_from_applying(
    client,
    database,
    tenant_in,
    fake_classifier,
    owner,
    make_user,
    prop,
    assign_manager,
    subscribe_owner,
):
    manager = make_user(name="Mira Manager", role=role("manager"))
    assign_manager(manager, prop)
    subscribe_owner(owner, "basic")
    response = submit(client, tenant_in.headers)
    assert response.json()["classificationState"] == "classifying"


# Complaint categories


@pytest.mark.parametrize("name", ["tenant", "owner", "manager", "admin"])
def test_every_role_can_read_the_categories(client, database, make_user, sign_in, name):
    session = sign_in(make_user(role=role(name)))
    response = client.get(CATEGORIES_URL, headers=session.headers)
    assert response.status_code == 200, response.text
    assert response.json() == {"items": CATEGORY_NAMES}


def test_the_categories_come_from_the_configured_constant(
    client, database, make_user, sign_in
):
    from app.config import COMPLAINT_CATEGORIES

    session = sign_in(make_user(role=role("owner")))
    response = client.get(CATEGORIES_URL, headers=session.headers)
    assert response.json()["items"] == list(COMPLAINT_CATEGORIES)


def test_the_response_ids_are_uuids(client, database, tenant_in):
    body = submit(client, tenant_in.headers).json()
    UUID(body["id"])
    UUID(body["property"]["id"])
    UUID(body["room"]["id"])
