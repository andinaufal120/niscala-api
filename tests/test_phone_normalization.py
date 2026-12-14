"""Accepted Indonesian phone formats share the canonical local prefix."""

import pytest

from app.errors import ApiError
from app.services.tenants import normalize_phone


@pytest.mark.parametrize(
    ("submitted", "expected"),
    [
        ("0812345678", "0812345678"),
        ("62812345678", "0812345678"),
        ("+62812345678", "0812345678"),
        ("+62812345678901", "0812345678901"),
        ("  +62 812-3456 789  ", "08123456789"),
        ("0808123456", "0808123456"),
        ("62808123456", "0808123456"),
        ("+62808123456", "0808123456"),
    ],
)
def test_valid_phone_preserves_all_subscriber_digits(submitted, expected):
    assert normalize_phone(submitted, "phone") == expected


@pytest.mark.parametrize(
    "submitted",
    [
        "+6281234567",
        "+628123456789012",
        "+638123456789",
        "+6208123456789",
        "+08123456789",
        "++628123456789",
        "62+8123456789",
        "+62812.3456.789",
    ],
)
def test_invalid_international_phone_retains_its_field_error(submitted):
    with pytest.raises(ApiError) as raised:
        normalize_phone(submitted, "emergencyContacts.1.phone")

    error = raised.value
    assert (error.status_code, error.code, error.field) == (
        422,
        "VALIDATION_FAILED",
        "emergencyContacts.1.phone",
    )
