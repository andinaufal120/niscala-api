"""Endpoints under /complaints and /complaint-categories.

Submitting, listing, reading, classifying, changing the status of and attaching
a photo to complaints, and the category list.
"""

from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Path,
    Query,
    Response,
    UploadFile,
    status,
)

from app.access import require_roles
from app.ai.classifier import ComplaintClassifier, get_complaint_classifier
from app.config import COMPLAINT_CATEGORIES
from app.db import SessionDep
from app.schemas.auth import UserRole
from app.schemas.complaints import (
    Complaint,
    ComplaintCategoryList,
    ComplaintClassificationInput,
    ComplaintClassificationState,
    ComplaintEditInput,
    ComplaintInput,
    ComplaintList,
    ComplaintStatusChangeInput,
    ComplaintStatusFilter,
    ComplaintUrgency,
)
from app.security import CurrentUser, get_verified_user
from app.services import complaints
from app.services.rent_bills import MAX_RECEIPT_BYTES
from app.storage import FileStore, get_file_store

router = APIRouter(prefix="/complaints", tags=["complaints"])
categories_router = APIRouter(prefix="/complaint-categories", tags=["complaints"])

ComplaintId = Annotated[UUID, Path(alias="complaintId")]
Db = SessionDep
Tenant = Annotated[CurrentUser, Depends(require_roles(UserRole.TENANT))]
Reader = Annotated[
    CurrentUser,
    Depends(require_roles(UserRole.TENANT, UserRole.OWNER, UserRole.MANAGER)),
]
Management = Annotated[
    CurrentUser, Depends(require_roles(UserRole.OWNER, UserRole.MANAGER))
]
Classifier = Annotated[ComplaintClassifier, Depends(get_complaint_classifier)]
Store = Annotated[FileStore, Depends(get_file_store)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_complaint(
    body: ComplaintInput,
    caller: Tenant,
    db: Db,
    classifier: Classifier,
    background_tasks: BackgroundTasks,
) -> Complaint:
    """Submit a complaint as the calling tenant.

    The complaint is saved before it is classified in the background.
    """
    created = complaints.create_complaint(
        db, caller.user, body.description, body.room_id, body.tenant_urgency
    )
    # Commit now so the background task sees the row.
    db.commit()
    if created.classification_state == ComplaintClassificationState.CLASSIFYING:
        background_tasks.add_task(
            complaints.classify_complaint, created.id, created.description, classifier
        )
    return created


@router.get("")
def list_complaints(
    caller: Reader,
    db: Db,
    property_id: Annotated[UUID | None, Query(alias="propertyId")] = None,
    urgency: ComplaintUrgency | None = None,
    status_filter: Annotated[
        ComplaintStatusFilter | None, Query(alias="status")
    ] = None,
) -> ComplaintList:
    """List the caller's complaints, with optional property, triage and status filters."""
    return complaints.list_complaints(
        db, caller.user, property_id, urgency, status_filter
    )


@router.get("/{complaintId}")
def get_complaint(complaint_id: ComplaintId, caller: Reader, db: Db) -> Complaint:
    """Return a complaint's detail with its status history."""
    return complaints.get_complaint(db, caller.user, complaint_id)


@router.patch("/{complaintId}")
def edit_complaint(
    complaint_id: ComplaintId,
    body: ComplaintEditInput,
    caller: Tenant,
    db: Db,
    classifier: Classifier,
    background_tasks: BackgroundTasks,
) -> Complaint:
    """Correct the submitting tenant's complaint while it is new."""
    edited, revision = complaints.edit_complaint(db, caller.user, complaint_id, body)
    if revision is not None:
        db.commit()
        background_tasks.add_task(
            complaints.classify_complaint,
            edited.id,
            edited.description,
            classifier,
            revision=revision,
        )
    return edited


@router.post("/{complaintId}/withdrawals")
def withdraw_complaint(complaint_id: ComplaintId, caller: Tenant, db: Db) -> Complaint:
    """Withdraw the submitting tenant's complaint while it is new."""
    return complaints.withdraw_complaint(db, caller.user, complaint_id)


@router.post("/{complaintId}/status-changes", status_code=status.HTTP_201_CREATED)
def change_complaint_status(
    complaint_id: ComplaintId,
    body: ComplaintStatusChangeInput,
    caller: Management,
    db: Db,
) -> Complaint:
    """Advance, resolve directly or reopen a complaint."""
    return complaints.change_complaint_status(db, caller.user, complaint_id, body)


@router.put("/{complaintId}/classification")
def classify_complaint(
    complaint_id: ComplaintId,
    body: ComplaintClassificationInput,
    caller: Management,
    db: Db,
) -> Complaint:
    """Set a complaint's category and urgency manually."""
    return complaints.classify_complaint_manually(db, caller.user, complaint_id, body)


@router.put("/{complaintId}/photo")
def upload_complaint_photo(
    complaint_id: ComplaintId,
    file: Annotated[UploadFile, File(json_schema_extra={"format": "binary"})],
    caller: Tenant,
    db: Db,
    store: Store,
) -> Complaint:
    """Attach or replace the complaint photo."""
    content = file.file.read(MAX_RECEIPT_BYTES + 1)
    return complaints.upload_complaint_photo(
        db, store, caller.user, complaint_id, content
    )


@router.get(
    "/{complaintId}/photo",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}},
)
def get_complaint_photo(
    complaint_id: ComplaintId, caller: Reader, db: Db, store: Store
) -> Response:
    """Return the complaint photo."""
    content, content_type = complaints.get_complaint_photo(
        db, store, caller.user, complaint_id
    )
    return Response(content=content, media_type=content_type)


@categories_router.get("")
def list_complaint_categories(
    caller: Annotated[CurrentUser, Depends(get_verified_user)],
) -> ComplaintCategoryList:
    """Return the categories a complaint can be classified into."""
    return ComplaintCategoryList(items=list(COMPLAINT_CATEGORIES))
