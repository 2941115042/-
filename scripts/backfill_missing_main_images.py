#!/usr/bin/env python3
"""
为 main_image 为空的商品，从「标题一致/同款」的另一条记录回填主图。
可选 --replace-existing：在已有 URL 时仍尝试换成同质 peer 的图（用于苏宁等 CDN 死链）。

venv\\Scripts\\python.exe scripts\\backfill_missing_main_images.py --dry-run
venv\\Scripts\\python.exe scripts\\backfill_missing_main_images.py --apply --limit 800
venv\\Scripts\\python.exe scripts\\backfill_missing_main_images.py --apply --replace-existing --ids 3165
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def _parse_ids(s: str | None) -> list[int]:
    if not s or not str(s).strip():
        return []
    out: list[int] = []
    for part in str(s).replace(",", " ").split():
        part = part.strip()
        if not part:
            continue
        try:
            out.append(int(part))
        except ValueError:
            continue
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="回填 products.main_image（同质标题 peer）")
    ap.add_argument("--apply", action="store_true", help="写库（默认只预演）")
    ap.add_argument("--limit", type=int, default=2000, help="扫描条数（与 --ids 互斥时优先 --ids）")
    ap.add_argument(
        "--replace-existing",
        action="store_true",
        help="允许覆盖已有 main_image（需严格同款标题匹配，仍会跳过与当前完全相同的 URL）",
    )
    ap.add_argument("--ids", type=str, default="", help="仅处理这些内部 id，逗号或空格分隔，例如 3165,3188")
    args = ap.parse_args()

    from application import create_app
    from extensions import db as sa_db
    from sqlalchemy import text

    from models.database import db

    app = create_app()
    with app.app_context():
        id_list = _parse_ids(args.ids)
        if not id_list:
            q = text(
                """
                SELECT id FROM products
                WHERE main_image IS NULL OR TRIM(main_image) = ''
                ORDER BY id ASC
                LIMIT :lim
                """
            )
            rows = sa_db.session.execute(q, {"lim": int(args.limit)})
            id_list = [int(r._mapping["id"]) for r in rows]

        would = 0
        done = 0
        preview = 0
        for pid in id_list:
            peer = db.find_main_image_peer_row(pid, replace_existing=bool(args.replace_existing))
            if not peer:
                continue
            would += 1
            if preview < 25 and not args.apply:
                print(
                    f"  [dry-run] id={pid} <- peer_id={peer.get('id')} "
                    f"title_peer={str(peer.get('title') or '')[:50]}…"
                )
                preview += 1
            if args.apply:
                if db.backfill_main_image_from_title_peers(
                    pid, replace_existing=bool(args.replace_existing)
                ):
                    done += 1

        print(
            f"处理 id 数 {len(id_list)}；可回填候选 {would} 条"
            + ("（replace_existing）" if args.replace_existing else "")
        )
        if args.apply:
            print(f"已写库 {done} 条")
        else:
            print("（dry-run 未写库，使用 --apply 执行回填）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
