"""从 FastAPI 路由导出 HTTP 契约，无需启动 lifespan 或连接数据库。"""

import argparse
import json
from pathlib import Path

from agent_studio.main import app

OUTPUT = Path(__file__).resolve().parents[1] / "openapi.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只比较已提交的契约")
    args = parser.parse_args()

    schema = json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != schema:
            raise SystemExit("OpenAPI schema is out of date. Run pnpm api:generate.")
    else:
        OUTPUT.write_text(schema, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
