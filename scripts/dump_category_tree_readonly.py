#!/usr/bin/env python3
"""
只读：导出 categories 三级树（与前端「分类导航」一致的数据源），并做轻量异常提示。

不写库、不 UPDATE/DELETE。数据库账号从环境变量读取（与 backend/config 一致）：
  DB_USER（默认 root） DB_PASSWORD DB_HOST（默认 localhost） DB_PORT DB_NAME

示例（PowerShell）：
  $env:DB_PASSWORD='你的密码'
  venv\\Scripts\\python.exe scripts\\dump_category_tree_readonly.py
  venv\\Scripts\\python.exe scripts\\dump_category_tree_readonly.py --json-out category_tree_dump.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)


def main() -> int:
    ap = argparse.ArgumentParser(description="只读导出分类树")
    ap.add_argument("--json-out", default="", help="导出 JSON 路径")
    args = ap.parse_args()

    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import URL

    user = os.getenv("DB_USER", "root")
    password = os.getenv("DB_PASSWORD", "")
    host = os.getenv("DB_HOST", "localhost")
    port = int(os.getenv("DB_PORT", "3306"))
    name = os.getenv("DB_NAME", "ecommerce_price_comparison")

    url = URL.create(
        "mysql+pymysql",
        username=user,
        password=password or None,
        host=host,
        port=port,
        database=name,
        query={"charset": "utf8mb4"},
    )
    eng = create_engine(url, pool_pre_ping=True)

    rows: List[Dict[str, Any]] = []
    with eng.connect() as conn:
        # 仅 SELECT；listing_domain 可能不存在，用 information_schema 探测
        cols = conn.execute(
            text(
                """
                SELECT COLUMN_NAME FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = :db AND TABLE_NAME = 'categories'
                ORDER BY ORDINAL_POSITION
                """
            ),
            {"db": name},
        ).fetchall()
        names = {r[0] for r in cols}
        has_ld = "listing_domain" in names
        q = (
            "SELECT id, parent_id, level, name, keywords, sort_order"
            + (", listing_domain" if has_ld else "")
            + " FROM categories ORDER BY level ASC, parent_id ASC, sort_order ASC, id ASC"
        )
        for r in conn.execute(text(q)).mappings():
            rows.append(dict(r))

    by_parent: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    by_id: Dict[int, Dict[str, Any]] = {}
    for r in rows:
        by_id[int(r["id"])] = r
        by_parent[int(r["parent_id"])].append(r)
    for k in by_parent:
        by_parent[k].sort(
            key=lambda x: (int(x.get("sort_order") or 0), int(x["id"]))
        )

    # 一级 parent_id = 0
    l1_list = by_parent.get(0, [])
    nav: List[Dict[str, Any]] = []

    def count_products_under_leaf(cid: int) -> int:
        """只读统计：某叶子下直接关联商品数。"""
        with eng.connect() as c2:
            n = c2.execute(
                text(
                    "SELECT COUNT(DISTINCT product_id) FROM product_categories WHERE category_id = :cid"
                ),
                {"cid": cid},
            ).scalar()
            return int(n or 0)

    for l1 in l1_list:
        if int(l1.get("level") or 0) != 1:
            continue
        l1_id = int(l1["id"])
        node1: Dict[str, Any] = {
            "id": l1_id,
            "name": l1.get("name"),
            "level": 1,
            "listing_domain": l1.get("listing_domain") if has_ld else None,
            "children": [],
        }
        for l2 in by_parent.get(l1_id, []):
            if int(l2.get("level") or 0) != 2:
                continue
            l2_id = int(l2["id"])
            node2: Dict[str, Any] = {
                "id": l2_id,
                "name": l2.get("name"),
                "level": 2,
                "listing_domain": l2.get("listing_domain") if has_ld else None,
                "children": [],
            }
            for l3 in by_parent.get(l2_id, []):
                if int(l3.get("level") or 0) != 3:
                    continue
                l3_id = int(l3["id"])
                nlink = count_products_under_leaf(l3_id)
                node2["children"].append(
                    {
                        "id": l3_id,
                        "name": l3.get("name"),
                        "level": 3,
                        "listing_domain": l3.get("listing_domain") if has_ld else None,
                        "linked_product_count": nlink,
                    }
                )
            node1["children"].append(node2)
        nav.append(node1)

    report = {
        "database": name,
        "host": host,
        "l1_count": len(nav),
        "categories_total": len(rows),
        "nav_tree": nav,
        "anomalies": [],
    }

    # 轻量异常（只读推断，不等于最终修复清单）
    hot = "热门品牌"
    for n1 in nav:
        for n2 in n1.get("children") or []:
            if hot in (n2.get("name") or ""):
                for n3 in n2.get("children") or []:
                    if int(n3.get("linked_product_count") or 0) > 50:
                        report["anomalies"].append(
                            {
                                "type": "hot_brand_leaf_high_volume",
                                "path": f'{n1["name"]}>{n2["name"]}>{n3["name"]}',
                                "category_id": n3["id"],
                                "linked_product_count": n3["linked_product_count"],
                                "hint": "易混品牌/错分，建议用 audit_and_fix_brand_categories.py 审计",
                            }
                        )

    # 控制台打印（一级 = 截图左侧列表）
    print("=" * 72)
    print("分类导航 · 只读导出（一级列表与截图「左侧」对应）")
    print("数据库: %s @ %s:%s  表: categories / product_categories（仅 SELECT）" % (name, host, port))
    print("=" * 72)
    for n1 in nav:
        print("\n【一级】%s  (id=%s)" % (n1.get("name"), n1.get("id")))
        for n2 in n1.get("children") or []:
            print("  【二级】%s  (id=%s)" % (n2.get("name"), n2.get("id")))
            for n3 in (n2.get("children") or [])[:30]:
                extra = n3.get("linked_product_count", "?")
                print("    【三级】%s  (id=%s)  直接关联商品≈%s" % (n3.get("name"), n3.get("id"), extra))
            rest = len((n2.get("children") or [])) - 30
            if rest > 0:
                print("    ... 另有 %s 个三级类（略）" % rest)

    if report["anomalies"]:
        print("\n" + "=" * 72)
        print("只读推断提示（非写库）：")
        for a in report["anomalies"][:20]:
            print("  - %s" % a)
        if len(report["anomalies"]) > 20:
            print("  ... 共 %s 条，完整见 JSON" % len(report["anomalies"]))

    if args.json_out:
        outp = Path(args.json_out)
        outp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("\n已写入: %s" % outp.resolve())

    eng.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
