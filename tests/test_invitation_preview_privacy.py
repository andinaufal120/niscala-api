"""Invalid invitation previews return errors without invitation details."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from manager_invitation_support import edit_invitation

PUBLIC = "/invitations/previews"
SIGNED_IN = "/invitations/acceptance-previews"


def assert_minimal_error(response, status, code):
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"code", "field", "message"}
    assert body["code"] == code
    assert body["field"] is None
    assert body["message"]


@pytest.mark.parametrize("role", ["tenant", "manager"])
@pytest.mark.parametrize(
    "state,code",
    [
        ("expired", "INVITATION_EXPIRED"),
        ("used", "INVITATION_USED"),
        ("replaced", "INVITATION_USED"),
        ("used_and_expired", "INVITATION_USED"),
    ],
)
def test_invalid_preview_never_discloses_details(
    client, database, scene, make_tenant, make_manager, make_room, role, state, code
):
    if role == "tenant":
        invitation = make_tenant(
            make_room(scene.prop, number="Z9"), name="Private Tenant"
        )
    else:
        invitation = make_manager(scene.owner, [scene.prop], name="Private Manager")
    now = datetime.now(UTC)
    columns = {}
    if state in ("expired", "used_and_expired"):
        columns["expires_at"] = now - timedelta(days=1)
    if state in ("used", "used_and_expired"):
        columns["used_at"] = now
    if state == "replaced":
        columns["invalidated_at"] = now
    edit_invitation(database, invitation.token, **columns)

    for path, headers in ((PUBLIC, {}), (SIGNED_IN, scene.tenant_in.headers)):
        response = client.post(path, json={"token": invitation.token}, headers=headers)
        assert_minimal_error(response, 409, code)
        assert "Private" not in response.text
        assert scene.prop.name not in response.text
        assert scene.room.number not in response.text


@pytest.mark.parametrize("role", ["tenant", "manager"])
@pytest.mark.parametrize("signed_in", [False, True], ids=["public", "acceptance"])
def test_a_link_that_expires_during_preview_never_discloses_details(
    client,
    database,
    scene,
    make_tenant,
    make_manager,
    make_room,
    monkeypatch,
    role,
    signed_in,
):
    from app.services import activation

    if role == "tenant":
        invitation = make_tenant(
            make_room(scene.prop, number="Z9"), name="Private Tenant"
        )
        link_class = activation._TenantLink
    else:
        invitation = make_manager(scene.owner, [scene.prop], name="Private Manager")
        link_class = activation._ManagerLink

    expires_at = datetime.now(UTC) + timedelta(minutes=1)
    edit_invitation(database, invitation.token, expires_at=expires_at)
    now = expires_at - timedelta(microseconds=1)

    class PreviewClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz is not None else now.replace(tzinfo=None)

    original_preview = link_class.preview

    def preview_at_expiration(link, db):
        nonlocal now
        now = expires_at
        return original_preview(link, db)

    monkeypatch.setattr(activation, "datetime", PreviewClock)
    monkeypatch.setattr(link_class, "preview", preview_at_expiration)
    response = client.post(
        SIGNED_IN if signed_in else PUBLIC,
        json={"token": invitation.token},
        headers=scene.tenant_in.headers if signed_in else {},
    )

    assert_minimal_error(response, 409, "INVITATION_EXPIRED")


@pytest.mark.parametrize("signed_in", [False, True])
def test_unknown_invitation_stays_not_found(client, database, scene, signed_in):
    response = client.post(
        SIGNED_IN if signed_in else PUBLIC,
        json={"token": str(uuid4())},
        headers=scene.tenant_in.headers if signed_in else {},
    )
    assert_minimal_error(response, 404, "INVITATION_NOT_FOUND")


def test_valid_preview_and_role_blocker_remain_available(
    client, database, scene, make_manager
):
    invitation = make_manager(scene.owner, [scene.prop], name="Mira Manager")
    public = client.post(PUBLIC, json={"token": invitation.token})
    assert public.status_code == 200, public.text
    assert public.json()["status"] == "valid"
    signed_in = client.post(
        SIGNED_IN, json={"token": invitation.token}, headers=scene.tenant_in.headers
    )
    assert signed_in.status_code == 200, signed_in.text
    assert signed_in.json()["invitation"] == public.json()
    assert signed_in.json()["blocker"] == "roleMismatch"


def test_openapi_declares_conflicts_for_both_preview_operations(openapi):
    for path in (PUBLIC, SIGNED_IN):
        responses = openapi.operation("post", path)["responses"]
        assert "409" in responses
