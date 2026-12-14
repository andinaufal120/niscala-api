"""Search and verify property addresses through Geoapify."""

from collections.abc import Mapping
from typing import Protocol

import requests

from app.config import get_settings
from app.errors import ApiError
from app.schemas.properties import PropertyAddressMatch, PropertyAddressSearch

_PROVIDER_URL = "https://api.geoapify.com"
_TIMEOUT = (2.0, 3.0)
_LIMIT = 5


class AddressSearch(Protocol):
    """The provider operations needed by property search and save."""

    def search(self, query: str) -> list[Mapping[str, object]]: ...

    def lookup(self, place_id: str) -> Mapping[str, object] | None: ...


def _unavailable() -> ApiError:
    return ApiError(503, "PROPERTY_ADDRESS_SEARCH_UNAVAILABLE")


class GeoapifyAddressSearch:
    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def _get(
        self, path: str, params: dict[str, str], *, lookup: bool = False
    ) -> Mapping[str, object] | None:
        try:
            response = requests.get(
                _PROVIDER_URL + path,
                params={**params, "apiKey": self._api_key},
                timeout=_TIMEOUT,
                allow_redirects=False,
            )
            if lookup and response.status_code in (400, 404):
                return None
            if response.status_code != 200:
                raise _unavailable()
            data = response.json()
        except requests.RequestException, ValueError:
            raise _unavailable() from None
        if not isinstance(data, dict):
            raise _unavailable()
        return data

    def search(self, query: str) -> list[Mapping[str, object]]:
        data = self._get(
            "/v1/geocode/search",
            {
                "text": query,
                "lang": "id",
                "filter": "countrycode:id",
                "format": "json",
                "limit": str(_LIMIT),
            },
        )
        results = data and data.get("results")
        if not isinstance(results, list):
            raise _unavailable()
        return [
            {
                "placeId": item.get("place_id"),
                "address": item.get("formatted"),
                "resultType": item.get("result_type"),
                "countryCode": item.get("country_code"),
            }
            for item in results
            if isinstance(item, dict)
        ]

    def lookup(self, place_id: str) -> Mapping[str, object] | None:
        data = self._get(
            "/v2/place-details", {"id": place_id, "lang": "id"}, lookup=True
        )
        if data is None:
            return None
        features = data.get("features")
        if not isinstance(features, list):
            raise _unavailable()
        for feature in features:
            if not isinstance(feature, dict):
                continue
            details = feature.get("properties")
            if (
                not isinstance(details, dict)
                or details.get("feature_type") != "details"
            ):
                continue
            resolved_id = details.get("place_id")
            if not isinstance(resolved_id, str) or not resolved_id.strip():
                continue
            categories = details.get("categories")
            building = isinstance(categories, list) and any(
                isinstance(category, str)
                and (category == "building" or category.startswith("building."))
                for category in categories
            )
            postal_address = all(
                isinstance(value, str) and value.strip()
                for value in (details.get("street"), details.get("housenumber"))
            )
            if not (building or postal_address):
                return None
            # Geoapify may return a different ID for the same place record.
            return {
                "placeId": place_id,
                "address": details.get("formatted"),
                "resultType": "building" if building else "address",
                "countryCode": details.get("country_code"),
            }
        return None


def get_address_search() -> AddressSearch | None:
    key = (get_settings().geoapify_api_key or "").strip()
    return GeoapifyAddressSearch(key) if key else None


def _match(item: Mapping[str, object] | None) -> PropertyAddressMatch | None:
    if (
        item is None
        or item.get("countryCode") != "id"
        or item.get("resultType") not in ("address", "building")
    ):
        return None
    place_id = item.get("placeId")
    address = item.get("address")
    if not isinstance(place_id, str) or not place_id.strip():
        return None
    if not isinstance(address, str) or not address.strip():
        return None
    return PropertyAddressMatch(place_id=place_id, address=address.strip())


def search_property_addresses(
    provider: AddressSearch | None, query: str
) -> PropertyAddressSearch:
    if provider is None:
        raise _unavailable()
    try:
        candidates = provider.search(query)
    except RuntimeError:
        raise _unavailable() from None
    matches = []
    for candidate in candidates:
        match = _match(candidate)
        if match is not None:
            matches.append(match)
    return PropertyAddressSearch(items=matches[:_LIMIT])


def verify_property_address(
    provider: AddressSearch | None, place_id: str, address: str
) -> None:
    if provider is None:
        raise _unavailable()
    try:
        candidate = provider.lookup(place_id)
    except RuntimeError:
        raise _unavailable() from None
    match = _match(candidate)
    if match is None or match.place_id != place_id or match.address != address:
        raise ApiError(422, "PROPERTY_ADDRESS_MATCH_INVALID", field="addressPlaceId")
