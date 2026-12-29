from pathlib import Path

import yaml
from pydantic import ValidationError

from agent_studio.skills.schemas import (
    ParsedSkill,
    SkillHeader,
)


class _SkillLoader(yaml.SafeLoader):
    # 技能元数据只需要简单字段，拒绝别名和递归展开。
    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError("不支持 YAML 别名")
        return super().compose_node(parent, index)

    # 仅对技能头部拒绝重复字段，避免同名版本号被后一个值覆盖。
    def construct_mapping(self, node, deep=False):
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise ValueError("技能的 YAML 头部存在重复字段")
        return mapping


# 只解析技能入口，引用资料由导入阶段单独收集。
def parse_skill(directory: Path) -> ParsedSkill:
    file_path = directory / "SKILL.md"
    if directory.is_symlink() or directory.is_junction() or file_path.is_symlink():
        raise ValueError("技能目录和入口文件不能使用链接")
    if not file_path.is_file():
        raise ValueError(f"技能文件不存在或不是普通文件：{file_path}")

    try:
        markdown = file_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"无法读取技能文件：{file_path}") from exc

    data, instructions = split_skill(markdown)
    try:
        header = SkillHeader.model_validate(data)
    except ValidationError as exc:
        raise ValueError(f"技能文件的 YAML 头部字段无效：{exc}") from exc

    # 保证同一技能在目录发现和版本导入时使用相同的名称。
    if header.name != directory.name:
        raise ValueError(
            f"技能名称 {header.name!r} 与目录名称 {directory.name!r} 不一致"
        )

    try:
        return ParsedSkill(
            name=header.name,
            description=header.description,
            metadata=header.metadata,
            instructions=instructions,
        )
    except ValidationError as exc:
        raise ValueError(f"技能正文或字段无效：{exc}") from exc


# 本地目录与浏览器上传共用同一套 YAML 分隔和解码规则。
def split_skill(markdown: str) -> tuple[dict, str]:
    lines = markdown.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        raise ValueError("技能文件必须以独立的 --- 行开始 YAML 头部")

    # 只取首个独立的结束标记，正文中后续的 Markdown 分隔线原样保留。
    closing_index = next(
        (
            index
            for index, line in enumerate(lines[1:], start=1)
            if line.rstrip("\r\n") == "---"
        ),
        None,
    )
    if closing_index is None:
        raise ValueError("技能文件缺少 YAML 头部结束标记 ---")

    yaml_text = "".join(lines[1:closing_index])
    instructions = "".join(lines[closing_index + 1:]).strip("\r\n")

    if len(yaml_text) > 16384:
        raise ValueError("SKILL.md 的 YAML 头部超过 16,384 字符")
    try:
        data = yaml.load(yaml_text, Loader=_SkillLoader)
    except (yaml.YAMLError, RecursionError, OverflowError, ValueError) as exc:
        raise ValueError("技能文件的 YAML 头部格式错误") from exc

    if not isinstance(data, dict):
        raise ValueError("SKILL.md 的 YAML 头部需要 name 和 description")
    return data, instructions
