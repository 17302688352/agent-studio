"""清洗技术文档的 Markdown 子集，保留原始行号与清洗后字符坐标。"""

import re
from dataclasses import dataclass

_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+)$")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
_COMMENTS = re.compile(r"(?P<code>`+[^`]+?`+)|<!--.*?(?:-->|$)")
_INLINE = re.compile(
    r"(?P<code>`+[^`]+?`+)|"
    r"\[(?P<label>(?:[^\[\]]|\[[^\]]*\])+)\]\((?:[^()]|\([^()]*\))*\)"
)
_LAYOUT = re.compile(
    r"^(!\[.*?\]\(.*\)|<YouTubeVideo\b.*?/>|</?details>|"
    r"<summary>Click to expand example</summary>|-{3,}|\*{3,}|_{3,})$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Line:
    number: int
    start: int
    end: int
    path: tuple[str, ...]
    heading: bool
    fence: int | None


@dataclass(frozen=True)
class Markdown:
    text: str
    lines: tuple[Line, ...]


# 只移除文首成对的 YAML 块；正文分隔线不会吞掉后续章节。
def _front_matter(lines: list[str]) -> int:
    if lines and lines[0].strip() == "---":
        for n, value in enumerate(lines[1:], 2):
            if value.strip() in {"---", "..."}:
                return n
    return 0


# 链接留下可读标签，反引号内的路径、参数与示例原样保留。
def _inline(value: str) -> str:
    return _INLINE.sub(lambda m: m["code"] or m["label"], value)


def clean_markdown(source: str) -> Markdown:
    raw = re.split(r"\r\n?|\n", source.removeprefix("\ufeff"))
    skip = _front_matter(raw)
    parts: list[str] = []
    lines: list[Line] = []
    headings: dict[int, str] = {}
    fence = ""
    block = None
    comment = False
    offset = 0

    for number, value in enumerate(raw[skip:], skip + 1):
        heading = False
        if not fence:
            if comment:
                _, close, value = value.partition("-->")
                comment = not close
                if comment:
                    continue
            opening = _FENCE.match(value)
            if opening:
                fence, block = opening[1], number
            else:
                # 行内代码可能在讲解 HTML 注释本身，不能吞掉其后的正文。
                if "<!--" in value:
                    matches = list(_COMMENTS.finditer(value))
                    comment = any(not m["code"] and not m[0].endswith("-->") for m in matches)
                    value = _COMMENTS.sub(lambda m: m["code"] or "", value)
                value = value.rstrip()
                if not value or _LAYOUT.fullmatch(value.strip()):
                    continue
                # VitePress 容器去掉控制符，保留提示类型和标题。
                if value.lstrip().startswith(":::"):
                    value = value.lstrip()[3:].strip()
                    if not value:
                        continue
                value = _inline(value)
                match = _HEADING.match(value)
                if match:
                    heading = True
                    level = len(match[1])
                    title = re.sub(r"\s+#+$", "", match[2]).strip()
                    headings = {k: v for k, v in headings.items() if k < level}
                    headings[level] = title
                    value = title

        # 代码围栏内也保留空行和缩进。空行不产生可计分的证据。
        parts.append(value)
        if value.strip():
            lines.append(
                Line(number, offset, offset + len(value), tuple(headings.values()), heading, block)
            )
        offset += len(value) + 1
        if fence and number != block:
            marker = value.strip()
            if len(marker) >= len(fence) and not marker.strip(fence[0]):
                fence, block = "", None

    return Markdown("\n".join(parts), tuple(lines))
