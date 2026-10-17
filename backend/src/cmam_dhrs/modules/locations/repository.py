from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cmam_dhrs.modules.locations.models import Location


def ancestors(location_id: UUID):
    """Inclusive ancestor IDs, UNION prevents loops even on corrupt imported data."""
    chain = (
        select(Location.id, Location.parent_id)
        .where(Location.id == location_id)
        .cte(recursive=True)
    )
    return chain.union(
        select(Location.id, Location.parent_id).join(chain, Location.id == chain.c.parent_id)
    )


def descendants(roots):
    """Inclusive descendants; deduplicate overlapping assignment roots in PostgreSQL."""
    branch = select(Location.id).where(Location.id.in_(roots)).cte(recursive=True)
    return branch.union(select(Location.id).join(branch, Location.parent_id == branch.c.id))


class LocationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self, location_id):
        return await self.db.get(Location, location_id, populate_existing=True)

    def children(self, location_id):
        return select(Location).where(Location.parent_id == location_id)

    async def is_ancestor(self, ancestor_id, descendant_id):
        chain = ancestors(descendant_id)
        return bool(await self.db.scalar(select(chain.c.id).where(chain.c.id == ancestor_id)))
