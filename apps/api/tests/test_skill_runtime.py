from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from agent_studio.skills.runtime import (
    SkillCatalogEntry,
    SkillRuntime,
    parse_skill_command,
    plan_skill_activations,
)
from agent_studio.tools.registry import ToolExecutionError, ToolRegistry


def test_command_preserves_question_and_ignores_inline_examples():
    body = "核对升级\n版本  3.5.0"
    assert parse_skill_command(f"/skill review {body}") == ("review", body)
    text = "请解释 /skill review"
    assert parse_skill_command(text) == (None, text)
    with pytest.raises(ToolExecutionError) as exc:
        parse_skill_command("/skill review   ")
    assert exc.value.code == "SKILL_COMMAND_INVALID"


def test_explicit_precedes_preload_and_deduplicates_versions():
    catalog = {
        name: SkillCatalogEntry(uuid4(), name, "1.0.0", name, name != "other")
        for name in ("review", "summary", "other")
    }
    plans = plan_skill_activations(catalog, "summary")
    assert [(p.entry.name, p.reason) for p in plans] == [
        ("summary", "explicit"),
        ("review", "preload"),
    ]
    with pytest.raises(ToolExecutionError) as exc:
        plan_skill_activations({}, "summary")
    assert exc.value.code == "SKILL_UNAVAILABLE"


# 未绑定、未激活和非法参数都应在获取数据库连接前失败。
@pytest.mark.anyio
@pytest.mark.parametrize(
    "tool, arguments, code",
    [
        ("read_skill", '{"name":"unbound"}', "TOOL_FORBIDDEN"),
        ("read_skill_resource", '{"name":"review","path":"references/a.md"}', "TOOL_FORBIDDEN"),
        ("read_skill_resource", r'{"name":"review","path":"references/a\u0000.md"}', "TOOL_INVALID_ARGUMENTS"),
    ],
)
async def test_rejected_reads_have_no_data(tool, arguments, code):
    entry = SkillCatalogEntry(uuid4(), "review", "1.0.0", "Review", False)
    runtime = SkillRuntime(session_factory=async_sessionmaker(), catalog={"review": entry})
    registry = ToolRegistry()
    runtime.register_tools(registry)
    result = await registry.execute(tool, arguments)
    assert result["ok"] is False and "data" not in result
    assert result["error"]["code"] == code
