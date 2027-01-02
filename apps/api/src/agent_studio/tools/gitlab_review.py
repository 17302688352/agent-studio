"""GitLab 的只读 MR 适配器。游标、版本和完整性由服务端管理。"""

import json
import re
from collections.abc import Awaitable, Callable, Mapping
from typing import Literal
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel, ConfigDict, Field

from agent_studio.tools.registry import ToolExecutionError

PAGE_SIZE = 4
MAX_PAGES = 20
MAX_CHARS = 48_000

type Call = Callable[[str], Awaitable[Mapping[str, object]]]


class MergeRequestArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    project_id: str = Field(
        max_length=250,
        pattern=r"^[\w.-]+(?:/[\w.-]+)+$",
        description="GitLab 项目路径，含命名空间，原始斜杠",
    )
    merge_request_iid: int = Field(gt=0)
    detail: Literal["stats", "full_patch"] = Field(
        description="只查状态、作者、文件数用 stats，代码审查用 full_patch"
    )


def _invalid():
    return ToolExecutionError(
        "MR_INVALID_RESPONSE", "GitLab 未返回可核对的 MR 版本或变更清单"
    )


# GitLab MCP 既返回 JSON 布尔值也返回字符串 'false'。
def _flag(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if value in ("true", "false"):
        return value == "true"
    raise _invalid()


def _identity(data, args):
    url, head = data.get("webUrl"), data.get("diffHeadSha")
    if (
        not isinstance(url, str)
        or not isinstance(head, str)
        or not re.fullmatch(r"[0-9a-f]{40,64}", head)
    ):
        raise _invalid()
    path = f"/{args.project_id}/-/merge_requests/{args.merge_request_iid}"
    if unquote(urlsplit(url).path) != path or str(data.get("iid")) != str(
        args.merge_request_iid
    ):
        raise _invalid()
    return url, head


# 对照统计行数，防止有 diff 字段但只拿到半个文件。纯重命名等无正文文件单列。
def _missing(node, diff, stats, remaining):
    if _flag(node.get("tooLarge")):
        return "too_large"
    if _flag(node.get("collapsed")):
        return "collapsed"
    if not isinstance(diff, str) or not diff.strip():
        return "no_patch"
    if len(diff) > remaining:
        return "budget"
    if stats is None:
        return "missing_stats"
    lines = diff.split("\n")
    if any(
        sum(line.startswith(mark) for line in lines) != stats[field]
        for mark, field in (("+", "additions"), ("-", "deletions"))
    ):
        return "line_count_mismatch"
    return None


# 统计与补丁必须属于同一 MR 和 SHA。漂移时丢弃整批，不把两版代码交给模型。
async def read_merge_request(args: MergeRequestArgs, call: Call) -> dict:
    params = {
        "project_id": args.project_id,
        "merge_request_iid": args.merge_request_iid,
        "include": ["diffs"],
    }
    stats = await call(json.dumps({**params, "detail": "stats"}))
    url, head = _identity(stats, args)
    summary = stats.get("diffStatsSummary")
    files = stats.get("diffStats")
    if (
        not isinstance(summary, dict)
        or not isinstance(files, list)
        or type(summary.get("fileCount")) is not int
    ):
        raise _invalid()
    if any(
        not isinstance(f, dict)
        or not isinstance(f.get("path"), str)
        or any(type(f.get(k)) is not int for k in ("additions", "deletions"))
        for f in files
    ):
        raise _invalid()
    expected = {f["path"]: f for f in files}
    if len(expected) != len(files):
        raise _invalid()
    overflow = _flag(stats.get("diffsOverflow"))
    result = {
        "url": url,
        "diffHeadSha": head,
        "state": stats.get("state"),
        "title": stats.get("title"),
        "summary": summary,
        "files": [
            {key: item[key] for key in ("path", "additions", "deletions")}
            for item in files
        ],
        "author": (stats.get("author") or {}).get("username")
        if isinstance(stats.get("author"), dict)
        else None,
        "overflow": overflow,
        "pages": 0,
        "complete": False,
    }
    if args.detail == "stats":
        return result

    patches, missing, seen, cursors = [], {}, set(), set()
    remaining = MAX_CHARS
    after = {}
    for page in range(1, MAX_PAGES + 1):
        data = await call(
            json.dumps(
                {**params, "detail": "full_patch", "diffs_first": PAGE_SIZE, **after}
            )
        )
        if _identity(data, args) != (url, head):
            raise ToolExecutionError(
                "MR_VERSION_CHANGED", "MR 版本已变化，请重新读取全部补丁"
            )
        overflow |= _flag(data.get("diffsOverflow"))
        diffs = data.get("diffs")
        if (
            not isinstance(diffs, dict)
            or not isinstance(diffs.get("nodes"), list)
            or not isinstance(diffs.get("pageInfo"), dict)
        ):
            raise _invalid()
        for node in diffs["nodes"]:
            if not isinstance(node, dict):
                raise _invalid()
            path = node.get("newPath") or node.get("oldPath")
            if not isinstance(path, str) or not path or path in seen:
                raise _invalid()
            seen.add(path)
            diff = node.get("diff")
            reason = _missing(node, diff, expected.get(path), remaining)
            if reason:
                missing[path] = reason
            else:
                patches.append({"path": path, "diff": diff})
                remaining -= len(diff)
        info = diffs["pageInfo"]
        more = _flag(info.get("hasNextPage"))
        if not more or remaining == 0:
            break
        cursor = info.get("endCursor")
        if (
            not isinstance(cursor, str)
            or not cursor
            or cursor in cursors
            or not diffs["nodes"]
        ):
            raise ToolExecutionError(
                "MR_INVALID_CURSOR", "GitLab 分页游标缺失或重复，已停止读取"
            )
        cursors.add(cursor)
        after = {"diffs_after": cursor}
    for path in sorted(expected.keys() - seen):
        missing[path] = "not_returned"
    result.update(
        pages=page,
        overflow=overflow,
        more=more,
        patches=patches,
        missing=missing,
        complete=not (missing or more or overflow)
        and len(patches) == summary["fileCount"],
    )
    return result
