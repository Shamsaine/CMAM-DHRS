from sqlalchemy import select

from cmam_dhrs.modules.reference_data.models import ReferenceSet, ReferenceValue


class ReferenceRepository:
    def __init__(self, db):
        self.db = db

    async def set_by_code(self, code):
        return await self.db.scalar(select(ReferenceSet).where(ReferenceSet.code == code))

    async def value_by_code(self, set_id, code):
        return await self.db.scalar(
            select(ReferenceValue).where(
                ReferenceValue.reference_set_id == set_id, ReferenceValue.code == code
            )
        )
