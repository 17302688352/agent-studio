"""外部文件的安全边界，使用真实 ZIP 归档，无网络与数据库依赖。"""
from io import BytesIO
import stat
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

from agent_studio.skills.uploads import (
    MAX_FILE, UploadTooLarge, preview_resource, preview_skill,
)

ENTRY = "---\nname: weekly-brief\ndescription: 整理周报\n---\n# 进展"


def archive(files):
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as package:
        for path, body in files:
            package.writestr(path, body)
    return buffer.getvalue()


def test_single_and_wrapped_archive():
    single = preview_skill("SKILL.md", b"\xef\xbb\xbf" + ENTRY.encode())
    assert single.content.version == "1.0.0"
    assert not single.content.required_tools
    doc = ENTRY.replace("---\n#", "metadata:\n  version: 2.3.0\n  required_tools: [list_branches]\n---\n#")
    doc += "\n[格式](references/guide/report.md)"
    package = archive([("weekly/SKILL.md", doc), ("weekly/references/guide/report.md", "  示例\n")])
    draft = preview_skill("weekly.zip", package)
    assert draft.content.version == "2.3.0"
    assert draft.content.resources == {"references/guide/report.md": "  示例\n"}
    assert draft.content.required_tools == ["list_branches"]


@pytest.mark.parametrize("path", [
    "../SKILL.md", "/tmp/data.md", "C:/x.md", "references/../a.md",
    "references//a.md", "references\\a.md", "references/a.md:stream",
    "references/a.py", "references/nested.zip", "outside.md", "other/SKILL.md",
])
def test_reject_invalid_entries(path):
    data = archive([("SKILL.md", ENTRY), (path, "data")])
    # Windows 的 ZIP 写入器会转成正斜杠。恢复测试所需的原始条目名和目录记录。
    if "\\" in path:
        data = data.replace(path.replace("\\", "/").encode(), path.encode())
    with pytest.raises(ValueError):
        preview_skill("bad.zip", data)


def test_links_and_collisions():
    link = ZipInfo("references/link.md")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    for files in [[(link, "other.md")], [("references/A.md", "1"), ("references/a.md", "2")]]:
        with pytest.raises(ValueError):
            preview_skill("bad.zip", archive([("SKILL.md", ENTRY), *files]))


def test_limits_and_broken_contents():
    for data in (b"not a zip", archive([("SKILL.md", ENTRY)])[:-14],
                 archive([("SKILL.md", ENTRY), ("references/n.md", b"\xff")])):
        with pytest.raises(ValueError):
            preview_skill("bad.zip", data)
    for count, size in [(51, 3), (1, MAX_FILE + 1), (9, MAX_FILE)]:
        data = archive([("SKILL.md", ENTRY)] + [(f"references/{n}.md", "a" * size) for n in range(count)])
        with pytest.raises(UploadTooLarge):
            preview_skill("big.zip", data)


def test_bad_references_and_headers():
    for text in [ENTRY + "\n[无](references/none.md)", ENTRY.replace("name:", "name: test\nname:"),
                 ENTRY.replace("整理周报", "&a [*a]"), ENTRY + "\x00"]:
        with pytest.raises(ValueError):
            preview_skill("SKILL.md", text.encode())
    with pytest.raises(ValueError, match="missing.md"):
        preview_skill("bad.zip", archive([("SKILL.md", ENTRY), ("references/n.md", "[x](references/missing.md)")]))
    with pytest.raises(ValueError):
        preview_resource("../n.md", b"test")
