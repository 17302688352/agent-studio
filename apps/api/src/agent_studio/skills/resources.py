import re
from pathlib import Path

from agent_studio.skills.parser import parse_skill
from agent_studio.skills.schemas import SkillPackage

MARKDOWN_LINK_PATTERN = re.compile(r"\[[^\[\]\n]*\]\(([^)\n]*)\)")


# 资料用完整的相对路径作为 JSONB 键。压缩包、在线编辑和单独上传遵守同一条规则。
def validate_resource_path(path: str) -> None:
    if any(char.isspace() for char in path):
        raise ValueError(f"请将资料路径中的空白改为短横线：{path[:256]}")
    if (not path.startswith("references/") or not path.lower().endswith(".md")
            or len(path) > 256 or path.split("/")[-1].lower() == ".md"
            or any(part in {"", ".", ".."} or part.endswith((".", " ")) for part in path.split("/"))
            or re.search(r'[\\:*?"<>|#%()\[\]\x00-\x1f]', path)):
        raise ValueError(f"请使用 references/ 下的 Markdown 相对路径：{path[:256]}")


def validate_manifest(instructions: str, resources: dict[str, str]) -> None:
    seen = set()
    for path in resources:
        validate_resource_path(path)
        key = path.casefold()
        if key in seen:
            raise ValueError(f"资料文件名重复：{path}")
        seen.add(key)
    validate_resource_references(instructions, resources)
    for path, body in resources.items():
        try:
            validate_resource_references(body, resources)
        except ValueError as exc:
            raise ValueError(f"{path} 中的引用无效。{exc}") from exc


# 导入时只从技能包的 references 目录收集 Markdown，键相对于技能根目录。
def load_resources(directory: Path) -> dict[str, str]:
    if directory.is_symlink() or directory.is_junction():
        raise ValueError(f"技能根目录不能是符号链接或目录联接：{directory}")

    try:
        root = directory.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"技能根目录无法访问：{directory}") from exc
    if not root.is_dir():
        raise ValueError(f"技能根目录不是目录：{directory}")

    references = root / "references"
    if references.is_symlink() or references.is_junction():
        raise ValueError(f"references 目录不能是符号链接或目录联接：{references}")
    if not references.exists():
        return {}
    if not references.is_dir():
        raise ValueError(f"references 路径不是目录：{references}")

    try:
        references_root = references.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"references 目录无法访问：{references}") from exc

    resources: dict[str, str] = {}

    # 下钻前拒绝链接，读取前再用真实路径确认资源仍在清单目录内。
    def scan(current: Path) -> None:
        try:
            for entry in current.iterdir():
                if entry.is_symlink() or entry.is_junction():
                    raise ValueError(f"资源不能是符号链接或目录联接：{entry}")

                try:
                    resolved = entry.resolve(strict=True)
                except OSError as exc:
                    raise ValueError(f"资源路径无法访问：{entry}") from exc
                if not resolved.is_relative_to(references_root):
                    raise ValueError(f"资源路径超出 references 目录：{entry}")

                if entry.is_dir():
                    scan(entry)
                    continue
                if not entry.is_file() or entry.suffix.lower() != ".md":
                    raise ValueError(f"只允许 Markdown 普通文件：{entry}")

                resource_key = entry.relative_to(root).as_posix()
                try:
                    resources[resource_key] = entry.read_text(encoding="utf-8-sig")
                except (OSError, UnicodeError) as exc:
                    raise ValueError(f"无法读取资源文件：{entry}") from exc
        except OSError as exc:
            raise ValueError(f"无法扫描资源目录：{current}") from exc

    scan(references)
    return resources


# 正文中的本地行内链接必须命中已有资源键，不能用链接拼接新的磁盘路径。
def validate_resource_references(
    instructions: str,
    resources: dict[str, str],
) -> None:
    links = MARKDOWN_LINK_PATTERN.findall(instructions)
    for raw_link in links:
        link = raw_link.strip()
        if link.startswith(("http://", "https://")) or link.startswith("#"):
            continue
        link = link.partition("#")[0]
        if not link.startswith("references/"):
            raise ValueError(f"本地资源链接必须使用 references/ 开头的相对路径：{link}")
        if "\\" in link or any(part in ("", ".", "..") for part in link.split("/")):
            raise ValueError(f"本地资源链接路径不合法：{link}")
        if link not in resources:
            raise ValueError(f"资源清单中不存在该文件：{link}")


# 先核对入口正文与资源引用，再生成同一版本的完整快照。
def load_skill_package(directory: Path) -> SkillPackage:
    parsed_skill = parse_skill(directory)
    resources = load_resources(directory)
    validate_resource_references(parsed_skill.instructions, resources)
    return SkillPackage(**parsed_skill.model_dump(), resources=resources)
