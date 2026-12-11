from typing import Annotated
from uuid import UUID

from fastapi import Depends

from cmam_dhrs.api.dependencies import DatabaseSession, SettingsDependency
from cmam_dhrs.modules.access.service import AccessService
from cmam_dhrs.modules.auth.dependencies import CurrentUser
from cmam_dhrs.modules.auth.service import Principal


def get_access_service(db: DatabaseSession, settings: SettingsDependency) -> AccessService:
    return AccessService(db, settings)


AccessServiceDependency = Annotated[AccessService, Depends(get_access_service)]


def require_permission(code: str):
    async def authorize(actor: CurrentUser, service: AccessServiceDependency) -> Principal:
        await service.authorize(actor, code)
        return actor

    return authorize


def require_location_permission(code: str):
    async def authorize(
        location_id: UUID, actor: CurrentUser, service: AccessServiceDependency
    ) -> Principal:
        await service.authorize(actor, code, location_id)
        return actor

    return authorize
