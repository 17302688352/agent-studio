"""上传只生成预览，文件名从不用于访问服务器目录。"""
from io import BytesIO
from pathlib import PurePosixPath
import re
import stat
import unicodedata
import zipfile
import zlib

from pydantic import ValidationError

from agent_studio.skills.drafts import validate_publication
from agent_studio.skills.parser import split_skill
from agent_studio.skills.resources import validate_resource_path
from agent_studio.skills.schemas import SkillDraftContent, SkillDraftCreate

MAX_UPLOAD = 2 * 1024 * 1024
MAX_FILE = 256 * 1024
MAX_TOTAL = 2 * 1024 * 1024
MAX_RESOURCES = 50


class UploadTooLarge(ValueError):
    pass


def decode_text(path: str, raw: bytes) -> str:
    if len(raw) > MAX_FILE:
        raise UploadTooLarge(f"{path} 超过单文件上限 256 KiB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path} 需要使用 UTF-8 编码") from exc
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text):
        raise ValueError(f"{path} 包含二进制内容或无效控制字符")
    return text.replace("\r\n", "\n").replace("\r", "\n")


# 校验原始条目，拒绝跨平台路径歧义、链接、加密文件和不支持的压缩算法。
def check_entry(item: zipfile.ZipInfo) -> str:
    path = item.orig_filename.removesuffix("/")
    if (not path or len(path) > 320 or item.orig_filename != item.filename
            or re.search(r'[\\:*?"<>|\x00-\x1f]', path)
            or any(p in ("", ".", "..") or p.endswith((" ", ".")) for p in path.split("/"))):
        raise ValueError(f"ZIP 路径无效：{path[:256]}")
    kind = stat.S_IFMT(item.external_attr >> 16)
    if kind not in (0, stat.S_IFDIR if item.is_dir() else stat.S_IFREG) or item.external_attr & 0x400:
        raise ValueError(f"不接受链接或特殊文件：{path}")
    if item.flag_bits & 1 or item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ValueError(f"请使用未加密的普通 ZIP：{path}")
    if item.file_size > MAX_FILE or (item.is_dir() and item.file_size):
        raise UploadTooLarge(f"{path} 的大小不符合要求，单文件上限 256 KiB")
    return path


# 先检查整份目录，再按上限读取。仅接受根目录或单层外包装目录中的一个入口。
def read_archive(raw: bytes) -> dict[str, str]:
    with zipfile.ZipFile(BytesIO(raw)) as archive:
        entries = archive.infolist()
        if len(entries) > 100:
            raise UploadTooLarge("ZIP 最多包含 100 个文件和目录条目")
        seen: set[str] = set()
        files: dict[str, zipfile.ZipInfo] = {}
        for item in entries:
            path = check_entry(item)
            key = unicodedata.normalize("NFC", path).casefold()
            if key in seen:
                raise ValueError(f"ZIP 中存在重复路径：{path}")
            seen.add(key)
            if not item.is_dir():
                files[path] = item
        roots = [p for p in files if PurePosixPath(p).name == "SKILL.md"]
        if len(roots) != 1 or roots[0].count("/") > 1:
            raise ValueError("请在 ZIP 根目录或单个顶层文件夹中放入唯一的 SKILL.md")
        prefix = roots[0].removesuffix("SKILL.md")
        if len(files) > MAX_RESOURCES + 1:
            raise UploadTooLarge("最多上传 50 份引用资料")
        if sum(item.file_size for item in files.values()) > MAX_TOTAL:
            raise UploadTooLarge("ZIP 解压后总大小不能超过 2 MiB")

        result = {}
        remaining = MAX_TOTAL
        for path, item in files.items():
            if not path.startswith(prefix):
                raise ValueError(f"文件必须和 SKILL.md 在同一技能包内：{path}")
            relative = path.removeprefix(prefix)
            if relative != "SKILL.md":
                validate_resource_path(relative)
            with archive.open(item) as source:
                data = source.read(min(MAX_FILE, remaining) + 1)
            if len(data) > remaining:
                raise UploadTooLarge("ZIP 解压后总大小不能超过 2 MiB")
            if len(data) != item.file_size:
                raise ValueError(f"文件长度与目录不符：{path}")
            remaining -= len(data)
            result[relative] = decode_text(relative, data)
        return result


def preview_resource(filename: str, raw: bytes) -> str:
    if "/" in filename:
        raise ValueError("单独添加资料时请只提供文件名")
    validate_resource_path("references/" + filename)
    body = decode_text(filename, raw)
    if len(body) > 100_000:
        raise UploadTooLarge(f"{filename} 超过资料上限 100,000 字符")
    return body


# 外部包缺少版本时从 1.0.0 起草。工具依赖只是声明，预览和创建草稿都不授权。
def preview_skill(filename: str, raw: bytes) -> SkillDraftCreate:
    if filename == "SKILL.md":
        files = {"SKILL.md": decode_text(filename, raw)}
    elif filename.lower().endswith(".zip"):
        try:
            files = read_archive(raw)
        except (zipfile.BadZipFile, EOFError, zlib.error, NotImplementedError, UnicodeError, OSError) as exc:
            raise ValueError("无法读取 ZIP，请检查压缩格式和文件完整性") from exc
    else:
        raise ValueError("请选择 SKILL.md 或 ZIP 技能包")

    data, instructions = split_skill(files.pop("SKILL.md"))
    metadata = data.pop("metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("SKILL.md 的 metadata 应为一组键值对")
    for field in ("version", "required_tools", "optional_tools"):
        if field in metadata:
            if field in data:
                raise ValueError(f"SKILL.md 重复声明了 {field}")
            data[field] = metadata[field]
    extra = set(data) - {"name", "description", "version", "required_tools", "optional_tools"}
    if extra:
        raise ValueError(f"SKILL.md 头部不支持字段 {str(next(iter(extra)))[:80]}，请核对后重新上传")
    try:
        draft = SkillDraftCreate(origin="upload", name=data.get("name"), content=SkillDraftContent(
            version=data.get("version", "1.0.0"), description=data.get("description"),
            instructions=instructions, resources=files, required_tools=data.get("required_tools", []),
            optional_tools=data.get("optional_tools", []),
        ))
    except ValidationError as exc:
        field = ".".join(str(part) for part in exc.errors()[0]["loc"])
        raise ValueError(f"技能包字段 {field} 缺失、格式错误或超过长度限制") from exc
    package, policy = validate_publication(draft.name, draft.content)
    draft.content.description = package.description
    draft.content.version = package.metadata.version
    draft.content.required_tools = policy.required_tools
    draft.content.optional_tools = policy.optional_tools
    return draft
