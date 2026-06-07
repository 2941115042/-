#!/usr/bin/env python3
"""
删除「已入库价史但没有任何正价格」的商品，减少单价长期为 0 的脏数据。

条件（同时满足）：
  - price_history 中至少有一条该商品的记录；
  - 该商品所有 price_history.price 均 <= 0。

不会删除：从未写入过 price_history 的商品（可能仅刚入库待采价）。

用法：
  venv\\Scripts\\python.exe scripts\\delete_products_no_positive_price.py --dry-run
  venv\\Scripts\\python.exe scripts\\delete_products_no_positive_price.py
  venv\\Scripts\\python.exe scripts\\delete_products_no_positive_price.py --platform jingdong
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


def main() -> int:
    ap = argparse.ArgumentParser(description="删除仅有非正价格价史的商品")
    ap.add_argument("--dry-run", action="store_true", help="只打印将删除的 id，不写库")
    ap.add_argument("--platform", default="", help="仅处理该平台（空为全部）")
    ap.add_argument("--limit", type=int, default=None, help="最多处理条数（调试用）")
    args = ap.parse_args()

    from application import create_app
    from sqlalchemy import and_, exists, not_
    from extensions import db
    from models.orm_models import PriceHistory, Product

    app = create_app()
    with app.app_context():
        has_any_ph = exists().where(PriceHistory.product_id == Product.id)
        has_positive = exists().where(
            and_(PriceHistory.product_id == Product.id, PriceHistory.price > 0)
        )
        q = Product.query.filter(has_any_ph, not_(has_positive))
        if args.platform.strip():
            q = q.filter(Product.platform == args.platform.strip())
        q = q.order_by(Product.id.asc())
        if args.limit:
            q = q.limit(args.limit)
        rows = q.all()
        ids = [p.id for p in rows]
        print(f"待删除商品数: {len(ids)}（dry_run={args.dry_run}）")
        if not ids:
            return 0
        if len(ids) <= 30:
            print("id 列表:", ids)
        else:
            print("id 列表（前 15）:", ids[:15], "…")
        if args.dry_run:
            return 0
        n = Product.query.filter(Product.id.in_(ids)).delete(synchronize_session=False)
        db.session.commit()
        print(f"已删除 products 行数: {n}（关联价史/分类/订阅等由外键级联清理）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
