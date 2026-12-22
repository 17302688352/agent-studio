from fastapi import APIRouter

from agent_studio.models.schemas import ModelOption
from agent_studio.models.service import list_models

router = APIRouter(
    prefix="/api/models",
    tags=["Models"],
)


@router.get(
    "",
    response_model=list[ModelOption],
    summary="获取可用对话模型",
)
def get_models() -> list[ModelOption]:
    return list_models()
