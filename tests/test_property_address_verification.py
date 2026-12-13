"""Manual and provider-matched property addresses."""

import pytest

ADDRESS = "Jl. Melati 5, Bandung, Indonesia"
PLACE_ID = "geoapify-place-123"
SEARCH = "/property-addresses/search"


class FakeAddressSearch:
    def __init__(self):
        self.calls = []
        self.unavailable = False
        self.candidates = [
            {
                "placeId": PLACE_ID,
                "address": ADDRESS,
                "resultType": "building",
                "countryCode": "id",
            }
        ]

    def search(self, query):
        self.calls.append(("search", query))
        if self.unavailable:
            raise RuntimeError("provider unavailable")
        return self.candidates

    def lookup(self, place_id):
        self.calls.append(("lookup", place_id))
        if self.unavailable:
            raise RuntimeError("provider unavailable")
        return next(
            (item for item in self.candidates if item["placeId"] == place_id), None
        )


@pytest.fixture
def geocoder(app):
    from app.address_search import get_address_search

    fake = FakeAddressSearch()
    app.dependency_overrides[get_address_search] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_address_search, None)


@pytest.fixture
def owner_in(database, make_user, sign_in, subscribe_owner):
    owner = make_user(name="Owner")
    subscribe_owner(owner, "pro")
    return sign_in(owner)


def create(client, headers, **extra):
    return client.post(
        "/properties",
        headers=headers,
        json={"name": "Kos Baru", "address": ADDRESS, **extra},
    )


def test_manual_address_saves_unverified_when_provider_is_unavailable(
    client, database, owner_in, geocoder
):
    geocoder.unavailable = True
    response = create(client, owner_in.headers)
    assert response.status_code == 201, response.text
    assert response.json()["address"] == ADDRESS
    assert response.json()["addressVerified"] is False
    assert response.json()["addressPlaceId"] is None
    assert geocoder.calls == []


def test_verified_selection_is_rechecked_and_returned_in_detail_and_list(
    client, database, owner_in, geocoder
):
    response = create(client, owner_in.headers, addressPlaceId=PLACE_ID)
    assert response.status_code == 201, response.text
    body = response.json()
    assert ("lookup", PLACE_ID) in geocoder.calls
    assert body["addressVerified"] is True
    assert body["addressPlaceId"] == PLACE_ID
    detail = client.get(f"/properties/{body['id']}", headers=owner_in.headers).json()
    (summary,) = client.get("/properties", headers=owner_in.headers).json()["items"]
    for item in (detail, summary):
        assert item["address"] == ADDRESS
        assert item["addressVerified"] is True
    assert detail["addressPlaceId"] == PLACE_ID
    assert "addressPlaceId" not in summary


@pytest.mark.parametrize(
    "extra",
    [
        {"addressVerified": True},
        {"addressVerified": True, "latitude": -6.9, "longitude": 107.6},
    ],
)
def test_caller_cannot_forge_a_verified_address(
    client, database, owner_in, geocoder, extra
):
    response = create(client, owner_in.headers, **extra)
    if response.status_code == 201:
        assert response.json()["addressVerified"] is False
        assert response.json()["addressPlaceId"] is None
    else:
        assert response.status_code == 422


@pytest.mark.parametrize(
    "reason", ["unknown", "address_mismatch", "not_address", "wrong_country"]
)
def test_invalid_or_stale_selection_is_rejected_without_saving(
    client, database, owner_in, geocoder, reason
):
    extra = {"addressPlaceId": PLACE_ID}
    if reason == "unknown":
        extra["addressPlaceId"] = "unknown"
    elif reason == "address_mismatch":
        geocoder.candidates[0]["address"] = "Jl. Berbeda, Bandung, Indonesia"
    elif reason == "not_address":
        geocoder.candidates[0]["resultType"] = "city"
    else:
        geocoder.candidates[0]["countryCode"] = "sg"
    response = create(client, owner_in.headers, **extra)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "PROPERTY_ADDRESS_MATCH_INVALID"
    assert client.get("/properties", headers=owner_in.headers).json()["items"] == []


def test_unavailable_provider_rejects_selection_but_manual_retry_succeeds(
    client, database, owner_in, geocoder
):
    geocoder.unavailable = True
    response = create(client, owner_in.headers, addressPlaceId=PLACE_ID)
    assert response.status_code == 503
    assert response.json()["code"] == "PROPERTY_ADDRESS_SEARCH_UNAVAILABLE"
    assert create(client, owner_in.headers).status_code == 201


def test_old_client_update_preserves_verified_address_but_manual_change_clears_it(
    client, database, owner_in, geocoder
):
    created = create(client, owner_in.headers, addressPlaceId=PLACE_ID).json()
    url = f"/properties/{created['id']}"
    geocoder.unavailable = True
    same = client.put(
        url, headers=owner_in.headers, json={"name": "Kos Lama", "address": ADDRESS}
    )
    assert same.status_code == 200, same.text
    assert same.json()["addressVerified"] is True
    assert same.json()["addressPlaceId"] == PLACE_ID
    changed = client.put(
        url,
        headers=owner_in.headers,
        json={"name": "Kos Lama", "address": "Jl. Baru 10"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["addressVerified"] is False
    assert changed.json()["addressPlaceId"] is None


def test_search_filters_out_non_address_and_foreign_candidates(
    client, database, owner_in, geocoder
):
    geocoder.candidates.extend(
        [
            {
                "placeId": "city",
                "address": "Bandung",
                "resultType": "city",
                "countryCode": "id",
            },
            {
                "placeId": "foreign",
                "address": "Singapore",
                "resultType": "building",
                "countryCode": "sg",
            },
        ]
    )
    response = client.get(SEARCH, params={"q": "Melati"}, headers=owner_in.headers)
    assert response.status_code == 200, response.text
    assert response.json() == {"items": [{"placeId": PLACE_ID, "address": ADDRESS}]}
    assert ("search", "Melati") in geocoder.calls


def test_search_empty_and_unavailable_are_distinct(
    client, database, owner_in, geocoder
):
    geocoder.candidates = []
    response = client.get(SEARCH, params={"q": "Melati"}, headers=owner_in.headers)
    assert response.status_code == 200
    assert response.json() == {"items": []}
    geocoder.unavailable = True
    failed = client.get(SEARCH, params={"q": "Melati"}, headers=owner_in.headers)
    assert failed.status_code == 503
    assert failed.json()["code"] == "PROPERTY_ADDRESS_SEARCH_UNAVAILABLE"


def test_search_is_owner_only(client, database, make_user, sign_in, geocoder):
    from app.schemas.auth import UserRole

    assert client.get(SEARCH, params={"q": "Melati"}).status_code == 401
    for role in (UserRole.MANAGER, UserRole.TENANT, UserRole.ADMIN):
        session = sign_in(make_user(role=role))
        assert (
            client.get(
                SEARCH, params={"q": "Melati"}, headers=session.headers
            ).status_code
            == 403
        )
    assert geocoder.calls == []


def test_existing_property_starts_unverified_and_remains_usable(
    client, database, owner_in, make_property
):
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.models import UserAccount

    with Session(database, expire_on_commit=False) as db:
        owner = db.scalars(select(UserAccount).where(UserAccount.name == "Owner")).one()
    existing = make_property(owner, name="Legacy", address="Alamat lama")
    response = client.get(f"/properties/{existing.id}", headers=owner_in.headers)
    assert response.status_code == 200
    assert response.json()["address"] == "Alamat lama"
    assert response.json()["addressVerified"] is False
    assert response.json()["addressPlaceId"] is None


def test_forged_update_cannot_preserve_verification_after_manual_change(
    client, database, owner_in, geocoder
):
    created = create(client, owner_in.headers, addressPlaceId=PLACE_ID).json()
    response = client.put(
        f"/properties/{created['id']}",
        headers=owner_in.headers,
        json={
            "name": "Kos Baru",
            "address": "Alamat manual baru",
            "addressVerified": True,
            "latitude": -6.9,
            "longitude": 107.6,
        },
    )
    if response.status_code == 200:
        assert response.json()["addressVerified"] is False
        assert response.json()["addressPlaceId"] is None
    else:
        assert response.status_code == 422
        detail = client.get(
            f"/properties/{created['id']}", headers=owner_in.headers
        ).json()
        assert detail["address"] == ADDRESS


def test_search_does_not_include_unneeded_or_forged_provider_fields(
    client, database, owner_in, geocoder
):
    geocoder.candidates[0].update(
        {"latitude": -6.9, "longitude": 107.6, "providerKey": "secret"}
    )
    response = client.get(SEARCH, params={"q": "Melati"}, headers=owner_in.headers)
    assert response.status_code == 200
    assert response.json() == {"items": [{"placeId": PLACE_ID, "address": ADDRESS}]}
