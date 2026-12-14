"""Tenant correction and withdrawal, and management resolution and reopening."""

import pytest


@pytest.fixture
def complaint(scene, make_complaint):
    return make_complaint(scene.tenant, scene.room)


def url(complaint):
    return f"/complaints/{complaint.id}"


def update(client, headers, complaint, **body):
    return client.patch(url(complaint), json=body, headers=headers)


def withdraw(client, headers, complaint):
    return client.post(f"{url(complaint)}/withdrawals", headers=headers)


def change(client, headers, complaint, status, note=None):
    return client.post(
        f"{url(complaint)}/status-changes",
        json={"status": status, "handlingNote": note},
        headers=headers,
    )


def get(client, headers, complaint):
    response = client.get(url(complaint), headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_author_edit_preserves_identity_room_time_and_photo(
    client, database, scene, complaint
):
    before = get(client, scene.tenant_in.headers, complaint)
    response = update(
        client,
        scene.tenant_in.headers,
        complaint,
        description="The tap now leaks continuously.",
    )
    assert response.status_code == 200, response.text
    after = response.json()
    assert after["description"] == "The tap now leaks continuously."
    for key in ("id", "room", "property", "createdAt", "hasPhoto", "status"):
        assert after[key] == before[key]
    assert after["editedAt"] is not None
    assert (
        get(client, scene.owner_in.headers, complaint)["description"]
        == after["description"]
    )


@pytest.mark.parametrize("description", ["short", " " * 10, "x" * 2001])
def test_invalid_description_does_not_change_complaint(
    client, database, scene, complaint, description
):
    response = update(
        client, scene.tenant_in.headers, complaint, description=description
    )
    assert response.status_code == 422
    assert (
        get(client, scene.tenant_in.headers, complaint)["description"]
        == complaint.description
    )


def test_urgency_partial_update_can_be_omitted_or_cleared(
    client, database, scene, complaint
):
    headers = scene.tenant_in.headers
    set_urgency = update(client, headers, complaint, tenantUrgency="high")
    assert set_urgency.status_code == 200, set_urgency.text
    assert set_urgency.json()["tenantUrgency"] == "high"
    text = update(
        client, headers, complaint, description="The tap now leaks continuously."
    )
    assert text.status_code == 200, text.text
    assert text.json()["tenantUrgency"] == "high"
    cleared = update(client, headers, complaint, tenantUrgency=None)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["tenantUrgency"] is None


@pytest.mark.parametrize("operation", ["edit", "withdraw"])
def test_only_original_author_may_change_complaint(
    client, database, scene, complaint, make_user, sign_in, operation
):
    stranger = sign_in(make_user(role=scene.tenant.user.role))
    for headers in (stranger.headers, scene.owner_in.headers, scene.manager_in.headers):
        response = (
            update(client, headers, complaint, description="A different description.")
            if operation == "edit"
            else withdraw(client, headers, complaint)
        )
        assert response.status_code in (403, 404)
    assert get(client, scene.tenant_in.headers, complaint)["status"] == "new"


@pytest.mark.parametrize("operation", ["edit", "withdraw"])
def test_author_cannot_change_after_management_starts(
    client, database, scene, complaint, operation
):
    assert (
        change(client, scene.owner_in.headers, complaint, "inProgress").status_code
        == 201
    )
    response = (
        update(
            client,
            scene.tenant_in.headers,
            complaint,
            description="A different description.",
        )
        if operation == "edit"
        else withdraw(client, scene.tenant_in.headers, complaint)
    )
    assert response.status_code == 409
    assert get(client, scene.tenant_in.headers, complaint)["status"] == "inProgress"


def test_withdrawn_complaint_keeps_legacy_done_status_and_blocks_actions(
    client, database, scene, complaint
):
    result = withdraw(client, scene.tenant_in.headers, complaint)
    assert result.status_code == 200, result.text
    detail = result.json()
    assert detail["status"] == "done"
    assert detail["withdrawnAt"] is not None
    assert detail["statusChanges"][-1]["status"] == "done"
    assert detail["statusChanges"][-1]["event"] == "withdrawn"
    for headers in (
        scene.tenant_in.headers,
        scene.owner_in.headers,
        scene.manager_in.headers,
    ):
        assert get(client, headers, complaint)["withdrawnAt"] == detail["withdrawnAt"]
        items = client.get("/complaints", headers=headers).json()["items"]
        item = next(item for item in items if item["id"] == str(complaint.id))
        assert item["status"] == "done"
        assert item["withdrawnAt"] == detail["withdrawnAt"]
    assert withdraw(client, scene.tenant_in.headers, complaint).status_code == 409
    assert (
        update(
            client,
            scene.tenant_in.headers,
            complaint,
            description="A different description.",
        ).status_code
        == 409
    )
    assert (
        change(
            client, scene.owner_in.headers, complaint, "inProgress", "Reopen it"
        ).status_code
        == 409
    )
    assert len(get(client, scene.owner_in.headers, complaint)["statusChanges"]) == len(
        detail["statusChanges"]
    )


@pytest.mark.parametrize("actor", ["owner_in", "manager_in"])
def test_direct_resolution_and_reopening_record_reason_and_actual_path(
    client, database, scene, complaint, actor
):
    headers = getattr(scene, actor).headers
    done = change(client, headers, complaint, "done", "Repair completed")
    assert done.status_code == 201, done.text
    reopened = change(client, headers, complaint, "inProgress", "Leak returned")
    assert reopened.status_code == 201, reopened.text
    history = get(client, scene.tenant_in.headers, complaint)["statusChanges"]
    assert [(e["status"], e["handlingNote"]) for e in history] == [
        ("new", None),
        ("done", "Repair completed"),
        ("inProgress", "Leak returned"),
    ]
    assert all(entry["changedAt"] for entry in history)


@pytest.mark.parametrize("note", [None, "", "  "])
@pytest.mark.parametrize("start,target", [("new", "done"), ("done", "inProgress")])
def test_direct_resolution_and_reopen_require_a_reason(
    client, database, scene, make_complaint, start, target, note
):
    complaint = make_complaint(scene.tenant, scene.room, status=start)
    before = get(client, scene.tenant_in.headers, complaint)
    response = change(client, scene.owner_in.headers, complaint, target, note)
    assert response.status_code in (409, 422)
    after = get(client, scene.tenant_in.headers, complaint)
    assert after["status"] == start
    assert after["statusChanges"] == before["statusChanges"]


def test_management_changes_notify_once_and_keep_earlier_snapshot(
    client, database, scene, complaint
):
    from notification_support import of_type

    headers = scene.owner_in.headers
    assert (
        change(client, headers, complaint, "done", "Repair completed").status_code
        == 201
    )
    assert (
        change(client, headers, complaint, "inProgress", "Leak returned").status_code
        == 201
    )
    assert (
        change(client, headers, complaint, "inProgress", "Leak returned").status_code
        == 409
    )
    notifications = of_type(client, scene.tenant_in, "complaintStatusChanged")
    assert len(notifications) == 2
    assert notifications[0]["complaint"]["status"] == "inProgress"
    assert notifications[1]["complaint"]["status"] == "done"


def test_filters_intersect_with_property_scope_and_visible_urgency(
    client,
    database,
    scene,
    make_complaint,
    make_property,
    make_room,
    make_verified_tenant,
    subscribe_owner,
):
    subscribe_owner(scene.owner, "pro")
    high = make_complaint(
        scene.tenant, scene.room, ai=("Listrik", "high", "Check wiring")
    )
    make_complaint(scene.tenant, scene.room, ai=("Air", "low", "Check tap"))
    second = make_property(scene.owner, name="Other property")
    other_room = make_room(second)
    other_tenant = make_verified_tenant(other_room)
    make_complaint(other_tenant, other_room, ai=("Listrik", "high", "Check wiring"))
    response = client.get(
        "/complaints",
        headers=scene.manager_in.headers,
        params={
            "propertyId": str(scene.prop.id),
            "urgency": "high",
            "status": "new",
        },
    )
    assert response.status_code == 200, response.text
    assert [item["id"] for item in response.json()["items"]] == [str(high.id)]
    inaccessible = client.get(
        "/complaints",
        headers=scene.manager_in.headers,
        params={"propertyId": str(second.id)},
    )
    assert inaccessible.status_code in (200, 404)
    if inaccessible.status_code == 200:
        assert inaccessible.json()["items"] == []


def test_urgency_filter_does_not_reveal_withheld_ai_classification(
    client, database, scene, make_complaint
):
    hidden = make_complaint(
        scene.tenant, scene.room, ai=("Listrik", "high", "Check wiring")
    )
    visible = get(client, scene.owner_in.headers, hidden)
    assert visible["classificationWithheld"] is True
    response = client.get(
        "/complaints", headers=scene.owner_in.headers, params={"urgency": "high"}
    )
    assert response.status_code == 200, response.text
    assert str(hidden.id) not in {item["id"] for item in response.json()["items"]}


def test_management_history_identifies_each_actor(client, database, scene, complaint):
    assert (
        change(
            client, scene.owner_in.headers, complaint, "done", "Repaired"
        ).status_code
        == 201
    )
    assert (
        change(
            client,
            scene.manager_in.headers,
            complaint,
            "inProgress",
            "Problem returned",
        ).status_code
        == 201
    )
    history = get(client, scene.tenant_in.headers, complaint)["statusChanges"]
    assert history[-2]["actorId"] == str(scene.owner.id)
    assert history[-1]["actorId"] == str(scene.manager.id)


def test_photo_is_retained_after_text_edit_and_withdrawal(
    client, database, file_store, scene, complaint
):
    from rent_bill_support import png

    photo = png()
    photo_url = f"{url(complaint)}/photo"
    upload = client.put(
        photo_url,
        headers=scene.tenant_in.headers,
        files={"file": ("photo.png", photo, "image/png")},
    )
    assert upload.status_code == 200, upload.text
    edit = update(
        client,
        scene.tenant_in.headers,
        complaint,
        description="The tap now leaks continuously.",
    )
    assert edit.status_code == 200, edit.text
    assert edit.json()["hasPhoto"] is True
    result = withdraw(client, scene.tenant_in.headers, complaint)
    assert result.status_code == 200, result.text
    for headers in (
        scene.tenant_in.headers,
        scene.owner_in.headers,
        scene.manager_in.headers,
    ):
        response = client.get(photo_url, headers=headers)
        assert response.status_code == 200
        assert response.content == photo
    replacement = client.put(
        photo_url,
        headers=scene.tenant_in.headers,
        files={"file": ("photo.png", png(), "image/png")},
    )
    assert replacement.status_code == 409


def test_urgency_only_edit_preserves_manual_triage_and_skips_classifier(
    client, database, scene, complaint, fake_classifier
):
    classify = client.put(
        f"{url(complaint)}/classification",
        headers=scene.owner_in.headers,
        json={"category": "Air", "urgency": "medium"},
    )
    assert classify.status_code == 200, classify.text
    before = classify.json()["classification"]
    result = update(client, scene.tenant_in.headers, complaint, tenantUrgency="high")
    assert result.status_code == 200, result.text
    assert result.json()["classification"] == before
    assert fake_classifier.calls == []


def test_text_edit_preserves_manual_triage(client, database, scene, complaint):
    classify = client.put(
        f"{url(complaint)}/classification",
        headers=scene.owner_in.headers,
        json={"category": "Air", "urgency": "medium"},
    )
    assert classify.status_code == 200, classify.text
    result = update(
        client,
        scene.tenant_in.headers,
        complaint,
        description="The tap now leaks continuously.",
    )
    assert result.status_code == 200, result.text
    assert result.json()["classification"] == classify.json()["classification"]


def test_already_classified_text_is_invalidated_by_edit(
    client, database, scene, make_complaint, subscribe_owner, fake_classifier
):
    from app.schemas.complaints import AiComplaintClassification

    subscribe_owner(scene.owner, "pro")
    fake_classifier.result = AiComplaintClassification(
        category="Air", urgency="low", suggested_action="Check the tap"
    )
    complaint = make_complaint(
        scene.tenant, scene.room, ai=("Listrik", "high", "Check wiring")
    )
    description = "The tap now leaks continuously."
    result = update(client, scene.tenant_in.headers, complaint, description=description)
    assert result.status_code == 200, result.text
    after = get(client, scene.owner_in.headers, complaint)
    assert [call[0] for call in fake_classifier.calls] == [description]
    assert after["classification"]["category"] == "Air"
    assert after["classification"]["suggestedAction"] == "Check the tap"


def test_old_app_wire_status_remains_decodable_after_withdrawal(
    client, database, scene, complaint
):
    assert withdraw(client, scene.tenant_in.headers, complaint).status_code == 200
    detail = get(client, scene.tenant_in.headers, complaint)
    legacy_statuses = {"new", "inProgress", "done"}
    assert detail["status"] in legacy_statuses
    assert all(event["status"] in legacy_statuses for event in detail["statusChanges"])
    for headers in (scene.tenant_in.headers, scene.owner_in.headers):
        response = client.get("/complaints", headers=headers)
        assert response.status_code == 200
        assert all(
            item["status"] in legacy_statuses for item in response.json()["items"]
        )


@pytest.mark.parametrize("action", ["edit", "withdraw", "manual"])
def test_old_in_flight_classifier_cannot_overwrite_newer_action(
    client, database, scene, subscribe_owner, fake_classifier, monkeypatch, action
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, Lock

    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.models import Complaint
    from app.schemas.complaints import AiComplaintClassification

    subscribe_owner(scene.owner, "pro")
    started, release = Event(), Event()
    lock = Lock()
    calls = []

    def classify(description, categories):
        with lock:
            calls.append(description)
            first = len(calls) == 1
        if first:
            started.set()
            assert release.wait(8), "first classification was not released"
            return AiComplaintClassification(
                category="Listrik", urgency="high", suggested_action="Check wiring"
            )
        return AiComplaintClassification(
            category="Air", urgency="low", suggested_action="Check tap"
        )

    monkeypatch.setattr(fake_classifier, "classify", classify)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(
            client.post,
            "/complaints",
            headers=scene.tenant_in.headers,
            json={
                "description": "The original light is broken.",
                "roomId": str(scene.room.id),
            },
        )
        try:
            assert started.wait(5), "classifier did not start"
            with Session(database, expire_on_commit=False) as db:
                complaint = db.scalars(select(Complaint)).one()
            if action == "edit":
                response = update(
                    client,
                    scene.tenant_in.headers,
                    complaint,
                    description="The tap now leaks continuously.",
                )
            elif action == "withdraw":
                response = withdraw(client, scene.tenant_in.headers, complaint)
            else:
                response = client.put(
                    f"{url(complaint)}/classification",
                    headers=scene.owner_in.headers,
                    json={"category": "Bangunan", "urgency": "medium"},
                )
            assert response.status_code == 200, response.text
        finally:
            release.set()
        assert pending.result(timeout=10).status_code == 201
    result = get(client, scene.owner_in.headers, complaint)
    if action == "withdraw":
        assert result["withdrawnAt"] is not None
        assert result["classification"] is None
    elif action == "manual":
        assert result["classification"]["category"] == "Bangunan"
    else:
        assert result["description"] == "The tap now leaks continuously."
        assert (
            result["classification"] is None
            or result["classification"]["category"] == "Air"
        )


def test_withdrawal_and_photo_upload_serialize(
    client, database, file_store, scene, complaint
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from rent_bill_support import png

    gate = Barrier(2)
    photo_url = f"{url(complaint)}/photo"
    content = png()

    def upload():
        gate.wait(timeout=5)
        return client.put(
            photo_url,
            headers=scene.tenant_in.headers,
            files={"file": ("photo.png", content, "image/png")},
        )

    def cancel():
        gate.wait(timeout=5)
        return withdraw(client, scene.tenant_in.headers, complaint)

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending_upload = pool.submit(upload)
        pending_cancel = pool.submit(cancel)
        uploaded = pending_upload.result(timeout=10)
        cancelled = pending_cancel.result(timeout=10)
    assert cancelled.status_code == 200, cancelled.text
    assert uploaded.status_code in (200, 409), uploaded.text
    detail = get(client, scene.tenant_in.headers, complaint)
    assert detail["withdrawnAt"] is not None
    assert detail["hasPhoto"] is (uploaded.status_code == 200)
    if uploaded.status_code == 200:
        assert client.get(photo_url, headers=scene.tenant_in.headers).content == content


def test_tenant_edit_and_management_start_serialize(client, database, scene, complaint):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    gate = Barrier(2)

    def edit():
        gate.wait(timeout=5)
        return update(
            client,
            scene.tenant_in.headers,
            complaint,
            description="The tap now leaks continuously.",
        )

    def start():
        gate.wait(timeout=5)
        return change(client, scene.owner_in.headers, complaint, "inProgress")

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending_edit = pool.submit(edit)
        pending_start = pool.submit(start)
        edited = pending_edit.result(timeout=10)
        started = pending_start.result(timeout=10)
    assert started.status_code == 201, started.text
    assert edited.status_code in (200, 409), edited.text
    detail = get(client, scene.tenant_in.headers, complaint)
    assert detail["status"] == "inProgress"
    assert detail["description"] == (
        "The tap now leaks continuously."
        if edited.status_code == 200
        else complaint.description
    )
