import logging

from sqlalchemy import select

from cmam_dhrs.modules.access.models import LocationRoleAssignment
from cmam_dhrs.modules.access.permissions import SYSTEM_ADMINISTRATOR
from cmam_dhrs.modules.access.schemas import LocationAssignmentView
from cmam_dhrs.modules.access.service import AccessService, access_error, access_event
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.auth.repository import AuthRepository
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.shared.datetime import utc_now


def assignment_event(event, actor, assignment, role):
    logging.getLogger(__name__).info(
        event,
        extra={
            "actor_account_id": str(actor.user.id),
            "target_id": str(assignment.id),
            "location_id": str(assignment.location_id),
            "target_user_id": str(assignment.user_account_id),
            "role_code": role.code,
        },
    )


class LocationAssignmentService(AccessService):
    async def delegation(self, actor, role, location_id):
        await self.require(actor.user.id, "access.location_assignments.manage", location_id)
        if any(
            item.code == SYSTEM_ADMINISTRATOR
            for item in await self.repo.effective_roles(actor.user.id)
        ):
            return
        held = set(await self.repo.effective_permissions(actor.user.id, location_id))
        if set(await self.repo.role_permissions(role.id)) - held:
            access_event("LOCATION_AUTHZ_DENIED", actor.user.id, location_id)
            raise access_error(
                "ACCESS_DELEGATION_DENIED",
                "Cannot delegate permissions you do not hold at this location.",
                403,
            )

    async def listing(
        self, actor, pagination, user_id=None, role_id=None, location_id=None, status=None
    ):
        async with self.db.begin():
            predicate = await self.scope_filter(
                actor.user.id,
                "access.location_assignments.read",
                LocationRoleAssignment.location_id,
            )
            query = select(LocationRoleAssignment).where(predicate)
            for column, value in (
                (LocationRoleAssignment.user_account_id, user_id),
                (LocationRoleAssignment.role_id, role_id),
                (LocationRoleAssignment.location_id, location_id),
            ):
                if value is not None:
                    query = query.where(column == value)
            if status is not None:
                query = query.where(
                    LocationRoleAssignment.revoked_at.is_(None)
                    if status == "active"
                    else LocationRoleAssignment.revoked_at.is_not(None)
                )
            return await self.repo.page(
                query.order_by(LocationRoleAssignment.assigned_at, LocationRoleAssignment.id),
                pagination,
                LocationAssignmentView,
            )

    async def assign_location(self, actor, body):
        async with self.administrative_actor(actor):
            await self.require(
                actor.user.id, "access.location_assignments.manage", body.location_id
            )
            location = await self.db.get(Location, body.location_id)
            if location is None:
                raise access_error("LOCATION_NOT_FOUND", "Location not found.", 404)
            if not location.is_active:
                raise access_error(
                    "LOCATION_INACTIVE", "Cannot assign roles at inactive locations."
                )
            role = await self.repo.role_by_code(body.role_code)
            if role is None:
                raise access_error("ACCESS_ROLE_NOT_FOUND", "Role not found.", 404)
            if role.scope_mode != "location":
                raise access_error(
                    "ACCESS_ROLE_SCOPE_INVALID",
                    "Only location roles can receive location assignments.",
                )
            if not role.is_active:
                raise access_error("ACCESS_ROLE_INACTIVE", "Role is inactive.")
            await self.delegation(actor, role, body.location_id)
            if await AuthRepository(self.db).user_by_id(body.user_id, lock=True) is None:
                raise access_error("ACCESS_ACCOUNT_NOT_FOUND", "Account not found.", 404)
            existing = await self.db.scalar(
                select(LocationRoleAssignment.id).where(
                    LocationRoleAssignment.user_account_id == body.user_id,
                    LocationRoleAssignment.role_id == role.id,
                    LocationRoleAssignment.location_id == body.location_id,
                    LocationRoleAssignment.revoked_at.is_(None),
                )
            )
            if existing:
                raise access_error(
                    "ACCESS_ASSIGNMENT_EXISTS", "An active assignment already exists."
                )
            assignment = LocationRoleAssignment(
                user_account_id=body.user_id,
                role_id=role.id,
                location_id=body.location_id,
                assigned_by_user_id=actor.user.id,
            )
            self.db.add(assignment)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.LOCATION_ROLE_ASSIGNED,
                actor_user_id=actor.user.id,
                resource_type="location_role_assignment",
                resource_id=assignment.id,
                details={"role_code": role.code, "target_user_id": str(assignment.user_account_id)},
                location_id=assignment.location_id,
            )
            result = LocationAssignmentView.model_validate(assignment)
        assignment_event("LOCATION_ROLE_ASSIGNED", actor, assignment, role)
        return result

    async def revoke_location(self, actor, assignment_id, reason):
        async with self.administrative_actor(actor):
            assignment = await self.db.get(LocationRoleAssignment, assignment_id)
            if assignment is None:
                raise access_error("ACCESS_ASSIGNMENT_NOT_FOUND", "Assignment not found.", 404)
            role = await self._role(assignment.role_id)
            await self.delegation(actor, role, assignment.location_id)
            if assignment.revoked_at is not None:
                raise access_error("ACCESS_ASSIGNMENT_REVOKED", "Assignment is already revoked.")
            assignment.revoked_at = utc_now()
            assignment.revoked_by_user_id = actor.user.id
            assignment.revocation_reason = reason
            await self.db.flush()
            await self.audit.record_event(
                EventCode.LOCATION_ROLE_REVOKED,
                actor_user_id=actor.user.id,
                resource_type="location_role_assignment",
                resource_id=assignment.id,
                details={"role_code": role.code, "target_user_id": str(assignment.user_account_id)},
                location_id=assignment.location_id,
            )
            result = LocationAssignmentView.model_validate(assignment)
        assignment_event("LOCATION_ROLE_REVOKED", actor, assignment, role)
        return result
