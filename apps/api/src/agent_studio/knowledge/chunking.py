"""按 Unicode 字符切分。所有坐标使用左闭右开区间，原文行号从 1 起。"""

from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import groupby
from os.path import commonprefix
from typing import Literal

from agent_studio.knowledge.markdown import Line, Markdown


@dataclass(frozen=True)
class Chunk:
    ordinal: int
    content: str
    heading_path: tuple[str, ...]
    source_lines: tuple[tuple[int, int], ...]
    start: int
    end: int


# 只合并连续行，避免把图片、注释、空行等被清理的部分算入引用。
def _ranges(lines: tuple[Line, ...]) -> tuple[tuple[int, int], ...]:
    ranges: list[tuple[int, int]] = []
    for line in lines:
        if ranges and ranges[-1][1] == line.number:
            ranges[-1] = (ranges[-1][0], line.number + 1)
        else:
            ranges.append((line.number, line.number + 1))
    return tuple(ranges)


# 连续标题留给下一段正文，章与章之间不共享重叠文字。
def _sections(lines: tuple[Line, ...]) -> Iterator[tuple[Line, ...]]:
    start = 0
    for i, line in enumerate(lines):
        if i and line.heading and not lines[i - 1].heading:
            yield lines[start:i]
            start = i
    yield lines[start:]


# 优先在整行末尾切分，能装下的代码块整体保留，超长代码块退回逐行切分。
def _boundaries(lines: tuple[Line, ...], size: int) -> tuple[list[int], dict[int, int]]:
    ends = []
    fences = {}
    for fence, group in groupby(lines, key=lambda line: line.fence):
        block = list(group)
        if fence is not None and block[-1].end - block[0].start <= size:
            ends.append(block[-1].end)
            fences[block[-1].end] = block[0].start
        else:
            ends.extend(line.end for line in block)
    return ends, fences


def _heading_windows(doc: Markdown, size: int, overlap: int) -> Iterator[tuple[int, int]]:
    for section in _sections(doc.lines):
        ends, fences = _boundaries(section, size)
        first = section[0].start
        covered = first
        while covered < ends[-1]:
            next_end = ends[bisect_right(ends, covered)]
            start = max(first, covered - overlap)
            if next_end - covered <= size or next_end in fences:
                # 必须容纳下一行或下一块代码。必要时缩小重叠，保证每轮有新内容。
                start = max(start, next_end - size)
            # 不把完整代码块的尾巴重复到下一段。英文重叠起点尽量对齐单词。
            right = ends[bisect_right(ends, start)]
            if right in fences and start > fences[right]:
                start = right
            if (
                start > first
                and start < covered
                and doc.text[start - 1].isascii()
                and doc.text[start - 1].isalnum()
            ):
                space = doc.text.find(" ", start, min(start + 16, covered, right))
                if space != -1:
                    start = space + 1
            while start < ends[-1] and doc.text[start] == "\n":
                start += 1
            stop = bisect_right(ends, start + size)
            end = ends[stop - 1] if stop else covered
            # 标题后紧跟超长段落时，把段首放进来，避免单独输出一个标题。
            short = (
                end - start < size // 2
                and stop < len(ends)
                and ends[stop] not in fences
                and ends[stop] - end > size
            )
            if end <= covered or short:
                # 单行也超长时优先按单词分隔符截断，长 URL、中文等按字符兜底。
                end = start + size
                space = doc.text.rfind(" ", max(covered + 1, end - size // 4), end)
                if space > covered:
                    end = space
            yield start, end
            covered = end


def _fixed_windows(length: int, size: int, overlap: int) -> Iterator[tuple[int, int]]:
    for start in range(0, length, size - overlap):
        end = min(start + size, length)
        yield start, end
        if end == length:
            break


# 两种策略使用同一份清洗结果。跨章节的定长块只标共同祖先，避免错挂标题。
def split_markdown(
    doc: Markdown, *, strategy: Literal["fixed", "heading"], chunk_size: int, chunk_overlap: int
) -> list[Chunk]:
    if not 0 <= chunk_overlap < chunk_size:
        raise ValueError("重叠长度必须非负且小于片段大小")
    if strategy not in {"fixed", "heading"}:
        raise ValueError("未知切分策略")
    if not doc.lines:
        return []
    windows = (
        _fixed_windows(len(doc.text), chunk_size, chunk_overlap)
        if strategy == "fixed"
        else _heading_windows(doc, chunk_size, chunk_overlap)
    )
    chunks: list[Chunk] = []
    first = 0
    for start, end in windows:
        while first < len(doc.lines) and doc.lines[first].end <= start:
            first += 1
        last = first
        while last < len(doc.lines) and doc.lines[last].start < end:
            last += 1
        lines = doc.lines[first:last]
        content = doc.text[start:end]
        if not lines or not content.strip():
            continue
        path = lines[-1].path if strategy == "heading" else commonprefix([line.path for line in lines])
        chunks.append(Chunk(len(chunks), content, path, _ranges(lines), start, end))
    return chunks
