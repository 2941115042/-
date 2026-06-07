#!/usr/bin/env python3
"""
按面包屑路径为 categories.listing_domain 回填 fresh_produce / book / gaming（与
services.category_domain_policy.infer_listing_domain_from_path 一致）。

默认跳过已有非空 listing_domain；使用 --force 可覆盖。

用法：
  venv\\Scripts\\python.exe scripts\\backfill_category_listing_domain.py --dry-run
  venv\\Scripts\\python.exe scripts\\backfill_category_listing_domain.py
  venv\\Scripts\\python.exe scripts\\backfill_category_listing_domain.py --force
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)


def _path_for_category(category_id: int) -> list[str]:
    from extensions import db as sa_db
    from models.orm_models import Category

    names: list[str] = []
    cur: Category | None = sa_db.session.get(Category, int(category_id))
    while cur:
        if cur.name:
            names.append(str(cur.name).strip())
        pid = int(cur.parent_id) if cur.parent_id else 0
        if not pid:
            break
        cur = sa_db.session.get(Category, pid)
    return list(reversed(names))


def main() -> int:
    ap = argparse.ArgumentParser(description="回填 categories.listing_domain")
    ap.add_argument("--dry-run", action="store_true", help="只打印变更，不写库")
    ap.add_argument(
        "--force",
        action="store_true",
        help="覆盖已有非空 listing_domain（慎用）",
    )
    args = ap.parse_args()

    from application import create_app
    from extensions import db
    from models.orm_models import Category
    from services.category_domain_policy import infer_listing_domain_from_path

    app = create_app()
    with app.app_context():
        rows = Category.query.order_by(Category.id.asc()).all()
        changed = 0
        for c in rows:
            path = _path_for_category(c.id)
            dom = infer_listing_domain_from_path(path)
            if not dom:
                continue
            cur = (getattr(c, "listing_domain", None) or "").strip()
            if cur and not args.force:
                continue
            if cur == dom:
                continue
            print(f"id={c.id} path={' > '.join(path)!r} -> listing_domain={dom!r}")
            if not args.dry_run:
                c.listing_domain = dom
            changed += 1
        if not args.dry_run and changed:
            db.session.commit()
        print(f"rows_updated={changed} dry_run={args.dry_run}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
