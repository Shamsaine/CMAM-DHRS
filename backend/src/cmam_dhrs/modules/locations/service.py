from sqlalchemy import func, select

from cmam_dhrs.modules.access.service import AccessService, access_error, access_event
from cmam_dhrs.modules.audit.events import EventCode
from cmam_dhrs.modules.audit.service import AuditService
from cmam_dhrs.modules.locations.models import Location
from cmam_dhrs.modules.locations.repository import LocationRepository, ancestors, descendants
from cmam_dhrs.modules.locations.schemas import LocationView

PARENTS = {
    "state": set(),
    "lga": {"state"},
    "ward": {"lga"},
    "community": {"ward"},
    "facility": {"community", "ward", "lga"},
}


class LocationService:
    def __init__(self, db, settings):
        self.db = db
        self.audit = AuditService(db)
        self.access = AccessService(db, settings)
        self.repo = LocationRepository(db)

    async def get(self, location_id):
        location = await self.repo.get(location_id)
        if location is None:
            raise access_error("LOCATION_NOT_FOUND", "Location not found.", 404)
        return location

    async def unique(self, type_, parent_id, name, code, exclude=None):
        name_match = (Location.parent_id == parent_id) & (
            func.lower(func.btrim(Location.name)) == func.lower(func.btrim(name))
        )
        match = name_match if code is None else name_match | (Location.code == code)
        query = select(Location.id).where(Location.type == type_, match)
        if exclude is not None:
            query = query.where(Location.id != exclude)
        if await self.db.scalar(query.limit(1)):
            raise access_error(
                "LOCATION_EXISTS", "A location with this name or code already exists."
            )

    async def create(self, actor, body):
        async with self.access.administration(actor, "locations.manage", body.parent_id):
            if body.type == "state":
                if body.parent_id is not None:
                    raise access_error(
                        "LOCATION_PARENT_INVALID", "States cannot have parents.", 400
                    )
            else:
                if body.parent_id is None:
                    raise access_error("LOCATION_PARENT_REQUIRED", "A parent is required.", 400)
                parent = await self.get(body.parent_id)
                if parent.type not in PARENTS[body.type]:
                    raise access_error("LOCATION_PARENT_INVALID", "Invalid parent type.", 400)
                if not parent.is_active:
                    raise access_error("LOCATION_PARENT_INACTIVE", "Parent location is inactive.")
            await self.unique(body.type, body.parent_id, body.name, body.code)
            location = Location(**body.model_dump())
            self.db.add(location)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.LOCATION_CREATED,
                actor_user_id=actor.user.id,
                resource_type="location",
                resource_id=location.id,
                details={},
                location_id=location.id,
            )
            result = LocationView.model_validate(location)
        access_event("LOCATION_CREATED", actor.user.id, location.id)
        return result

    async def update(self, actor, location_id, body):
        async with self.access.administration(actor, "locations.manage", location_id):
            location = await self.get(location_id)
            changes = body.model_dump(exclude_unset=True)
            await self.unique(
                location.type,
                location.parent_id,
                changes.get("name", location.name),
                changes.get("code", location.code),
                location.id,
            )
            for field, value in changes.items():
                setattr(location, field, value)
            await self.db.flush()
            await self.audit.record_event(
                EventCode.LOCATION_UPDATED,
                actor_user_id=actor.user.id,
                resource_type="location",
                resource_id=location.id,
                details={"changed_fields": sorted(changes)},
                location_id=location.id,
            )
            result = LocationView.model_validate(location)
        access_event("LOCATION_UPDATED", actor.user.id, location_id)
        return result

    async def set_active(self, actor, location_id, active):
        async with self.access.administration(actor, "locations.manage", location_id):
            location = await self.get(location_id)
            if not active and await self.db.scalar(
                select(Location.id)
                .where(Location.parent_id == location_id, Location.is_active.is_(True))
                .limit(1)
            ):
                raise access_error("LOCATION_ACTIVE_CHILDREN", "Deactivate active children first.")
            if active and location.parent_id and not (await self.get(location.parent_id)).is_active:
                raise access_error("LOCATION_PARENT_INACTIVE", "Reactivate the parent first.")
            location.is_active = active
            await self.db.flush()
            await self.audit.record_event(
                EventCode.LOCATION_REACTIVATED if active else EventCode.LOCATION_DEACTIVATED,
                actor_user_id=actor.user.id,
                resource_type="location",
                resource_id=location.id,
                location_id=location.id,
            )
            result = LocationView.model_validate(location)
        access_event(
            "LOCATION_REACTIVATED" if active else "LOCATION_DEACTIVATED", actor.user.id, location_id
        )
        return result

    async def detail(self, actor, location_id):
        async with self.db.begin():
            await self.access.require(actor.user.id, "locations.read", location_id)
            return LocationView.model_validate(await self.get(location_id))

    async def listing(
        self,
        actor,
        pagination,
        type_=None,
        parent_id=None,
        is_active=None,
        search=None,
        root_id=None,
        relation=None,
    ):
        async with self.db.begin():
            predicate = await self.access.scope_filter(actor.user.id, "locations.read", Location.id)
            query = select(Location).where(predicate)
            if root_id is not None:
                await self.access.require(actor.user.id, "locations.read", root_id)
                await self.get(root_id)
                if relation == "children":
                    query = query.where(Location.parent_id == root_id)
                elif relation == "ancestors":
                    chain = ancestors(root_id)
                    query = query.where(Location.id.in_(select(chain.c.id)), Location.id != root_id)
                else:
                    branch = descendants(select(Location.id).where(Location.id == root_id))
                    query = query.where(
                        Location.id.in_(select(branch.c.id)), Location.id != root_id
                    )
            if type_ is not None:
                query = query.where(Location.type == type_)
            if parent_id is not None:
                query = query.where(Location.parent_id == parent_id)
            if is_active is not None:
                query = query.where(Location.is_active == is_active)
            if search is not None:
                query = query.where(Location.name.icontains(search.strip(), autoescape=True))
            # The hierarchy's type order gives ancestors root-to-parent ordering.
            from sqlalchemy import case

            order = case({kind: index for index, kind in enumerate(PARENTS)}, value=Location.type)
            return await self.access.repo.page(
                query.order_by(order, func.lower(Location.name), Location.id),
                pagination,
                LocationView,
            )
