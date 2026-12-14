"""Schemas for properties and their bank accounts."""

from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints

from app.schemas.base import VERSION_DESCRIPTION, ApiModel

TrimmedText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class BankAccount(ApiModel):
    """Bank account that receives rent transfers for a property."""

    bank_name: str = Field(min_length=1)
    account_number: str = Field(min_length=1)
    account_holder_name: str = Field(min_length=1)


class PropertyInput(ApiModel):
    """Fields an Owner sets when adding or editing a property."""

    name: TrimmedText = Field(description="Must be unique within the Owner's account.")
    address: TrimmedText
    address_place_id: TrimmedText | None = Field(
        default=None,
        max_length=512,
        description="The place ID selected from property address search.",
    )
    bank_account: BankAccount | None = Field(
        default=None,
        description="Optional; when given, all of its fields are required.",
    )


class ManagerRef(ApiModel):
    """A Manager assigned to a property."""

    id: UUID
    name: str


class Property(ApiModel):
    """A property with its room counts and assigned managers."""

    id: UUID
    version: int = Field(description=VERSION_DESCRIPTION)
    name: str
    address: str
    address_verified: bool
    address_place_id: str | None
    bank_account: BankAccount | None
    room_count: int
    occupied_room_count: int
    vacant_room_count: int
    managers: list[ManagerRef]
    editable: bool = Field(description="False while the property is view-only.")


class PropertySummary(ApiModel):
    """A property as shown in the property list."""

    id: UUID
    version: int = Field(description=VERSION_DESCRIPTION)
    name: str
    address: str
    address_verified: bool
    room_count: int
    occupied_room_count: int
    managers: list[ManagerRef]
    editable: bool = Field(description="False while the property is view-only.")


class PropertyAddressMatch(ApiModel):
    """An address candidate the Owner can choose."""

    place_id: str
    address: str


class PropertyAddressSearch(ApiModel):
    """Address-level search matches in Indonesia."""

    items: list[PropertyAddressMatch]


class PropertyList(ApiModel):
    """Properties the caller may access."""

    items: list[PropertySummary]
