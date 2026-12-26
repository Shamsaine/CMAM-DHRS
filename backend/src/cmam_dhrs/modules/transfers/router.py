from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.transfers.schemas import (
    ArrivalRecord,
    CancellationRecord,
    DeathInTransitRecord,
    InboundOtpAdmissionCreate,
    NotArrivedRecord,
    OtpTransferCreate,
    ReturnToOtpCreate,
    TransferCorrection,
    TransferFilters,
    TransferPage,
    TransferReceived,
    TransferRefusalCreate,
    TransferSlip,
)
from cmam_dhrs.modules.transfers.service import TransferService
from cmam_dhrs.shared.pagination import PaginationParams
from cmam_dhrs.shared.responses import ErrorResponse

ERRORS = {code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409)}
router = APIRouter(
    prefix="/transfers", tags=["Transfers (OTP and stabilisation care)"], responses=ERRORS
)
otp_router = APIRouter(
    prefix="/otp/admissions", tags=["Transfers (OTP and stabilisation care)"], responses=ERRORS
)


def get_service(db: DatabaseSession, settings: SettingsDependency):
    return TransferService(db, settings)


Service = Annotated[TransferService, Depends(get_service)]
Pagination = Annotated[PaginationParams, Depends()]


@otp_router.post("/{admission_id}/transfers", response_model=TransferSlip, status_code=201)
async def record_transfer(
    admission_id: UUID, body: OtpTransferCreate, actor: CurrentUser, service: Service
):
    """Record that staff sent the child to the SC or to another OTP. Ends the OTP enrollment on
    the transfer date and keeps the CMAM Episode open; creates no exit (Table 7.2)."""
    return await service.record_from_otp(actor, admission_id, body)


@otp_router.post("/{admission_id}/transfer-refusals", response_model=TransferSlip, status_code=201)
async def record_refusal(
    admission_id: UUID, body: TransferRefusalCreate, actor: CurrentUser, service: Service
):
    """Record REFUSAL-OF-TRANSFER with the referral date; the child continues in OTP."""
    return await service.record_from_otp(actor, admission_id, body, refusal=True)


@router.post("/{transfer_id}/return-to-otp", response_model=TransferSlip, status_code=201)
async def record_return(
    transfer_id: UUID, body: ReturnToOtpCreate, actor: CurrentUser, service: Service
):
    """Record the transfer from the SC back to OTP under the arrived OTP -> SC transfer."""
    return await service.record_return_to_otp(actor, transfer_id, body)


@router.get("", response_model=TransferPage)
async def listing(
    actor: CurrentUser,
    service: Service,
    pagination: Pagination,
    filters: Annotated[TransferFilters, Query()],
):
    """Transfers sent from, or addressed to, the caller's sites (recognition fields only)."""
    return await service.list(actor, pagination, filters)


@router.get("/{transfer_id}", response_model=TransferSlip)
async def detail(transfer_id: UUID, actor: CurrentUser, service: Service):
    """The transfer slip. A cross-site opening is audited."""
    return await service.detail(actor, transfer_id)


@router.patch("/{transfer_id}", response_model=TransferSlip)
async def correct(
    transfer_id: UUID, body: TransferCorrection, actor: CurrentUser, service: Service
):
    """Correct a transfer with expected_updated_at; linked dates move with it. No delete."""
    return await service.correct(actor, transfer_id, body)


@router.post("/{transfer_id}/otp-admission", response_model=TransferReceived, status_code=201)
async def receive_by_admission(
    transfer_id: UUID, body: InboundOtpAdmissionCreate, actor: CurrentUser, service: Service
):
    """Receive the child at the destination OTP in the same Episode, as an old case."""
    return await service.receive_by_admission(actor, transfer_id, body)


@router.post("/{transfer_id}/arrival", response_model=TransferSlip)
async def record_arrival(
    transfer_id: UUID, body: ArrivalRecord, actor: CurrentUser, service: Service
):
    """Confirm arrival at the SC or at a facility not in the system; no enrollment is created."""
    return await service.record_arrival(actor, transfer_id, body)


@router.post("/{transfer_id}/not-arrived", response_model=TransferSlip)
async def record_not_arrived(
    transfer_id: UUID, body: NotArrivedRecord, actor: CurrentUser, service: Service
):
    """Record a missing patient, as staff decided. Not final; nothing else changes."""
    return await service.record_not_arrived(actor, transfer_id, body)


@router.post("/{transfer_id}/death-in-transit", response_model=TransferSlip)
async def record_death_in_transit(
    transfer_id: UUID, body: DeathInTransitRecord, actor: CurrentUser, service: Service
):
    """Record a death before arrival. From OTP this records the OTP exit "died"."""
    return await service.record_death_in_transit(actor, transfer_id, body)


@router.post("/{transfer_id}/cancel", response_model=TransferSlip)
async def cancel(transfer_id: UUID, body: CancellationRecord, actor: CurrentUser, service: Service):
    """Cancel an unresolved transfer; from OTP the same enrollment is restored."""
    return await service.cancel(actor, transfer_id, body)
