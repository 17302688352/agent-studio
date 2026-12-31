"""按固定 Git 提交获取审查资料。只读文本，不执行上游代码或构建脚本。"""

import argparse
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx2

API = Path(__file__).resolve().parents[1]
BOOKS = ("google", "frontend", "backend")
ROOT = API / ".data" / "rag" / "review"
INCLUDE = re.compile(r"\{\* (?:\.\./)+(docs_src/[\w/.-]+\.py)(.*?)\*\}")


def manifest(book: str) -> dict:
    data = json.loads((API / "corpora" / "review" / f"{book}.json").read_bytes())
    ids = [d["id"] for d in data["documents"]]
    if not ids or len(ids) != len(set(ids)):
        raise ValueError("审查文档 ID 不能为空或重复")
    return data


# 清单内每个正文、示例和许可证都校验原始字节，离线校验不访问网络。
def read_files(book: dict, *, sync: bool = False) -> dict[tuple[str, str], list[str]]:
    repos = book["repositories"]
    files = [(d["origin"], d) for d in book["documents"]]
    files.extend((name, f) for name, meta in repos.items() for f in meta["files"])

    def read(pair: tuple[str, dict]) -> tuple[tuple[str, str], list[str]]:
        name, item = pair
        meta = repos[name]
        commit, path = meta["snapshot"], item["path"]
        if not re.fullmatch(r"[a-f0-9]{40}", commit) or not re.fullmatch(r"[a-z-]+", name):
            raise ValueError("来源或快照格式不正确")
        local = ROOT / "raw" / name / commit / path
        if not local.resolve().is_relative_to(ROOT.resolve() / "raw" / name / commit):
            raise ValueError("来源路径越界")
        data = local.read_bytes() if local.is_file() else b""
        if sync and hashlib.sha256(data).hexdigest() != item["sha256"]:
            response = client.get(f"https://raw.githubusercontent.com/{meta['repo']}/{commit}/{path}")
            response.raise_for_status()
            data = response.content
            if hashlib.sha256(data).hexdigest() != item["sha256"]:
                raise ValueError(f"{path} 下载摘要错误")
            local.parent.mkdir(parents=True, exist_ok=True)
            temp = local.with_suffix(".part")
            temp.write_bytes(data)
            temp.replace(local)
        lines = data.decode("utf-8").splitlines()
        if hashlib.sha256(data).hexdigest() != item["sha256"] or len(lines) != item["line_count"]:
            raise ValueError(f"{path} 缺失或损坏，请先 sync")
        return (name, path), lines

    with httpx2.Client(timeout=30) as client, ThreadPoolExecutor(max_workers=5) as pool:
        return dict(pool.map(read, files))


# 对这批 CPython / SQLAlchemy 文档只转换标题、角色引用和指令，保留代码缩进。
def rst_line(lines: list[str], i: int) -> str:
    line = lines[i]
    if line.startswith(".. NOTE:") or (i and lines[i - 1].startswith(".. NOTE:") and line.startswith(" ")):
        return ""
    line = re.sub(r"\{(?:execsql|stop)\}", "", line)
    marker = r"[=~^#*_-]{3,}"
    if re.fullmatch(marker, line) or re.match(r"^\s*\.\. (?:_|[|]|auto|currentmodule|include::|contents::)", line):
        return ""
    if re.fullmatch(r"\s*:(?:members|inherited-members|local|depth|noindex):.*", line):
        return ""
    line = re.sub(r":(?:\w+:)?\w+:`[!~]?([^`]+)`", r"`\1`", line)
    if line and i + 1 < len(lines) and re.fullmatch(marker, lines[i + 1]):
        return ("## " if lines[i + 1][0] == "=" else "### ") + line
    directive = re.match(r"^\s*\.\. ([\w-]+)::\s*(.*)", line)
    if directive:
        kind, body = directive.groups()
        if kind in {"sourcecode", "code-block"}:
            return ""
        if kind in {"function", "method", "class", "exception", "awaitablefunction", "attribute"}:
            return f"#### {kind} {body}"
        return f"{kind} — {body}".rstrip(" —")
    return line.removesuffix(":") if line.endswith("::") else line


# 位置表逐行映射整理稿和上游原文件。FastAPI 的 ln 控制摘录范围，hl 只表示高亮。
def render(doc: dict, files: dict) -> tuple[str, list[tuple[str, int]]]:
    name, path = doc["origin"], doc["path"]
    lines = files[name, path]
    output, locations = [], []
    fence = ""
    skip_until = ""
    rule = path.rsplit("/", 1)[-1].split(".")[0]
    for i, line in enumerate(lines):
        origin = (path, i + 1)
        if skip_until:
            if line.strip() == skip_until:
                skip_until = ""
            line = ""
        elif name in ("python", "sqlalchemy"):
            line = rst_line(lines, i)
        elif fence:
            if re.fullmatch(rf"{fence[0]}{{{len(fence)},}}\s*", line.lstrip()):
                fence = ""
            elif name == "fastapi":
                line = re.sub(r"</?span\b[^>]*>", "", line)
        elif match := re.match(r"^\s*(`{3,}|~{3,})", line):
            fence = match[1]
        elif name == "fastapi" and (match := INCLUDE.fullmatch(line.strip())):
            ref, options = match.groups()
            sample = files[name, ref]
            part = re.search(r"ln\[(\d+):(\d+)]", options)
            start, end = map(int, part.groups()) if part else (1, len(sample))
            if not 1 <= start <= end <= len(sample):
                raise ValueError(f"{ref} 摘录行号超出原文")
            output.extend(["```python", *sample[start - 1:end], "```"])
            locations.extend([origin, *((ref, n) for n in range(start, end + 1)), origin])
            continue
        elif name == "vue" and line.startswith(("<script setup>", "<style>")):
            skip_until = "</script>" if line.startswith("<script") else "</style>"
            line = ""
        elif name == "ts":
            if i == 0:
                line = "# " + doc["title"]
            elif i < 3 or line == ">" or line.startswith((
                "import Tab", "<Tabs", "</Tab", "> 🛑", "> See **https://typescript-eslint.io/rules/",
            )):
                line = ""
            elif line.startswith("<TabItem "):
                line = rule + " · " + re.search(r'value="([^"]+)"', line)[1]
            elif line in ("## Related To", "## Further Reading"):
                skip_until = "end-of-document"
                line = ""
        elif name == "eslint-vue":
            if line.startswith(("## :books:", "## :rocket:", "## :mag:")):
                skip_until = "end-of-document"
                line = ""
            elif line.startswith((
                "<eslint-code-block", "</eslint-code-block", "- :gear:", "  - `*.configs", '  - `"plugin:vue/',
            )):
                line = ""
            elif line.startswith("## :book:"):
                line = f"## vue/{rule} · 规则与示例"
            elif line.startswith("## :wrench: Options"):
                line = "" if "Nothing." in lines[i + 1:i + 4] else f"## vue/{rule} · 配置"
            elif line == "Nothing.":
                line = ""
        elif name in ("vue", "fastapi", "google"):
            line = re.sub(r"\s*\{\s*#[^}]+}\s*$", "", line)
            if line.startswith(("<img ", "</div>", "<div class=", "</script>")):
                line = ""
            if name == "fastapi":
                line = re.sub(r"</?(?:abbr|dfn|span|strong|a)\b[^>]*>", "", line)
        output.append(line)
        locations.append(origin)
    text = "\n".join(output) + "\n"
    if "{* ../../docs_src/" in text or not text.strip() or len(text) > 100_000:
        raise ValueError(f"{path} 需要检查整理结果")
    return text, locations


# 入库与本地核对共用这一份正文。额外保存可读稿和展开示例的行号表，均不进 Git。
def documents(key: str, *, sync: bool = False, export: bool = False):
    book = manifest(key)
    files = read_files(book, sync=sync)
    for doc in book["documents"]:
        meta = book["repositories"][doc["origin"]]
        url = f"https://github.com/{meta['repo']}/blob/{meta['snapshot']}/{doc['path']}"
        content, locations = render(doc, files)
        if export:
            out = ROOT / "markdown" / key / (doc["id"] + ".md")
            if not out.resolve().is_relative_to(ROOT.resolve() / "markdown" / key):
                raise ValueError("导出路径越界")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(content, encoding="utf-8", newline="\n")
            if doc["origin"] == "fastapi":
                out.with_suffix(".lines.json").write_text(json.dumps(locations), encoding="utf-8")
        yield doc, url, content


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("sync", "verify"))
    parser.add_argument("--book", choices=BOOKS)
    args = parser.parse_args()
    for key in (args.book,) if args.book else BOOKS:
        sync = args.action == "sync"
        rows = list(documents(key, sync=sync, export=sync))
        print(f"{key} · {len(rows)} 份 · {sum(len(row[2]) for row in rows)} 字符")


if __name__ == "__main__":
    main()
