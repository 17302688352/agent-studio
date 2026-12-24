import re
from datetime import UTC, datetime
from typing import Literal

import httpx2
from pydantic import BaseModel, ConfigDict, Field

type PackageName = Literal["vue", "vite"]
VERSION_PATTERN = r"^[0-9]+\.[0-9]+\.[0-9]+$"

REPOSITORIES: dict[PackageName, str] = {
    "vue": "vuejs/core",
    "vite": "vitejs/vite",
}


class NpmLatestArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    package: PackageName


class GithubReleaseArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    package: PackageName
    version: str = Field(pattern=VERSION_PATTERN)


# 核对 npm 包名和稳定版本号，供下一次工具调用按版本查询。
async def get_npm_latest(
    args: NpmLatestArgs,
) -> dict[str, str]:
    url = f"https://registry.npmjs.org/{args.package}/latest"
    async with httpx2.AsyncClient(timeout=10.0) as client:
        response = await client.get(url)
    response.raise_for_status()
    data = response.json()

    if data.get("name") != args.package:
        raise ValueError(
            f"npm registry returned package {data.get('name')!r}; "
            f"expected {args.package!r}"
        )

    version = data.get("version")
    if not isinstance(version, str) or not re.fullmatch(VERSION_PATTERN, version):
        raise ValueError("npm registry response did not contain a valid version")

    return {
        "package": args.package,
        "version": version,
        "source": url,
        "queried_at": datetime.now(UTC).isoformat(),
    }


# 核对精确发布标签，只向模型返回该版本的少量变更和可追溯的出处。
async def get_github_release(
    args: GithubReleaseArgs,
) -> dict[str, object]:
    repository = REPOSITORIES[args.package]

    tag = f"v{args.version}"

    url = (
        f"https://api.github.com/repos/"
        f"{repository}/releases/tags/{tag}"
    )

    async with httpx2.AsyncClient(
        timeout=10.0,
        headers={
            "User-Agent": "agent-studio",
            "Accept": "application/vnd.github+json",
        },
    ) as client:
        response = await client.get(url)
        response.raise_for_status()
        data = response.json()

        # 确认 GitHub 返回的发布标签与目标版本一致
        actual_tag = data.get("tag_name")
        if actual_tag != tag:
            raise ValueError(
                f"GitHub release tag mismatch: requested {tag!r}, got {actual_tag!r}"
            )

        # Vue 的 Release 只指向更新日志，固定到同一个 tag 以免混入其他版本。
        if args.package == "vue":
            source = (
                f"https://raw.githubusercontent.com/"
                f"{repository}/{tag}/CHANGELOG.md"
            )
            changelog_response = await client.get(source)
            changelog_response.raise_for_status()
            body = extract_version_section(changelog_response.text, args.version)
        else:
            source = data["html_url"]
            body = data.get("body") or ""

    changes = []
    for line in body.splitlines():
        if line.startswith(("* ", "- ")) and (entry := line[2:].strip()):
            changes.append(entry[:300])
            if len(changes) == 5:
                break

    return {
        "package": args.package,
        "version": args.version,
        "tag": actual_tag,
        "release_url": data["html_url"],
        "published_at": data.get("published_at"),
        "source": source,
        "changes": changes,
        "queried_at": datetime.now(UTC).isoformat(),
    }


# 保留目标版本下的分类小标题，遇到下一版本就停止，缺失时返回空串。
def extract_version_section(
    markdown: str,
    version: str,
) -> str:
    lines: list[str] = []
    collecting = False

    for line in markdown.splitlines():
        if collecting and line.startswith(("# ", "## ")):
            break

        if line.startswith(f"## [{version}]"):
            collecting = True
            continue

        if collecting:
            lines.append(line)

    return "\n".join(lines).strip()
