class ModelError(Exception):
    """模型调用相关异常的基类。"""

    code = "MODEL_ERROR"


class ModelTimeoutError(ModelError):
    """模型调用超时。"""

    code = "MODEL_TIMEOUT"


class ModelRateLimitError(ModelError):
    """上游限流。"""

    code = "MODEL_RATE_LIMITED"


class ModelConfigError(ModelError):
    """模型鉴权、权限或配置异常。"""

    code = "MODEL_CONFIG_ERROR"


class ModelUnavailableError(ModelError):
    """网络故障或上游 5xx 服务不可用。"""

    code = "MODEL_UNAVAILABLE"


class ModelInvalidResponseError(ModelError):
    """模型响应不符合预期。"""

    code = "MODEL_INVALID_RESPONSE"


class ModelUpstreamError(ModelError):
    """其他上游状态异常。"""

    code = "MODEL_UPSTREAM_ERROR"
