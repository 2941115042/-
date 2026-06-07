#!/usr/bin/env python3
"""
只读深度审计：每个三级类下的关联规模、抽样标题、及与现有规则一致的「疑似错链」统计。

- 不写数据库。
- 输出 JSON（默认 category_deep_audit_readonly.json），供人工确认后，在后续会话中执行修复脚本。

环境变量：DB_USER DB_PASSWORD DB_HOST DB_PORT DB_NAME（与 config 一致）

用法：
  $env:DB_PASSWORD='...'
  venv\\Scripts\\python.exe scripts\\category_deep_audit_readonly.py
  venv\\Scripts\\python.exe scripts\\category_deep_audit_readonly.py --out my_audit.json
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)


def _connect_engine():
    from sqlalchemy import create_engine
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
    return create_engine(url, pool_pre_ping=True), name, host, port


def main() -> int:
    ap = argparse.ArgumentParser(description="三级类深度审计（只读）")
    ap.add_argument("--out", default="category_deep_audit_readonly.json", help="输出 JSON 路径")
    ap.add_argument("--sample-size", type=int, default=5, help="每类抽样标题条数")
    args = ap.parse_args()

    from sqlalchemy import bindparam, text

    eng, dbname, host, port = _connect_engine()
    categories: List[Dict[str, Any]] = []
    with eng.connect() as conn:
        for r in conn.execute(
            text(
                "SELECT id, parent_id, level, name, sort_order "
                "FROM categories ORDER BY id ASC"
            )
        ).mappings():
            categories.append(dict(r))

    by_id = {int(c["id"]): c for c in categories}
    by_parent: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for c in categories:
        by_parent[int(c["parent_id"])].append(c)
    for k in by_parent:
        by_parent[k].sort(
            key=lambda x: (int(x.get("sort_order") or 0), int(x["id"]))
        )

    def path_names_for(cid: int) -> List[str]:
        names: List[str] = []
        cur: Optional[Dict[str, Any]] = by_id.get(cid)
        while cur:
            if cur.get("name"):
                names.append(str(cur["name"]).strip())
            pid = int(cur["parent_id"]) if cur.get("parent_id") else 0
            if not pid:
                break
            cur = by_id.get(pid)
        return list(reversed(names))

    l3_rows = [c for c in categories if int(c.get("level") or 0) == 3]

    with eng.connect() as conn:
        pc_rows = list(conn.execute(text("SELECT category_id, product_id FROM product_categories")))
        pids_all = sorted({int(r[1]) for r in pc_rows})
        titles: Dict[int, str] = {}
        if pids_all:
            stmt = text("SELECT id, title FROM products WHERE id IN :ids").bindparams(
                bindparam("ids", expanding=True)
            )
            batch = 3000
            for i in range(0, len(pids_all), batch):
                chunk = pids_all[i : i + batch]
                for r in conn.execute(stmt, {"ids": chunk}).fetchall():
                    titles[int(r[0])] = (r[1] or "")[:500]

    by_cat_pc: Dict[int, List[int]] = defaultdict(list)
    for cat_id, pid in pc_rows:
        by_cat_pc[int(cat_id)].append(int(pid))

    from application import create_app

    app = create_app()

    report_categories: List[Dict[str, Any]] = []
    next_actions: List[Dict[str, Any]] = []

    from services.brand_leaf_guard import (
        BRAND_LEAF_PROFILES,
        path_has_hot_brand_parent,
        title_plausible_for_brand_leaf,
    )
    from services.search_precision import title_looks_digital_gadget

    def is_fruit_apple_path(pnames: List[str]) -> bool:
        if not pnames or (pnames[-1] or "") != "苹果":
            return False
        return any(("水果" in (x or "")) for x in pnames)

    with app.app_context():
        from services.category_domain_policy import row_should_hide_in_category

        for c in l3_rows:
            cid = int(c["id"])
            pnames = path_names_for(cid)
            path_str = " > ".join(pnames)
            pids = by_cat_pc.get(cid, [])
            n = len(pids)
            sample_titles = []
            for pid in pids[: args.sample_size]:
                sample_titles.append(
                    {"product_id": pid, "title": (titles.get(pid) or "")[:200]}
                )

            entry: Dict[str, Any] = {
                "category_id": cid,
                "leaf_name": (c.get("name") or "").strip(),
                "level": 3,
                "path": path_str,
                "linked_product_count": n,
                "sample_titles": sample_titles,
                "checks": {},
            }

            leaf = (pnames[-1] if pnames else "") or ""

            if leaf in BRAND_LEAF_PROFILES and path_has_hot_brand_parent(pnames):
                impl: List[int] = []
                for pid in pids:
                    if not title_plausible_for_brand_leaf(leaf, titles.get(pid) or ""):
                        impl.append(pid)
                entry["checks"]["brand_profile"] = {
                    "profiled": True,
                    "implausible_count": len(impl),
                    "implausible_ratio": round(len(impl) / n, 6) if n else 0.0,
                    "sample_implausible": [
                        {"product_id": pid, "title": (titles.get(pid) or "")[:200]}
                        for pid in impl[:15]
                    ],
                }
                if impl:
                    next_actions.append(
                        {
                            "action_id": "apply_brand_leaf_guard_delete_links",
                            "category_id": cid,
                            "leaf_name": leaf,
                            "path": path_str,
                            "implausible_link_count": len(impl),
                            "approved_run_command": "venv\\\\Scripts\\\\python.exe scripts\\\\audit_and_fix_brand_categories.py --apply --yes",
                            "note": "仅删除「已配置 BRAND_LEAF_PROFILES」叶子的错链；见 brand_leaf_guard.py",
                        }
                    )

            if is_fruit_apple_path(pnames):
                dig_bad: List[int] = []
                policy_bad: List[int] = []
                for pid in pids:
                    t = titles.get(pid) or ""
                    if title_looks_digital_gadget(t):
                        dig_bad.append(pid)
                    if row_should_hide_in_category(t, cid, pnames):
                        policy_bad.append(pid)
                entry["checks"]["fruit_apple_leaf"] = {
                    "title_looks_digital_gadget_count": len(dig_bad),
                    "row_should_hide_in_category_count": len(policy_bad),
                    "sample_digital_gadget": [
                        {"product_id": pid, "title": (titles.get(pid) or "")[:200]}
                        for pid in dig_bad[:12]
                    ],
                }
                if dig_bad or policy_bad:
                    next_actions.append(
                        {
                            "action_id": "review_fruit_apple_relink",
                            "category_id": cid,
                            "path": path_str,
                            "title_digital_clash_count": len(dig_bad),
                            "domain_policy_hide_count": len(policy_bad),
                            "approved_run_command": (
                                "待下次会话：删除本类错链的 product_categories 后，"
                                "执行 venv\\\\Scripts\\\\python.exe scripts\\\\reclassify_all_products.py"
                            ),
                            "note": "可先根据本报告 JSON 中 sample 复核，再批量删链",
                        }
                    )

            report_categories.append(entry)

    eng.dispose()

    out_doc = {
        "meta": {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "database": dbname,
            "host": host,
            "port": port,
            "readonly": True,
            "purpose": "人工确认后，在后续会话执行 next_session_actions；本次未改库",
        },
        "summary": {
            "level3_category_count": len(l3_rows),
            "total_product_category_links": len(pc_rows),
            "categories_with_any_link": sum(1 for e in report_categories if e["linked_product_count"] > 0),
        },
        "categories": report_categories,
        "next_session_actions": next_actions,
        "change_recommendations": [
            {
                "area": "product_categories 错链",
                "detail": "热门品牌叶子（已配置画像如公牛）用 audit_and_fix_brand_categories.py；"
                "水果苹果叶子下强数码标题建议删链后重分类。",
            },
            {
                "area": "categories 树结构",
                "detail": "本次不强制改 parent_id；「手机办公下设得力」属导航设计取舍。",
            },
            {
                "area": "运行时",
                "detail": "brand_leaf_guard / category_domain_policy / search_precision 已减轻错展示；清库链接更彻底。",
            },
        ],
    }

    outp = Path(args.out)
    if not outp.is_absolute():
        outp = ROOT / outp
    outp.write_text(json.dumps(out_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print("只读审计已写入: %s" % outp.resolve())
    print("待你批准后，在下一聊天中按 next_session_actions 执行修复（本次未修改数据库）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
