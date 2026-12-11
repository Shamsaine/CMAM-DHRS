from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.patients.schemas import (
    CaregiverAdd,
    CaregiverPatch,
    CaregiverRelationshipView,
    DuplicateCheck,
    DuplicateResult,
    EndRelationship,
    LinkExisting,
    PatientCreate,
    PatientDetail,
    PatientFilters,
    PatientPatch,
    PatientSummary,
)
from cmam_dhrs.modules.patients.service import PatientService
from cmam_dhrs.shared.pagination import Page, PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

router = APIRouter(
    prefix="/patients",
    tags=["patient identity"],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)},
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return PatientService(db, settings)


Service = Annotated[PatientService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@router.get("", response_model=Page[PatientSummary])
async def listing(
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    filters: Annotated[PatientFilters, Query()],
):
    return await service.listing(actor, pagination, filters)


@router.post("/duplicate-check", response_model=DuplicateResult)
async def duplicate_check(body: DuplicateCheck, actor: CurrentUser, service: Service):
    """Read-visible candidates only; both strong and possible matches require review at creation."""
    return await service.duplicate_check(actor, body)


@router.post("", response_model=PatientDetail, status_code=201)
async def create(body: PatientCreate, actor: CurrentUser, service: Service):
    """Register shared CMAM identity; optional caregiver and audit events commit atomically."""
    return await service.create(actor, body)


@router.get("/{patient_id}", response_model=PatientDetail)
async def detail(patient_id: UUID, actor: CurrentUser, service: Service):
    return await service.detail(actor, patient_id)


@router.patch("/{patient_id}", response_model=PatientDetail)
async def update(patient_id: UUID, body: PatientPatch, actor: CurrentUser, service: Service):
    return await service.update(actor, patient_id, body)


@router.get("/{patient_id}/caregivers", response_model=Page[CaregiverRelationshipView])
async def caregivers(
    patient_id: UUID,
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    include_ended: bool = False,
):
    return await service.relationships(actor, patient_id, pagination, include_ended)


@router.post("/{patient_id}/caregivers", response_model=CaregiverRelationshipView, status_code=201)
async def add_caregiver(patient_id: UUID, body: CaregiverAdd, actor: CurrentUser, service: Service):
    """Create a caregiver explicitly; selecting primary atomically demotes the current primary."""
    return await service.add_caregiver(actor, patient_id, body)


@router.post(
    "/{patient_id}/caregivers/link", response_model=CaregiverRelationshipView, status_code=201
)
async def link_caregiver(
    patient_id: UUID, body: LinkExisting, actor: CurrentUser, service: Service
):
    """Link an existing caregiver only with legitimate patient-derived or global read visibility."""
    return await service.link_existing(actor, patient_id, body)


@router.patch("/{patient_id}/caregivers/{caregiver_id}", response_model=CaregiverRelationshipView)
async def update_caregiver(
    patient_id: UUID,
    caregiver_id: UUID,
    body: CaregiverPatch,
    actor: CurrentUser,
    service: Service,
):
    return await service.update_caregiver(actor, patient_id, caregiver_id, body)


@router.post(
    "/{patient_id}/caregivers/{caregiver_id}/end", response_model=CaregiverRelationshipView
)
async def end_caregiver(
    patient_id: UUID,
    caregiver_id: UUID,
    body: EndRelationship,
    actor: CurrentUser,
    service: Service,
):
    return await service.end_relationship(actor, patient_id, caregiver_id, body)


@router.post(
    "/{patient_id}/caregivers/{caregiver_id}/make-primary", response_model=CaregiverRelationshipView
)
async def make_primary(patient_id: UUID, caregiver_id: UUID, actor: CurrentUser, service: Service):
    return await service.make_primary(actor, patient_id, caregiver_id)
