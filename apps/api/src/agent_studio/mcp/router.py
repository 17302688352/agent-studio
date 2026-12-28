from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncSession

from agent_studio.database import get_session
from agent_studio.mcp import operations, service
from agent_studio.mcp.schemas import (
    AtRevision, ConnectionCheck, Discovery, ErrorResponse, RefreshResult, ServerCreate,
    ServerDetail, ServerPage, ServerRead, ServerUpdate, SetEnabled, ToolReference,
    ToolTrial, TrialResult,
)
from agent_studio.mcp.service import ManagementError

DB = Annotated[AsyncSession, Depends(get_session)]


# D16 统一认证前，管理入口只允许本机与本地 Studio。错误不回显原始请求或凭据。
def local_management(request: Request) -> bool:
    local = {"127.0.0.1", "::1", "localhost"}
    origin = request.headers.get("origin")
    allowed = {str(request.base_url).rstrip("/"), "http://127.0.0.1:5176", "http://localhost:5176"}
    return bool(request.client and request.client.host in local and request.url.hostname in local
                and (not origin or origin in allowed) and request.headers.get("sec-fetch-site") != "cross-site")


class ManagementRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def protected(request: Request) -> Response:
            try:
                if not local_management(request):
                    raise ManagementError(403, "MCP_LOCAL_ONLY", "仅允许本机管理 MCP 服务")
                return await handler(request)
            except RequestValidationError:
                problem = ManagementError(422, "MCP_INVALID_REQUEST", "请求字段或参数无效")
            except ManagementError as exc:
                problem = exc
            return JSONResponse(
                status_code=problem.status, content={"detail": problem.problem.model_dump(mode="json")},
            )

        return protected


router = APIRouter(
    prefix="/api/mcp/servers", tags=["MCP"], route_class=ManagementRoute,
    responses={code: {"model": ErrorResponse} for code in (403, 404, 409, 422, 502, 504)},
)


@router.get("", summary="分页查询 MCP 服务")
async def list_servers(
    db: DB, page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ServerPage:
    return await service.list_servers(db, page, page_size)


@router.post("", status_code=201, summary="注册 MCP 服务")
async def create_server(data: ServerCreate, db: DB) -> ServerRead:
    await operations.validate_config(data)
    return await service.save_server(db, data)


@router.get("/{sid}", summary="读取服务与上次成功的工具目录")
async def server_detail(sid: UUID, db: DB) -> ServerDetail:
    return await service.read_server(db, sid)


@router.put("/{sid}", summary="更新 MCP 服务配置")
async def update_server(sid: UUID, data: ServerUpdate, db: DB) -> ServerRead:
    await operations.validate_config(data)
    return await service.save_server(db, data, sid)


@router.patch("/{sid}/enabled", summary="启用或停用 MCP 服务")
async def set_enabled(sid: UUID, data: SetEnabled, db: DB) -> ServerRead:
    return await service.set_enabled(db, sid, data.revision, data.enabled)


@router.get("/{sid}/references", summary="查询 Agent 引用及定义复核状态")
async def list_references(sid: UUID, db: DB) -> list[ToolReference]:
    return await service.references(db, sid)


@router.delete("/{sid}", status_code=204, summary="删除未被引用的服务及其目录")
async def delete_server(sid: UUID, revision: Annotated[int, Query(ge=1)], db: DB) -> Response:
    await service.delete_server(db, sid, revision)
    return Response(status_code=204)


@router.post("/{sid}/test", summary="测试连接、协议和工具发现能力")
async def test_server(sid: UUID, data: AtRevision, db: DB) -> ConnectionCheck:
    return await operations.inspect_server(db, sid, data.revision, preview=False)


@router.post("/{sid}/discover", summary="预览远端工具与目录差异，不写库")
async def discover_tools(sid: UUID, data: AtRevision, db: DB) -> Discovery:
    return await operations.inspect_server(db, sid, data.revision, preview=True)


@router.post("/{sid}/refresh", summary="重新发现并原子更新目录")
async def refresh_catalog(sid: UUID, data: AtRevision, db: DB) -> RefreshResult:
    return await operations.refresh(db, sid, data.revision)


@router.post("/{sid}/trial", summary="确认并真实试调指定版本的单个工具")
async def trial_tool(sid: UUID, data: ToolTrial, db: DB) -> TrialResult:
    return await operations.trial(db, sid, data)
