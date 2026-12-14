"""Schemas for complaints, their classification and status history."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import ConfigDict, Field, StringConstraints, field_validator

from app.schemas.base import ApiModel
from app.schemas.tenants import RoomRef


class ComplaintStatus(StrEnum):
    """Where a complaint is in its handling."""

    NEW = "new"
    IN_PROGRESS = "inProgress"
    DONE = "done"


class ComplaintStatusFilter(StrEnum):
    """A complaint status to match, including terminal withdrawals."""

    NEW = "new"
    IN_PROGRESS = "inProgress"
    DONE = "done"
    WITHDRAWN = "withdrawn"


class ComplaintUrgency(StrEnum):
    """How urgent a complaint is."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ComplaintClassificationState(StrEnum):
    """Why a complaint has no classification."""

    CLASSIFYING = "classifying"
    AWAITING_CLASSIFICATION = "awaitingClassification"
    NOT_CLASSIFIED = "notClassified"


ComplaintDescription = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2000)
]


class ComplaintInput(ApiModel):
    """Fields set when submitting a complaint."""

    description: ComplaintDescription = Field(
        description="10 to 2000 characters, counted after trimming."
    )
    room_id: UUID = Field(description="The room of one of the Tenant's active leases.")
    tenant_urgency: ComplaintUrgency | None = None


class ComplaintEditInput(ApiModel):
    """Fields the submitting tenant may change while the complaint is new."""

    model_config = ConfigDict(extra="forbid")

    description: ComplaintDescription | None = None
    tenant_urgency: ComplaintUrgency | None = None

    @field_validator("description")
    @classmethod
    def description_cannot_be_cleared(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("Omit the description to keep it unchanged")
        return value


class ComplaintClassificationInput(ApiModel):
    """A manual classification of a complaint."""

    category: str = Field(
        min_length=1,
        description="One of the categories from /complaint-categories.",
    )
    urgency: ComplaintUrgency


class AiComplaintClassification(ApiModel):
    """A classification produced by the AI."""

    category: str
    urgency: ComplaintUrgency
    suggested_action: str


class ComplaintClassification(ApiModel):
    """The category and urgency of a complaint."""

    category: str
    urgency: ComplaintUrgency
    suggested_action: str | None = Field(
        description="Null for a manual classification."
    )
    classified_by_name: str | None = Field(description="Null for an AI classification.")
    original_ai_classification: AiComplaintClassification | None = Field(
        description="Null when there was none or it is withheld."
    )


class ComplaintStatusChangeInput(ApiModel):
    """An ordinary status change, direct resolution or reopening."""

    status: ComplaintStatus = Field(description="Must be a valid transition.")
    handling_note: str | None = Field(
        default=None, description="Required for direct resolution and reopening."
    )


class ComplaintHistoryEvent(StrEnum):
    """An outcome recorded in addition to the compatible wire status."""

    WITHDRAWN = "withdrawn"


class ComplaintStatusChange(ApiModel):
    """A recorded move of a complaint to a status."""

    status: ComplaintStatus
    handling_note: str | None
    changed_at: datetime
    actor_id: UUID | None
    event: ComplaintHistoryEvent | None


class PropertyRef(ApiModel):
    """The property a complaint is about."""

    id: UUID
    name: str


class ComplaintSummary(ApiModel):
    """A complaint as shown in the complaint list."""

    id: UUID
    description: str
    status: ComplaintStatus
    property: PropertyRef
    room: RoomRef
    tenant_name: str
    created_at: datetime
    edited_at: datetime | None
    withdrawn_at: datetime | None
    tenant_urgency: ComplaintUrgency | None
    has_photo: bool
    classification: ComplaintClassification | None
    classification_state: ComplaintClassificationState | None = Field(
        description="Null when the complaint is classified or its AI result is withheld."
    )
    classification_withheld: bool = Field(
        description="True when an AI result exists but is withheld."
    )


class Complaint(ComplaintSummary):
    """A complaint with its status history."""

    status_changes: list[ComplaintStatusChange]


class ComplaintList(ApiModel):
    """Complaints visible to the caller."""

    items: list[ComplaintSummary]


class ComplaintCategoryList(ApiModel):
    """Categories a complaint can be classified into."""

    items: list[str]
