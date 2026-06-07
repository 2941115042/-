#!/usr/bin/env python3
"""
删除「当前类目策略」下明显不应挂在该叶子上的 product_categories 行（不改 products / categories 表）。

规则与列表 / 自动分类一致：services.category_domain_policy.product_title_allowed_for_category_leaf。

用法：
  venv\\Scripts\\python.exe scripts\\purge_policy_mismatch_product_categories.py --dry-run
  venv\\Scripts\\python.exe scripts\\purge_policy_mismatch_product_categories.py --apply --yes
  venv\\Scripts\\python.exe scripts\\purge_policy_mismatch_product_categories.py --apply --yes --reclassify
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


def main() -> int:
    ap = argparse.ArgumentParser(description="按类目策略清理错链 product_categories")
    ap.add_argument("--dry-run", action="store_true", help="只统计不写库")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--reclassify", action="store_true", help="成功后跑全量 reclassify_all_products")
    args = ap.parse_args()

    if args.apply and not args.yes:
        print("需同时传入 --apply --yes 才会写库。")
        return 1

    from application import create_app
    from extensions import db
    from models.orm_models import Product, ProductCategory
    from services.category_domain_policy import product_title_allowed_for_category_leaf
    from sqlalchemy import delete

    app = create_app()
    uri = str(app.config.get("SQLALCHEMY_DATABASE_URI") or "")
    print("目标库:", uri.split("@")[-1] if "@" in uri else uri)

    with app.app_context():
        pcs = ProductCategory.query.all()
        pids = sorted({int(x.product_id) for x in pcs})
        titles: dict[int, str] = {}
        batch = 2000
        for i in range(0, len(pids), batch):
            chunk = pids[i : i + batch]
            for r in Product.query.filter(Product.id.in_(chunk)).all():
                titles[int(r.id)] = r.title or ""

        ids_to_del: List[int] = []
        samples: List[str] = []
        for pc in pcs:
            cid = int(pc.category_id)
            pid = int(pc.product_id)
            title = titles.get(pid) or ""
            if not product_title_allowed_for_category_leaf(title, cid):
                ids_to_del.append(int(pc.id))
                if len(samples) < 20:
                    samples.append("  pc.id=%s pid=%s cid=%s %s" % (pc.id, pid, cid, title[:70]))

        print("待删除 product_categories 行数: %s" % len(ids_to_del))
        for s in samples:
            print(s)
        if len(ids_to_del) > 20:
            print("  ...")

        if args.dry_run or not args.apply:
            if args.dry_run:
                print("（dry-run 未写库）")
            return 0

        step = 500
        total = 0
        for i in range(0, len(ids_to_del), step):
            chunk = ids_to_del[i : i + step]
            res = db.session.execute(delete(ProductCategory).where(ProductCategory.id.in_(chunk)))
            total += int(res.rowcount or 0)
        db.session.commit()
        print("[OK] 已删除行数（reported rowcount 累计）: %s" % total)

    if args.reclassify:
        subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "reclassify_all_products.py")],
            cwd=str(ROOT),
            env=os.environ.copy(),
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
