from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.database import get_session
from agent_studio.skills.schemas import SkillError, SkillVersionDetail, SkillVersionPage
from agent_studio.skills.service import get_skill_version_by_id, list_skill_versions


router = APIRouter(
    prefix="/api/skills",
    tags=["Skills"],
)


@router.get(
    "/versions",
    response_model=SkillVersionPage,
    summary="获取技能版本分页列表",
)
async def list_skill_versions_endpoint(
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    session: AsyncSession = Depends(get_session),
) -> SkillVersionPage:
    return await list_skill_versions(session, page=page, page_size=page_size)


@router.get(
    "/versions/{version_id}",
    response_model=SkillVersionDetail,
    summary="获取技能版本详情",
    responses={404: {"model": SkillError, "description": "技能版本不存在"}},
)
async def get_skill_version_endpoint(
    version_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> SkillVersionDetail:
    skill_version = await get_skill_version_by_id(session, version_id)
    if skill_version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="技能版本不存在",
        )
    return skill_version
