from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from agent_studio.exceptions import (
    ModelError,
    ModelInvalidResponseError,
    ModelRateLimitError,
    ModelTimeoutError,
)
from agent_studio.main import app


def test_chat_openapi_contract() -> None:
    with TestClient(app) as client:
        document = client.get("/openapi.json").json()
    operation = document["paths"]["/api/chat"]["post"]
    schemas = document["components"]["schemas"]
    body = operation["requestBody"]
    assert body["required"] is True
    assert body["content"]["application/json"]["schema"]["$ref"] == "#/components/schemas/ChatRequest"
    assert "question" in schemas["ChatRequest"]["required"]
    question = schemas["ChatRequest"]["properties"]["question"]
    assert (question["type"], question["minLength"], question["maxLength"]) == ("string", 1, 2000)

    expected = {
        "200": "ChatResponse",
        "422": "HTTPValidationError",
        "502": "ModelErrorResponse",
        "503": "ModelErrorResponse",
        "504": "ModelErrorResponse",
    }
    responses = operation["responses"]
    assert expected.keys() <= responses.keys()
    for status, name in expected.items():
        schema = responses[status]["content"]["application/json"]["schema"]
        assert schema["$ref"] == f"#/components/schemas/{name}"
        assert name in schemas

    assert {"answer", "model", "finish_reason"} <= set(schemas["ChatResponse"]["required"])
    usage = schemas["ChatResponse"]["properties"]["usage"]["anyOf"]
    assert {"type": "null"} in usage
    assert {"$ref": "#/components/schemas/TokenUsage"} in usage
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        assert key in schemas["TokenUsage"]["required"]
        assert schemas["TokenUsage"]["properties"][key]["minimum"] == 0


@pytest.mark.parametrize(
    ("status", "error"),
    [(502, ModelInvalidResponseError), (503, ModelRateLimitError), (504, ModelTimeoutError)],
)
def test_error_body_matches_documented_schema(status: int, error: type[ModelError]) -> None:
    with TestClient(app) as client, patch("agent_studio.main.generate_reply", side_effect=error()):
        response = client.post("/api/chat", json={"question": "你好"})
    assert response.status_code == status
    document = app.openapi()
    schemas = document["components"]["schemas"]
    responses = document["paths"]["/api/chat"]["post"]["responses"]
    ref = responses[str(status)]["content"]["application/json"]["schema"]["$ref"]
    envelope = schemas[ref.rsplit("/", 1)[-1]]
    assert envelope["required"] == ["detail"]
    detail_ref = envelope["properties"]["detail"]["$ref"]
    detail = schemas[detail_ref.rsplit("/", 1)[-1]]
    assert set(detail["required"]) == set(response.json()["detail"]) == {"code", "message"}
    for key, value in response.json()["detail"].items():
        assert detail["properties"][key]["type"] == "string"
        assert isinstance(value, str) and value
