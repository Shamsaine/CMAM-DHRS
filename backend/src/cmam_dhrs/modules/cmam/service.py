from hashlib import blake2b
from uuid import UUID

from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.cmam.exceptions import cmam_error
from cmam_dhrs.modules.cmam.models import (
    UNRESOLVED_TRANSFER_STATUSES,
    CmamEpisode,
    ComponentEnrollment,
    ComponentTransfer,
    ProgrammeComponent,
)
from cmam_dhrs.modules.cmam.schemas import (
    ComponentView,
    EnrollmentPage,
    EnrollmentSummary,
    EpisodeDetail,
    EpisodePage,
    EpisodeSummary,
    LocationView,
)
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.patients.access import visible_patient_predicate
from cmam_dhrs.modules.patients.models import Patient
from cmam_dhrs.shared.datetime import utc_now
from cmam_dhrs.shared.pagination import PaginationParams

CLOSE_PERMISSION = "cmam.episodes.close"


class CmamService:
    """Programme lifecycle writer. Mutations join the caller's transaction and never commit."""

    def __init__(self, db):
        self.db = db
        self.audit = AuditService(db)

    def _require_transaction(self):
        if not self.db.in_transaction():
            raise RuntimeError("CMAM lifecycle writes require a caller-owned transaction.")

    async def components(self):
        async with self.db.begin():
            rows = await self.db.scalars(
                select(ProgrammeComponent)
                .where(ProgrammeComponent.is_active.is_(True))
                .order_by(ProgrammeComponent.code)
            )
            return [ComponentView.model_validate(row) for row in rows]

    async def _active_location(self, location_id):
        location = await self.db.scalar(
            select(Location).where(Location.id == location_id).with_for_update(read=True)
        )
        if location is None:
            raise cmam_error("CMAM_LOCATION_NOT_FOUND", "Service location not found.", 404)
        if not location.is_active:
            raise cmam_error(
                "CMAM_LOCATION_INACTIVE", "New CMAM activity requires an active location."
            )
        return location

    async def get_open_episode(self, patient_id: UUID):
        return await self.db.scalar(
            select(CmamEpisode).where(
                CmamEpisode.patient_id == patient_id, CmamEpisode.closed_on.is_(None)
            )
        )

    async def _lock_patient(self, patient_id):
        patient = await self.db.scalar(
            select(Patient).where(Patient.id == patient_id).with_for_update()
        )
        if patient is None:
            raise cmam_error("CMAM_PATIENT_NOT_FOUND", "Patient not found.", 404)
        return patient

    async def _open_episode(self, patient_id, opened_on, opened_location_id, actor_user_id):
        if opened_on > utc_now().date():
            raise cmam_error(
                "CMAM_EPISODE_DATE_INVALID", "Episode opening date cannot be in the future.", 400
            )
        location = await self._active_location(opened_location_id)
        existing = await self.get_open_episode(patient_id)
        if existing is not None:
            raise cmam_error(
                "CMAM_OPEN_EPISODE_EXISTS", "Patient already has an open CMAM Episode."
            )
        episode = CmamEpisode(
            patient_id=patient_id,
            opened_on=opened_on,
            opened_location_id=location.id,
            opened_by_user_id=actor_user_id,
        )
        self.db.add(episode)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            original = getattr(exc.orig, "constraint_name", None) or getattr(
                getattr(exc.orig, "diag", None), "constraint_name", None
            )
            if original != "uq_cmam_episodes_patient_open":
                raise
            raise cmam_error(
                "CMAM_OPEN_EPISODE_EXISTS", "Patient already has an open CMAM Episode."
            ) from exc
        await self.audit.record_event(
            EventCode.CMAM_EPISODE_OPENED,
            actor_user_id=actor_user_id,
            resource_type="cmam_episode",
            resource_id=episode.id,
            location_id=location.id,
            details={"patient_id": str(patient_id)},
        )
        return episode

    async def open_episode(self, patient_id, opened_on, opened_location_id, actor_user_id):
        self._require_transaction()
        await self._lock_patient(patient_id)
        return await self._open_episode(patient_id, opened_on, opened_location_id, actor_user_id)

    async def get_or_open_episode(self, patient_id, opened_on, opened_location_id, actor_user_id):
        self._require_transaction()
        await self._lock_patient(patient_id)
        existing = await self.get_open_episode(patient_id)
        if existing is not None:
            return existing
        return await self._open_episode(patient_id, opened_on, opened_location_id, actor_user_id)

    async def _lock_episode(self, episode_id):
        episode = await self.db.scalar(
            select(CmamEpisode).where(CmamEpisode.id == episode_id).with_for_update()
        )
        if episode is None:
            raise cmam_error("CMAM_EPISODE_NOT_FOUND", "CMAM Episode not found.", 404)
        return episode

    async def close_episode(self, episode_id, closed_on, actor_user_id):
        self._require_transaction()
        patient_id = await self.db.scalar(
            select(CmamEpisode.patient_id).where(CmamEpisode.id == episode_id)
        )
        if patient_id is None:
            raise cmam_error("CMAM_EPISODE_NOT_FOUND", "CMAM Episode not found.", 404)
        await self._lock_patient(patient_id)
        await self._episode_lock(episode_id, exclusive=True)
        episode = await self._lock_episode(episode_id)
        if episode.closed_on is not None:
            raise cmam_error("CMAM_EPISODE_ALREADY_CLOSED", "CMAM Episode is already closed.")
        if closed_on < episode.opened_on:
            raise cmam_error(
                "CMAM_EPISODE_DATE_INVALID", "Episode closure cannot precede its opening.", 400
            )
        active = await self.db.scalar(
            select(ComponentEnrollment.id)
            .where(
                ComponentEnrollment.episode_id == episode.id,
                ComponentEnrollment.ended_on.is_(None),
            )
            .limit(1)
        )
        if active is not None:
            raise cmam_error(
                "CMAM_ACTIVE_ENROLLMENTS_REMAIN",
                "End every active component enrollment before closing the Episode.",
            )
        # Stage 16: a child in transit is still in the programme (2010 Table 7.2). A transfer
        # recorded as not arrived does not block closure (decision register P14).
        if await self.has_transfer_in_status(episode.id, ("pending",)):
            raise cmam_error(
                "CMAM_TRANSFER_PENDING",
                "Record the outcome of the pending transfer before closing the Episode.",
            )
        episode.closed_on = closed_on
        episode.closed_by_user_id = actor_user_id
        await self.db.flush()
        await self.audit.record_event(
            EventCode.CMAM_EPISODE_CLOSED,
            actor_user_id=actor_user_id,
            resource_type="cmam_episode",
            resource_id=episode.id,
            location_id=episode.opened_location_id,
            details={"patient_id": str(episode.patient_id)},
        )
        return episode

    async def lock_for_episode_closure(self, patient_id, episode_id):
        """Take the closure lock order up front: Patient row, then the exclusive Episode lock.

        A workflow that may close the Episode later in its transaction (an OTP exit) calls this
        before locking its own rows, so it never upgrades a shared Episode lock while another
        writer waits on a row it holds. Admission writers lock the Patient first, so they queue.
        """
        self._require_transaction()
        await self._lock_patient(patient_id)
        await self._episode_lock(episode_id, exclusive=True)

    async def has_active_enrollment(self, episode_id):
        return (
            await self.db.scalar(
                select(ComponentEnrollment.id)
                .where(
                    ComponentEnrollment.episode_id == episode_id,
                    ComponentEnrollment.ended_on.is_(None),
                )
                .limit(1)
            )
            is not None
        )

    async def has_transfer_in_status(self, episode_id, statuses=UNRESOLVED_TRANSFER_STATUSES):
        return (
            await self.db.scalar(
                select(ComponentTransfer.id)
                .where(
                    ComponentTransfer.episode_id == episode_id,
                    ComponentTransfer.status.in_(statuses),
                )
                .limit(1)
            )
            is not None
        )

    async def _latest_transfer_date(self, episode_id):
        dates = (
            await self.db.execute(
                select(
                    func.max(ComponentTransfer.transfer_date),
                    func.max(ComponentTransfer.outcome_date),
                ).where(
                    ComponentTransfer.episode_id == episode_id,
                    ComponentTransfer.status != "refused",
                )
            )
        ).one()
        present = [value for value in dates if value is not None]
        return max(present) if present else None

    async def _latest_enrollment_end(self, episode_id):
        return await self.db.scalar(
            select(func.max(ComponentEnrollment.ended_on)).where(
                ComponentEnrollment.episode_id == episode_id
            )
        )

    async def correct_episode_close_date(self, episode_id, closed_on, actor_user_id):
        """Correct a closed Episode's closure date (Stage 15, additive; SFP never calls it).

        The date may not precede the Episode opening or any enrollment end date, may not be in
        the future and may not fall after the opening of the Patient's next Episode.
        """
        self._require_transaction()
        patient_id = await self.db.scalar(
            select(CmamEpisode.patient_id).where(CmamEpisode.id == episode_id)
        )
        if patient_id is None:
            raise cmam_error("CMAM_EPISODE_NOT_FOUND", "CMAM Episode not found.", 404)
        await self._lock_patient(patient_id)
        await self._episode_lock(episode_id, exclusive=True)
        episode = await self._lock_episode(episode_id)
        if episode.closed_on is None:
            raise cmam_error(
                "CMAM_EPISODE_NOT_CLOSED", "An open CMAM Episode has no closure date to correct."
            )
        await self._validate_close_date(episode, closed_on)
        later = await self.db.scalar(
            select(func.min(CmamEpisode.opened_on)).where(
                CmamEpisode.patient_id == episode.patient_id,
                CmamEpisode.id != episode.id,
                CmamEpisode.opened_on >= episode.opened_on,
            )
        )
        if later is not None and closed_on > later:
            raise cmam_error(
                "CMAM_EPISODE_DATE_INVALID",
                "Episode closure cannot fall after the opening of the Patient's next Episode.",
                400,
            )
        if closed_on != episode.closed_on:
            episode.closed_on = closed_on
            await self.db.flush()
            await self.audit.record_event(
                EventCode.CMAM_EPISODE_CLOSE_DATE_CORRECTED,
                actor_user_id=actor_user_id,
                resource_type="cmam_episode",
                resource_id=episode.id,
                location_id=episode.opened_location_id,
                details={"patient_id": str(episode.patient_id), "changed_fields": ["closed_on"]},
            )
        return episode

    async def _validate_close_date(self, episode, closed_on):
        if closed_on < episode.opened_on:
            raise cmam_error(
                "CMAM_EPISODE_DATE_INVALID", "Episode closure cannot precede its opening.", 400
            )
        if closed_on > utc_now().date():
            raise cmam_error(
                "CMAM_EPISODE_DATE_INVALID", "Episode closure cannot be in the future.", 400
            )
        latest_end = await self._latest_enrollment_end(episode.id)
        if latest_end is not None and closed_on < latest_end:
            raise cmam_error(
                "CMAM_EPISODE_DATE_INVALID",
                "Episode closure cannot precede the end of any of its enrollments.",
                400,
            )

    async def close_episode_manually(self, access, actor, episode_id, closed_on):
        """Close an Episode left open with no active enrollment (Stage 15 manual close).

        Visible through Patient visibility, then cmam.episodes.close is required at the
        Episode's opened location or at any of its enrollments' service locations (otherwise
        404, or 403 when the permission is held nowhere). The existing close_episode rules apply
        (CMAM_ACTIVE_ENROLLMENTS_REMAIN) and the date may not precede any enrollment end.
        """
        async with access.scoped_mutation(actor):
            user_id = actor.user.id
            patient_predicate = await visible_patient_predicate(access, user_id)
            opened_scope = await access.scope_filter(
                user_id, CLOSE_PERMISSION, CmamEpisode.opened_location_id
            )
            enrollment_scope = await access.scope_filter(
                user_id, CLOSE_PERMISSION, ComponentEnrollment.service_location_id
            )
            in_scope = or_(
                opened_scope,
                select(ComponentEnrollment.id)
                .where(ComponentEnrollment.episode_id == CmamEpisode.id, enrollment_scope)
                .exists(),
            )
            episode = await self.db.scalar(
                select(CmamEpisode)
                .join(Patient, Patient.id == CmamEpisode.patient_id)
                .where(CmamEpisode.id == episode_id, patient_predicate, in_scope)
            )
            if episode is None:
                raise cmam_error("CMAM_EPISODE_NOT_FOUND", "CMAM Episode not found.", 404)
            await self._lock_patient(episode.patient_id)
            await self._episode_lock(episode.id, exclusive=True)
            episode = await self.db.scalar(
                select(CmamEpisode)
                .where(CmamEpisode.id == episode.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if episode.closed_on is not None:
                raise cmam_error("CMAM_EPISODE_ALREADY_CLOSED", "CMAM Episode is already closed.")
            if await self.has_active_enrollment(episode.id):
                raise cmam_error(
                    "CMAM_ACTIVE_ENROLLMENTS_REMAIN",
                    "End every active component enrollment before closing the Episode.",
                )
            await self._validate_close_date(episode, closed_on)
            latest_transfer = await self._latest_transfer_date(episode.id)
            if latest_transfer is not None and closed_on < latest_transfer:
                raise cmam_error(
                    "CMAM_EPISODE_DATE_INVALID",
                    "Episode closure cannot precede the latest transfer or transfer outcome date.",
                    400,
                )
            await self.close_episode(episode.id, closed_on, user_id)
        return await self.episode_detail(access, user_id, episode_id)

    async def start_component_enrollment(
        self, episode_id, component_code, service_location_id, enrolled_on, actor_user_id
    ):
        self._require_transaction()
        # Shared episode lock coordinates with close; pair lock serializes only this component.
        await self._episode_lock(episode_id)
        episode = await self.db.scalar(select(CmamEpisode).where(CmamEpisode.id == episode_id))
        if episode is None:
            raise cmam_error("CMAM_EPISODE_NOT_FOUND", "CMAM Episode not found.", 404)
        if episode.closed_on is not None:
            raise cmam_error(
                "CMAM_EPISODE_CLOSED", "Cannot enroll a component in a closed Episode."
            )
        if enrolled_on < episode.opened_on:
            raise cmam_error(
                "CMAM_ENROLLMENT_DATE_INVALID", "Enrollment cannot precede the Episode.", 400
            )
        component = await self.db.scalar(
            select(ProgrammeComponent).where(ProgrammeComponent.code == component_code)
        )
        if component is None:
            raise cmam_error("CMAM_COMPONENT_NOT_FOUND", "Programme component not found.", 404)
        if not component.is_active:
            raise cmam_error(
                "CMAM_COMPONENT_INACTIVE", "New enrollment requires an active component."
            )
        await self._component_lock(episode.id, component.id)
        location = await self._active_location(service_location_id)
        existing = await self.db.scalar(
            select(ComponentEnrollment.id)
            .where(
                ComponentEnrollment.episode_id == episode.id,
                ComponentEnrollment.component_id == component.id,
                ComponentEnrollment.ended_on.is_(None),
            )
            .limit(1)
        )
        if existing is not None:
            raise cmam_error(
                "CMAM_ACTIVE_ENROLLMENT_EXISTS",
                "This Episode already has an active enrollment in that component.",
            )
        enrollment = ComponentEnrollment(
            episode_id=episode.id,
            component_id=component.id,
            service_location_id=location.id,
            enrolled_on=enrolled_on,
            enrolled_by_user_id=actor_user_id,
        )
        self.db.add(enrollment)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            original = getattr(exc.orig, "constraint_name", None) or getattr(
                getattr(exc.orig, "diag", None), "constraint_name", None
            )
            if original != "uq_component_enrollments_episode_component_active":
                raise
            raise cmam_error(
                "CMAM_ACTIVE_ENROLLMENT_EXISTS",
                "This Episode already has an active enrollment in that component.",
            ) from exc
        await self.audit.record_event(
            EventCode.CMAM_COMPONENT_ENROLLMENT_STARTED,
            actor_user_id=actor_user_id,
            resource_type="component_enrollment",
            resource_id=enrollment.id,
            location_id=location.id,
            details={"component_code": component.code, "episode_id": str(episode.id)},
        )
        return enrollment

    async def get_active_component_enrollment(self, episode_id, component_code):
        return await self.db.scalar(
            select(ComponentEnrollment)
            .join(ProgrammeComponent)
            .where(
                ComponentEnrollment.episode_id == episode_id,
                ProgrammeComponent.code == component_code,
                ComponentEnrollment.ended_on.is_(None),
            )
        )

    async def end_component_enrollment(self, enrollment_id, ended_on, actor_user_id):
        self._require_transaction()
        enrollment_ref = await self.db.scalar(
            select(ComponentEnrollment.episode_id).where(ComponentEnrollment.id == enrollment_id)
        )
        if enrollment_ref is None:
            raise cmam_error("CMAM_ENROLLMENT_NOT_FOUND", "Component enrollment not found.", 404)
        await self._episode_lock(enrollment_ref)
        episode = await self._lock_episode(enrollment_ref)
        enrollment = await self.db.scalar(
            select(ComponentEnrollment)
            .where(ComponentEnrollment.id == enrollment_id)
            .with_for_update()
        )
        if enrollment.ended_on is not None:
            raise cmam_error(
                "CMAM_ENROLLMENT_ALREADY_ENDED", "Component enrollment has already ended."
            )
        if ended_on < enrollment.enrolled_on or ended_on < episode.opened_on:
            raise cmam_error(
                "CMAM_ENROLLMENT_DATE_INVALID", "Enrollment end date precedes its start.", 400
            )
        component = await self.db.get(ProgrammeComponent, enrollment.component_id)
        enrollment.ended_on = ended_on
        enrollment.ended_by_user_id = actor_user_id
        await self.db.flush()
        await self.audit.record_event(
            EventCode.CMAM_COMPONENT_ENROLLMENT_ENDED,
            actor_user_id=actor_user_id,
            resource_type="component_enrollment",
            resource_id=enrollment.id,
            location_id=enrollment.service_location_id,
            details={"component_code": component.code, "episode_id": str(episode.id)},
        )
        return enrollment

    async def correct_component_enrollment_end_date(self, enrollment_id, ended_on, actor_user_id):
        """Correct an ended enrollment's effective date within its caller-owned transaction."""
        self._require_transaction()
        enrollment_ref = await self.db.scalar(
            select(ComponentEnrollment.episode_id).where(ComponentEnrollment.id == enrollment_id)
        )
        if enrollment_ref is None:
            raise cmam_error("CMAM_ENROLLMENT_NOT_FOUND", "Component enrollment not found.", 404)
        await self._episode_lock(enrollment_ref)
        episode = await self._lock_episode(enrollment_ref)
        enrollment = await self.db.scalar(
            select(ComponentEnrollment)
            .where(ComponentEnrollment.id == enrollment_id)
            .with_for_update()
        )
        if enrollment.ended_on is None:
            raise cmam_error(
                "CMAM_ENROLLMENT_NOT_ENDED",
                "An active component enrollment has no end date to correct.",
            )
        if ended_on < enrollment.enrolled_on or ended_on < episode.opened_on:
            raise cmam_error(
                "CMAM_ENROLLMENT_DATE_INVALID", "Enrollment end date precedes its start.", 400
            )
        if ended_on != enrollment.ended_on:
            enrollment.ended_on = ended_on
            await self.db.flush()
            component = await self.db.get(ProgrammeComponent, enrollment.component_id)
            await self.audit.record_event(
                EventCode.CMAM_COMPONENT_ENROLLMENT_END_DATE_CORRECTED,
                actor_user_id=actor_user_id,
                resource_type="component_enrollment",
                resource_id=enrollment.id,
                location_id=enrollment.service_location_id,
                details={
                    "component_code": component.code,
                    "episode_id": str(episode.id),
                    "changed_fields": ["ended_on"],
                },
            )
        return enrollment

    async def reinstate_component_enrollment(self, enrollment_id, actor_user_id):
        """Restore an enrollment ended by a transfer that was cancelled (Stage 16, P12).

        Used only by the transfer cancellation workflow, never for exits (P6) and never exposed
        as an endpoint. Refused when the Episode is closed or another enrollment of the same
        component is active. The caller holds the closure lock order.
        """
        self._require_transaction()
        enrollment_ref = await self.db.scalar(
            select(ComponentEnrollment.episode_id).where(ComponentEnrollment.id == enrollment_id)
        )
        if enrollment_ref is None:
            raise cmam_error("CMAM_ENROLLMENT_NOT_FOUND", "Component enrollment not found.", 404)
        await self._episode_lock(enrollment_ref)
        episode = await self._lock_episode(enrollment_ref)
        enrollment = await self.db.scalar(
            select(ComponentEnrollment)
            .where(ComponentEnrollment.id == enrollment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if enrollment.ended_on is None:
            raise cmam_error(
                "CMAM_ENROLLMENT_NOT_ENDED", "The component enrollment is already active."
            )
        if episode.closed_on is not None:
            raise cmam_error(
                "CMAM_EPISODE_CLOSED", "Cannot restore an enrollment in a closed Episode."
            )
        await self._component_lock(episode.id, enrollment.component_id)
        other = await self.db.scalar(
            select(ComponentEnrollment.id)
            .where(
                ComponentEnrollment.episode_id == episode.id,
                ComponentEnrollment.component_id == enrollment.component_id,
                ComponentEnrollment.ended_on.is_(None),
            )
            .limit(1)
        )
        if other is not None:
            raise cmam_error(
                "CMAM_ACTIVE_ENROLLMENT_EXISTS",
                "This Episode already has an active enrollment in that component.",
            )
        enrollment.ended_on = None
        enrollment.ended_by_user_id = None
        await self.db.flush()
        component = await self.db.get(ProgrammeComponent, enrollment.component_id)
        await self.audit.record_event(
            EventCode.CMAM_COMPONENT_ENROLLMENT_REINSTATED,
            actor_user_id=actor_user_id,
            resource_type="component_enrollment",
            resource_id=enrollment.id,
            location_id=enrollment.service_location_id,
            details={"component_code": component.code, "episode_id": str(episode.id)},
        )
        return enrollment

    async def _episode_lock(self, episode_id, *, exclusive=False):
        key = int.from_bytes(
            blake2b(f"cmam:episode:{episode_id}".encode(), digest_size=8).digest(),
            "big",
            signed=True,
        )
        function = "pg_advisory_xact_lock" if exclusive else "pg_advisory_xact_lock_shared"
        await self.db.execute(text(f"SELECT {function}(:key)"), {"key": key})

    async def _component_lock(self, episode_id, component_id):
        key = int.from_bytes(
            blake2b(
                f"cmam:enrollment:{episode_id}:{component_id}".encode(), digest_size=8
            ).digest(),
            "big",
            signed=True,
        )
        await self.db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})

    async def list_episode_enrollments(self, episode_id):
        return list(
            await self.db.scalars(
                select(ComponentEnrollment)
                .where(ComponentEnrollment.episode_id == episode_id)
                .order_by(ComponentEnrollment.enrolled_on, ComponentEnrollment.id)
            )
        )

    async def episode_page(self, access, user_id, patient_id, pagination: PaginationParams):
        async with self.db.begin():
            predicate = await visible_patient_predicate(access, user_id)
            patient = await self.db.scalar(
                select(Patient.id).where(Patient.id == patient_id, predicate)
            )
            if patient is None:
                raise cmam_error("PATIENT_NOT_FOUND", "Patient not found.", 404)
            active_count = (
                select(func.count(ComponentEnrollment.id))
                .where(
                    ComponentEnrollment.episode_id == CmamEpisode.id,
                    ComponentEnrollment.ended_on.is_(None),
                )
                .scalar_subquery()
            )
            query = (
                select(CmamEpisode, active_count.label("active_count"))
                .options(joinedload(CmamEpisode.opened_location))
                .where(CmamEpisode.patient_id == patient_id)
                .order_by(CmamEpisode.opened_on.desc(), CmamEpisode.id.desc())
            )
            total = await self.db.scalar(
                select(func.count()).select_from(
                    select(CmamEpisode.id).where(CmamEpisode.patient_id == patient_id).subquery()
                )
            )
            rows = (
                await self.db.execute(query.offset(pagination.offset).limit(pagination.page_size))
            ).all()
            items = []
            for episode, active in rows:
                item = EpisodeSummary.model_validate(episode)
                items.append(item.model_copy(update={"active_enrollment_count": active}))
            return EpisodePage(items=items, total=total, **pagination.model_dump())

    async def episode_detail(self, access, user_id, episode_id):
        async with self.db.begin():
            predicate = await visible_patient_predicate(access, user_id)
            episode = await self.db.scalar(
                select(CmamEpisode)
                .join(Patient, Patient.id == CmamEpisode.patient_id)
                .options(joinedload(CmamEpisode.opened_location))
                .where(CmamEpisode.id == episode_id, predicate)
            )
            if episode is None:
                raise cmam_error("CMAM_EPISODE_NOT_FOUND", "CMAM Episode not found.", 404)
            enrollment_rows = (
                await self.db.execute(
                    select(ComponentEnrollment, ProgrammeComponent, Location)
                    .join(
                        ProgrammeComponent,
                        ProgrammeComponent.id == ComponentEnrollment.component_id,
                    )
                    .join(Location, Location.id == ComponentEnrollment.service_location_id)
                    .where(ComponentEnrollment.episode_id == episode.id)
                    .order_by(ComponentEnrollment.enrolled_on, ComponentEnrollment.id)
                    .limit(101)
                )
            ).all()
            active_count = await self.db.scalar(
                select(func.count(ComponentEnrollment.id)).where(
                    ComponentEnrollment.episode_id == episode.id,
                    ComponentEnrollment.ended_on.is_(None),
                )
            )
            return EpisodeDetail(
                id=episode.id,
                patient_id=episode.patient_id,
                opened_on=episode.opened_on,
                opened_location=LocationView.model_validate(episode.opened_location),
                closed_on=episode.closed_on,
                status="closed" if episode.closed_on else "open",
                active_enrollment_count=active_count,
                created_at=episode.created_at,
                updated_at=episode.updated_at,
                opened_by_user_id=episode.opened_by_user_id,
                closed_by_user_id=episode.closed_by_user_id,
                enrollments=[self._enrollment_view(row) for row in enrollment_rows[:100]],
                enrollments_has_more=len(enrollment_rows) > 100,
            )

    def _enrollment_view(self, row):
        enrollment, component, location = row
        return EnrollmentSummary(
            id=enrollment.id,
            component_code=component.code,
            component_name=component.name,
            service_location=LocationView.model_validate(location),
            enrolled_on=enrollment.enrolled_on,
            ended_on=enrollment.ended_on,
            status="ended" if enrollment.ended_on else "active",
        )

    async def enrollment_page(self, access, user_id, episode_id, pagination: PaginationParams):
        async with self.db.begin():
            predicate = await visible_patient_predicate(access, user_id)
            episode = await self.db.scalar(
                select(CmamEpisode.id)
                .join(Patient, Patient.id == CmamEpisode.patient_id)
                .where(CmamEpisode.id == episode_id, predicate)
            )
            if episode is None:
                raise cmam_error("CMAM_EPISODE_NOT_FOUND", "CMAM Episode not found.", 404)
            query = (
                select(ComponentEnrollment, ProgrammeComponent, Location)
                .join(ProgrammeComponent, ProgrammeComponent.id == ComponentEnrollment.component_id)
                .join(Location, Location.id == ComponentEnrollment.service_location_id)
                .where(ComponentEnrollment.episode_id == episode_id)
                .order_by(ComponentEnrollment.enrolled_on, ComponentEnrollment.id)
            )
            total = await self.db.scalar(
                select(func.count()).select_from(
                    select(ComponentEnrollment.id)
                    .where(ComponentEnrollment.episode_id == episode_id)
                    .subquery()
                )
            )
            rows = (
                await self.db.execute(query.offset(pagination.offset).limit(pagination.page_size))
            ).all()
            return EnrollmentPage(
                items=[self._enrollment_view(row) for row in rows],
                total=total,
                **pagination.model_dump(),
            )
