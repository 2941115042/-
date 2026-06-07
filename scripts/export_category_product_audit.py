#!/usr/bin/env python3
"""
导出全部分类树 + 每个三级叶子的商品数量与标题抽样（用于审表与拟 keywords，不写库）。

  python scripts/export_category_product_audit.py
  python scripts/export_category_product_audit.py --out reports/category_audit.json --samples 8
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "reports" / "category_audit.json"))
    ap.add_argument("--samples", type=int, default=12, help="每叶子抽样标题数")
    args = ap.parse_args()

    from application import create_app
    from extensions import db as sa_db
    from models.orm_models import Category, Product, ProductCategory
    from sqlalchemy import func

    app = create_app()
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with app.app_context():
        cats = Category.query.order_by(Category.id.asc()).all()
        by_id = {c.id: c for c in cats}
        children: dict[int, list] = defaultdict(list)
        for c in cats:
            children[int(c.parent_id)].append(c.id)

        def path_tuple(cid: int):
            chain = []
            cur: int | None = cid
            while cur and cur in by_id:
                chain.append(cur)
                cur = int(by_id[cur].parent_id) if by_id[cur].parent_id else 0
                if not cur:
                    break
            return tuple(reversed(chain))

        counts = dict(
            sa_db.session.query(ProductCategory.category_id, func.count(ProductCategory.id))
            .group_by(ProductCategory.category_id)
            .all()
        )

        leaf_samples: dict[int, list] = defaultdict(list)
        pc_rows = (
            sa_db.session.query(Product.id, Product.title, ProductCategory.category_id)
            .join(ProductCategory, ProductCategory.product_id == Product.id)
            .order_by(Product.id.asc())
            .all()
        )
        seen_per_leaf: dict[int, int] = defaultdict(int)
        for pid, title, cid in pc_rows:
            if seen_per_leaf[cid] >= max(50, args.samples * 4):
                continue
            if len(leaf_samples[cid]) < args.samples:
                leaf_samples[cid].append({"product_id": int(pid), "title": (title or "")[:200]})
            seen_per_leaf[cid] += 1

        nodes = []
        for c in cats:
            pt = path_tuple(c.id)
            names = [by_id[i].name for i in pt if i in by_id]
            nodes.append(
                {
                    "id": c.id,
                    "parent_id": int(c.parent_id),
                    "level": int(c.level),
                    "name": c.name,
                    "listing_domain": getattr(c, "listing_domain", None),
                    "keywords": (c.keywords or "")[:500],
                    "path_names": names,
                    "path_label": ">".join(names),
                    "product_link_count": int(counts.get(c.id, 0)),
                    "sample_titles": leaf_samples.get(c.id, []),
                }
            )

        payload = {
            "generated_by": "export_category_product_audit.py",
            "category_count": len(nodes),
            "product_category_links": int(ProductCategory.query.count()),
            "categories": nodes,
        }
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Wrote", out_path, "nodes=", len(nodes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
