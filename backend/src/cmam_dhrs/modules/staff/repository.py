from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from cmam_dhrs.modules.auth.models import UserAccount
from cmam_dhrs.modules.staff.models import StaffProfile
from cmam_dhrs.modules.staff.schemas import StaffFields, StaffView
from cmam_dhrs.shared.pagination import Page


def staff_view(staff, user):
    return StaffView(
        **{key: getattr(staff, key) for key in StaffFields.model_fields},
        id=staff.id,
        user_account_id=user.id,
        email=user.email,
        account_status=user.status,
        activated_at=user.activated_at,
        created_at=staff.created_at,
        updated_at=staff.updated_at,
    )


class StaffRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    def query(self):
        return select(StaffProfile, UserAccount).join(
            UserAccount, UserAccount.id == StaffProfile.user_account_id
        )

    async def detail(self, staff_id):
        return (
            await self.db.execute(self.query().where(StaffProfile.id == staff_id))
        ).one_or_none()

    async def identifier_exists(self, identifier, excluding=None):
        query = select(StaffProfile.id).where(StaffProfile.staff_identifier == identifier)
        if excluding is not None:
            query = query.where(StaffProfile.id != excluding)
        return await self.db.scalar(query)

    async def listing(
        self, pagination, search=None, email=None, status=None, staff_identifier=None
    ):
        query = self.query()
        if search:
            query = query.where(
                func.concat_ws(
                    " ", StaffProfile.first_name, StaffProfile.middle_name, StaffProfile.last_name
                ).icontains(search.strip(), autoescape=True)
            )
        if email:
            query = query.where(UserAccount.email == email.strip().lower())
        if status:
            query = query.where(UserAccount.status == status)
        if staff_identifier:
            query = query.where(StaffProfile.staff_identifier == staff_identifier.strip())
        total = await self.db.scalar(select(func.count()).select_from(query.subquery()))
        rows = (
            await self.db.execute(
                query.order_by(StaffProfile.last_name, StaffProfile.first_name, StaffProfile.id)
                .offset(pagination.offset)
                .limit(pagination.page_size)
            )
        ).all()
        return Page[StaffView](
            items=[staff_view(staff, user) for staff, user in rows],
            total=total,
            **pagination.model_dump(),
        )
