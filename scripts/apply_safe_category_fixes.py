#!/usr/bin/env python3
"""
对本项目配置所指向的那一个 MySQL 库执行「安全分类修复」（不写其它库）。

步骤：
  1) 热门品牌叶子中已配置 BRAND_LEAF_PROFILES 的错链删除同 audit_and_fix_brand_categories.py --apply
  2) 生鲜 > 水果 > 苹果（默认 category_id=12）下，标题含强数码/域策略屏蔽的 product_categories 删除
  3) 可选：全量重算 product_categories（与 reclassify_all_products.py 一致）

只使用 application.create_app() 的 SQLALCHEMY_DATABASE_URI（及 .env / 环境变量），不会连接未配置的数据库。

用法：
  venv\\Scripts\\python.exe scripts\\apply_safe_category_fixes.py
  venv\\Scripts\\python.exe scripts\\apply_safe_category_fixes.py --no-reclassify
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)


def _path_names_for_category(category_id: int, by_id: Dict[int, Any]) -> List[str]:
    names: List[str] = []
    cur = by_id.get(int(category_id))
    while cur:
        if cur.name:
            names.append(str(cur.name).strip())
        pid = int(cur.parent_id) if cur.parent_id else 0
        if not pid:
            break
        cur = by_id.get(pid)
    return list(reversed(names))


def _mask_uri(uri: str) -> str:
    if not uri:
        return ""
    return re.sub(r"(:)([^@/]+)(@)", r"\1***\3", uri, count=1)


def main() -> int:
    ap = argparse.ArgumentParser(description="安全分类修复（仅本项目库）")
    ap.add_argument(
        "--no-reclassify",
        action="store_true",
        help="跳过全量 reclassify（仅删错链）",
    )
    ap.add_argument(
        "--apple-fruit-category-id",
        type=int,
        default=12,
        help="「水果>苹果」叶子类目 id（默认 12，与当前库一致）",
    )
    args = ap.parse_args()

    from application import create_app
    from extensions import db
    from models.orm_models import Category, Product, ProductCategory
    from services.brand_leaf_guard import (
        BRAND_LEAF_PROFILES,
        path_has_hot_brand_parent,
        title_plausible_for_brand_leaf,
    )
    from services.category_domain_policy import row_should_hide_in_category
    from services.search_precision import title_looks_digital_gadget
    from sqlalchemy import delete

    app = create_app()
    uri = str(app.config.get("SQLALCHEMY_DATABASE_URI") or "")
    print("=" * 72, flush=True)
    print("安全分类修复 · 仅此连接目标（密码已掩码）：", flush=True)
    print(" ", _mask_uri(uri), flush=True)
    print("=" * 72, flush=True)

    brand_deleted = 0
    apple_deleted = 0

    with app.app_context():
        cats = Category.query.order_by(Category.id.asc()).all()
        by_id = {c.id: c for c in cats}

        profiled_fixable: Dict[int, List[int]] = defaultdict(list)
        for c in cats:
            if int(c.level) != 3:
                continue
            path = _path_names_for_category(c.id, by_id)
            if not path_has_hot_brand_parent(path):
                continue
            leaf_name = (c.name or "").strip()
            if leaf_name not in BRAND_LEAF_PROFILES:
                continue
            rows = ProductCategory.query.filter_by(category_id=c.id).all()
            pids = [int(r.product_id) for r in rows]
            if not pids:
                continue
            titles = {
                int(p.id): (p.title or "")
                for p in Product.query.filter(Product.id.in_(pids)).all()
            }
            for pid in pids:
                if not title_plausible_for_brand_leaf(leaf_name, titles.get(pid) or ""):
                    profiled_fixable[c.id].append(pid)

        for cid, bad_list in profiled_fixable.items():
            if not bad_list:
                continue
            stmt = delete(ProductCategory).where(
                ProductCategory.category_id == cid,
                ProductCategory.product_id.in_(bad_list),
            )
            res = db.session.execute(stmt)
            brand_deleted += int(res.rowcount or 0)

        # 水果 · 苹果
        apple_cid = int(args.apple_fruit_category_id)
        path_apple = _path_names_for_category(apple_cid, by_id)
        if path_apple and path_apple[-1] == "苹果" and any("水果" in x for x in path_apple):
            pcs = ProductCategory.query.filter_by(category_id=apple_cid).all()
            apple_pids = [int(x.product_id) for x in pcs]
            if apple_pids:
                atitles = {
                    int(p.id): (p.title or "")
                    for p in Product.query.filter(Product.id.in_(apple_pids)).all()
                }
                bad_apple: List[int] = []
                for pid in apple_pids:
                    t = atitles.get(pid) or ""
                    if title_looks_digital_gadget(t) or row_should_hide_in_category(
                        t, apple_cid, path_apple
                    ):
                        bad_apple.append(pid)
                if bad_apple:
                    stmt = delete(ProductCategory).where(
                        ProductCategory.category_id == apple_cid,
                        ProductCategory.product_id.in_(bad_apple),
                    )
                    res = db.session.execute(stmt)
                    apple_deleted += int(res.rowcount or 0)

        db.session.commit()
        print("\n[OK] 品牌画像错链删除行数: %s" % brand_deleted, flush=True)
        print("[OK] 水果苹果叶子数码误链删除行数: %s" % apple_deleted, flush=True)

    if args.no_reclassify:
        print("\n已跳过全量重分类（--no-reclassify）。")
        return 0

    import os
    import subprocess

    rc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "reclassify_all_products.py")],
        cwd=str(ROOT),
        env=os.environ.copy(),
    )
    return int(rc.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
