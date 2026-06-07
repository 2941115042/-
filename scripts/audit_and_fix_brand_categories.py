#!/usr/bin/env python3
"""
基于入库数据审计「热门品牌」叶子下的 product_categories 是否合理，并可按规则修复错链。

逻辑与 runtime 一致：services.brand_leaf_guard（仅对已配置 BRAND_LEAF_PROFILES 的叶子生效）。

用法：
  # 只读报告（stdout + 可选 JSON）
  venv\\Scripts\\python.exe scripts\\audit_and_fix_brand_categories.py
  venv\\Scripts\\python.exe scripts\\audit_and_fix_brand_categories.py --json-out report_brand_audit.json

  # 仅看某一叶子（categories.id）
  venv\\Scripts\\python.exe scripts\\audit_and_fix_brand_categories.py --category-id 123

  # 真正删除错链（仅 profiles 中出现的品牌名）
  venv\\Scripts\\python.exe scripts\\audit_and_fix_brand_categories.py --apply --yes

环境：使用与 app 相同的 DATABASE_URL，在本地执行即可连接你的库（脚本无法代你远程连库）。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)


def _path_names_for_category(
    category_id: int,
    by_id: Dict[int, Any],
) -> List[str]:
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


def main() -> int:
    ap = argparse.ArgumentParser(description="审计/修复热门品牌叶子下的分类关联")
    ap.add_argument("--json-out", default="", help="将报告写入 JSON 文件")
    ap.add_argument("--category-id", type=int, default=None, help="只分析该三级类目 id")
    ap.add_argument(
        "--apply",
        action="store_true",
        help="删除判定为错链的 product_categories（需同时 --yes）",
    )
    ap.add_argument(
        "--yes",
        action="store_true",
        help="确认写库（与 --apply 同时使用）",
    )
    args = ap.parse_args()

    from application import create_app
    from extensions import db
    from models.orm_models import Category, Product, ProductCategory
    from services.brand_leaf_guard import (
        BRAND_LEAF_PROFILES,
        HOT_BRAND_SEGMENT,
        path_has_hot_brand_parent,
        title_plausible_for_brand_leaf,
    )

    app = create_app()
    report: Dict[str, Any] = {
        "hot_brand_segment": HOT_BRAND_SEGMENT,
        "configured_brand_leaves": list(BRAND_LEAF_PROFILES.keys()),
        "leaves": [],
        "summary": {},
    }

    with app.app_context():
        cats = Category.query.order_by(Category.id.asc()).all()
        by_id = {c.id: c for c in cats}

        hot_leaves: List[Tuple[int, str, List[str]]] = []
        for c in cats:
            if int(c.level) != 3:
                continue
            path = _path_names_for_category(c.id, by_id)
            if not path_has_hot_brand_parent(path):
                continue
            if args.category_id is not None and int(c.id) != int(args.category_id):
                continue
            hot_leaves.append((c.id, (c.name or "").strip(), path))

        profiled_fixable: Dict[int, List[int]] = defaultdict(list)
        global_total = 0
        global_ok = 0
        global_bad = 0

        for cid, leaf_name, path in hot_leaves:
            has_profile = leaf_name in BRAND_LEAF_PROFILES
            rows = ProductCategory.query.filter_by(category_id=cid).all()
            pids = [int(r.product_id) for r in rows]
            if not pids:
                report["leaves"].append(
                    {
                        "category_id": cid,
                        "leaf_name": leaf_name,
                        "path": " > ".join(path),
                        "linked": 0,
                        "plausible": 0,
                        "implausible": 0,
                        "plausible_ratio": None,
                        "has_profile": has_profile,
                        "sample_implausible": [],
                    }
                )
                continue
            prows = Product.query.filter(Product.id.in_(pids)).all()
            titles = {int(p.id): (p.title or "") for p in prows}

            plausible_cnt = 0
            bad_pids: List[int] = []
            samples: List[Dict[str, Any]] = []
            for pid in pids:
                t = titles.get(pid) or ""
                ok = title_plausible_for_brand_leaf(leaf_name, t)
                if ok:
                    plausible_cnt += 1
                else:
                    bad_pids.append(pid)
                    if len(samples) < 8:
                        samples.append({"product_id": pid, "title": t[:120]})

            total = len(pids)
            impl = total - plausible_cnt
            ratio = round(plausible_cnt / total, 4) if total else None

            global_total += total
            global_ok += plausible_cnt
            global_bad += impl

            entry = {
                "category_id": cid,
                "leaf_name": leaf_name,
                "path": " > ".join(path),
                "linked": total,
                "plausible": plausible_cnt,
                "implausible": impl,
                "plausible_ratio": ratio,
                "has_profile": has_profile,
                "sample_implausible": samples,
            }
            report["leaves"].append(entry)

            if has_profile and bad_pids:
                profiled_fixable[cid] = bad_pids

        report["summary"] = {
            "hot_brand_leaf_count": len(hot_leaves),
            "total_links": global_total,
            "plausible_links": global_ok,
            "implausible_links": global_bad,
            "overall_plausible_ratio": round(global_ok / global_total, 4) if global_total else None,
            "fixable_profiled_categories": len(profiled_fixable),
            "fixable_links_total": sum(len(v) for v in profiled_fixable.values()),
        }

        # 文本摘要
        print("=" * 72)
        print("热门品牌叶子审计（路径含「%s」的三级类）" % HOT_BRAND_SEGMENT)
        print("=" * 72)
        print(
            "已配置品牌画像（可列表过滤 + 本脚本可 --apply 修库）: %s"
            % ", ".join(BRAND_LEAF_PROFILES.keys())
        )
        s = report["summary"]
        print(
            "\n汇总: 叶子数=%s 总关联=%s 合理=%s 不合理=%s 合理占比=%s"
            % (
                s["hot_brand_leaf_count"],
                s["total_links"],
                s["plausible_links"],
                s["implausible_links"],
                s["overall_plausible_ratio"],
            )
        )
        print("可自动修复（仅画像叶子）: %s 条错链" % s["fixable_links_total"])

        # 打印问题最严重的已配置叶子
        flagged = sorted(
            [x for x in report["leaves"] if x.get("has_profile") and x.get("implausible", 0) > 0],
            key=lambda z: (-int(z.get("implausible") or 0), z.get("leaf_name") or ""),
        )[:15]
        if flagged:
            print("\n已配置画像且存在不合理关联的叶子（前 15）：")
            for x in flagged:
                print(
                    "  id=%s impl=%s/%s ratio=%s %s"
                    % (
                        x["category_id"],
                        x["implausible"],
                        x["linked"],
                        x["plausible_ratio"],
                        x["path"],
                    )
                )
                for sm in x.get("sample_implausible") or []:
                    print("      pid=%s %s" % (sm["product_id"], sm["title"][:90]))

        print("\n修复方案说明：")
        print("  1) 列表页：已通过 brand_leaf_guard 过滤已画像品牌（与精搜开关一致）。")
        print("  2) 数据层：对画像叶子删除用 title 无法自证的 product_categories 行（商品仍可被其它类收留）。")
        print("  3) 扩展画像：编辑 backend/services/brand_leaf_guard.py 中 BRAND_LEAF_PROFILES。")

        deleted = 0
        if args.apply:
            if not args.yes:
                print("\n[中止] 已传 --apply 但未传 --yes，未改库。")
            else:
                from sqlalchemy import delete

                for cid, bad_list in profiled_fixable.items():
                    if not bad_list:
                        continue
                    stmt = delete(ProductCategory).where(
                        ProductCategory.category_id == cid,
                        ProductCategory.product_id.in_(bad_list),
                    )
                    res = db.session.execute(stmt)
                    deleted += res.rowcount or 0
                db.session.commit()
                print("\n[OK] 已删除错链行数: %s" % deleted)
                report["apply_deleted_rows"] = deleted

        if args.json_out:
            outp = Path(args.json_out)
            outp.parent.mkdir(parents=True, exist_ok=True)
            outp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            print("\n报告已写入: %s" % outp.resolve())

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
