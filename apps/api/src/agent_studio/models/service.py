from agent_studio.models.schemas import ModelOption
from agent_studio.config import ArkSettings


def list_models() -> list[ModelOption]:
    # 1. 获取 ArkSettings
    settings = ArkSettings()

    # 2. 返回当前已配置的真实对话模型
    return [
        ModelOption(
            key="ark-default",
            name=settings.model_id,
        )
    ]


def get_model_option(
    model_key: str,
) -> ModelOption | None:
    # 从 list_models() 中查找对应的模型选项
    for option in list_models():
        if option.key == model_key:
            return option
    return None