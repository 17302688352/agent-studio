import asyncio
from contextlib import contextmanager
from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.exceptions import RequestValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.agents.service import AgentNotFoundError
from agent_studio.database import get_session
from agent_studio.mcp.bindings import MCPBindingError, read_bindings, validate_selection
from agent_studio.mcp.router import local_management
from agent_studio.mcp.schemas import MCPBinding
from agent_studio.tools import get_available_tools
from agent_studio.skills import drafts, history, uploads
from agent_studio.skills.bindings import SkillBindingError
from agent_studio.skills.schemas import (
    RemoveSkill, RestoreRequest, SkillHistory, SwitchRequest,
    SkillDraftCreate, SkillToolOption,
    SkillDraftRead,
    SkillDraftRevision,
    SkillDraftSummary,
    SkillDraftUpdate,
    SkillDependencyCheck,
    SkillError,
    SkillVersionDetail,
    SkillVersionImport,
    SkillVersionPage,
    SkillVersionPolicyRead,
    SkillVersionSetEnabled,
)
from agent_studio.skills.service import (
    SkillPackageImportError,
    SkillVersionConflictError,
    check_skill_dependencies,
    get_skill_version_by_id,
    import_skill_version,
    list_skill_versions, list_tool_options,
    set_skill_version_enabled,
)


router = APIRouter(
    prefix="/api/skills",
    tags=["Skills"],
)


def require_editor(request: Request) -> None:
    if not local_management(request):
        raise HTTPException(403, "仅允许本机管理技能草稿")


editor = APIRouter(
    prefix="/drafts", dependencies=[Depends(require_editor)],
    responses={403: {"model": SkillError}, 409: {"model": SkillError}},
)


@editor.get("", summary="列出未发布的技能草稿")
async def list_drafts(session: AsyncSession = Depends(get_session)) -> list[SkillDraftSummary]:
    return await drafts.list_drafts(session)


@editor.get("/{draft_id}", summary="继续编辑技能草稿", responses={404: {"model": SkillError}})
async def read_draft(draft_id: UUID, session: AsyncSession = Depends(get_session)) -> SkillDraftRead:
    result = await drafts.read_draft(session, draft_id)
    if result is None:
        raise HTTPException(404, "草稿不存在或已发布")
    return result


@editor.post("", status_code=201, summary="新建技能草稿")
async def create_draft(body: SkillDraftCreate, session: AsyncSession = Depends(get_session)) -> SkillDraftRead:
    try:
        return await drafts.create_draft(session, body)
    except SkillVersionConflictError as exc:
        raise HTTPException(409, str(exc)) from exc


@editor.put("/{draft_id}", summary="按修订号保存技能草稿")
async def update_draft(
    draft_id: UUID, body: SkillDraftUpdate, session: AsyncSession = Depends(get_session),
) -> SkillDraftRead:
    try:
        return await drafts.update_draft(session, draft_id, body)
    except SkillVersionConflictError as exc:
        raise HTTPException(409, str(exc)) from exc


@editor.post("/{draft_id}/publish", status_code=201, summary="发布指定草稿修订")
async def publish_draft(
    draft_id: UUID, body: SkillDraftRevision, session: AsyncSession = Depends(get_session),
) -> SkillVersionDetail:
    try:
        return await drafts.publish_draft(session, draft_id, body.revision)
    except SkillVersionConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("body", "content"), "msg": str(exc)}]
        ) from exc


router.include_router(editor)


# 直接消费文件字节，先限制实际接收量再解析，避免 multipart 临时文件和数据库事务。
async def _preview[T](
    request: Request, filename: str, limit: int, parse: Callable[[str, bytes], T],
) -> T:
    buffer = bytearray()
    async for chunk in request.stream():
        if len(buffer) + len(chunk) > limit:
            raise HTTPException(413, f"上传内容不能超过 {limit // 1024} KiB")
        buffer.extend(chunk)
    try:
        if not buffer:
            raise ValueError("文件为空，请重新选择")
        return await asyncio.to_thread(parse, filename, bytes(buffer))
    except uploads.UploadTooLarge as exc:
        raise HTTPException(413, str(exc)) from exc
    except ValueError as exc:
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("body", "file"), "msg": str(exc)}]
        ) from exc


binary_body = {"requestBody": {"required": True, "content": {
    "application/octet-stream": {"schema": {"type": "string", "format": "binary"}},
}}}
previews = APIRouter(
    prefix="/uploads", dependencies=[Depends(require_editor)],
    responses={code: {"model": SkillError} for code in (403, 413)},
)
Filename = Annotated[str, Query(min_length=1, max_length=256)]


@previews.post("/preview", summary="预览 SKILL.md 或 ZIP 技能包", openapi_extra=binary_body)
async def preview_upload(request: Request, filename: Filename) -> SkillDraftCreate:
    return await _preview(request, filename, uploads.MAX_UPLOAD, uploads.preview_skill)


@previews.post("/resource", summary="校验单份 Markdown 引用资料", openapi_extra=binary_body)
async def preview_resource(request: Request, filename: Filename) -> str:
    return await _preview(request, filename, uploads.MAX_FILE, uploads.preview_resource)


router.include_router(previews)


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


@router.post(
    "/versions/import",
    response_model=SkillVersionDetail,
    status_code=status.HTTP_201_CREATED,
    summary="导入技能版本",
    responses={
        409: {"model": SkillError, "description": "技能版本已存在"},
    },
)
async def import_skill_version_endpoint(
    body: SkillVersionImport,
    session: AsyncSession = Depends(get_session),
) -> SkillVersionDetail:
    try:
        return await import_skill_version(session, body)
    except SkillVersionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except SkillPackageImportError as exc:
        # 与请求体校验共用同一份 422 契约，不暴露服务端文件路径。
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("body", "name"), "msg": str(exc)}]
        ) from exc


@router.put(
    "/versions/{version_id}/enabled",
    response_model=SkillVersionPolicyRead,
    summary="设置技能版本启用状态",
    responses={404: {"model": SkillError, "description": "技能版本不存在"}},
)
async def set_skill_version_enabled_endpoint(
    version_id: UUID,
    body: SkillVersionSetEnabled,
    session: AsyncSession = Depends(get_session),
) -> SkillVersionPolicyRead:
    policy = await set_skill_version_enabled(session, version_id, body.enabled)
    if policy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="技能版本不存在",
        )
    return policy


@router.get(
    "/versions/{version_id}/dependencies",
    response_model=SkillDependencyCheck,
    summary="检查技能版本依赖",
    responses={
        404: {"model": SkillError, "description": "技能版本或 Agent 不存在"}
    },
)
async def check_skill_dependencies_endpoint(
    version_id: UUID,
    agent_id: UUID,
    session: AsyncSession = Depends(get_session),
) -> SkillDependencyCheck:
    return await _dependencies(session, version_id, agent_id, None)


# 未保存的工具选择仅用于预览技能可用性，不能写入授权或发起调用。
@router.post("/versions/{version_id}/dependencies", summary="预览编辑中草稿的技能依赖")
async def preview_dependencies(
    request: Request, version_id: UUID, agent_id: UUID, bindings: list[MCPBinding],
    session: AsyncSession = Depends(get_session),
) -> SkillDependencyCheck:
    if not local_management(request):
        raise HTTPException(403, "仅允许本机预览工具绑定")
    return await _dependencies(session, version_id, agent_id, bindings)


async def _dependencies(
    session: AsyncSession, version_id: UUID, agent_id: UUID, bindings: list[MCPBinding] | None,
) -> SkillDependencyCheck:
    try:
        local = get_available_tools(agent_id)
        async with session.begin():
            selected = await read_bindings(session, agent_id) if bindings is None else bindings
            available = await validate_selection(session, selected, [], local)
        result = await check_skill_dependencies(
            session, version_id, agent_id, available_tools=available,
        )
    except MCPBindingError as exc:
        raise HTTPException(422, str(exc)) from exc
    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="技能版本不存在",
        )
    return result


management = APIRouter(
    dependencies=[Depends(require_editor)],
    responses={403: {"model": SkillError}, 409: {"model": SkillError}},
)


@contextmanager
def history_errors():
    try:
        yield
    except (history.HistoryConflict, MCPBindingError, SkillBindingError) as exc:
        raise HTTPException(409, str(exc)) from exc


@management.get("/tool-options", summary="列出技能可选的工具依赖")
async def tool_options(db: AsyncSession = Depends(get_session)) -> list[SkillToolOption]:
    return await list_tool_options(db)


@management.get("/history/{name}", summary="读取技能版本与关联智能体")
async def read_history(name: str, db: AsyncSession = Depends(get_session)) -> SkillHistory:
    return await history.history(db, name)


@management.post("/history/{name}/{vid}/restore", summary="将指定版本恢复为可编辑草稿")
async def restore_skill(
    name: str, vid: UUID, body: RestoreRequest, db: AsyncSession = Depends(get_session),
) -> SkillDraftRead:
    with history_errors():
        return await history.restore(db, name, vid, body)


@management.post("/history/{name}/{vid}/switch", status_code=204, summary="切换所选智能体的技能版本")
async def switch_skill(
    name: str, vid: UUID, body: SwitchRequest, db: AsyncSession = Depends(get_session),
):
    with history_errors():
        await history.switch_agents(db, name, vid, body)


@management.delete("/history/{name}/{vid}", status_code=204, summary="移除未绑定版本")
async def delete_version(name: str, vid: UUID, db: AsyncSession = Depends(get_session)):
    with history_errors():
        await history.remove_versions(db, name, RemoveSkill(version_ids=[vid]), entire=False)


@management.delete("/history/{name}", status_code=204, summary="删除整个技能和已确认的草稿")
async def delete_skill(name: str, body: RemoveSkill, db: AsyncSession = Depends(get_session)):
    with history_errors():
        await history.remove_versions(db, name, body, entire=True)


@management.delete("/drafts/{draft_id}", status_code=204, summary="按修订号删除技能草稿")
async def delete_draft(
    draft_id: UUID, revision: Annotated[int, Query(ge=1)], db: AsyncSession = Depends(get_session),
):
    with history_errors():
        await history.discard(db, draft_id, revision)


router.include_router(management)
