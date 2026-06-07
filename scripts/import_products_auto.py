#!/usr/bin/env python3
"""
从「三级分类数据导出」TSV 导入分类树与示例商品：

1. 解析制表符分隔导出文件；
2. 按层级 upsert categories（沿用导出中的分类 ID 与父子关系）；
3. 从「关联商品示例」列拆出标题，写入 products；
4. insert_product 会触发 auto_categorize；默认再用导出行的分类 ID 覆盖关联（更贴合源数据）。

用法（在项目根目录）::
    python scripts/import_products_auto.py --file "d:\\project1\\三级分类数据导出.txt"
    python scripts/import_products_auto.py --dry-run --file "..."
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import re
import sys
from pathlib import Path

# 保证可从项目根导入
ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

DEFAULT_EXPORT = os.environ.get(
    "IMPORT_CATALOG_TXT",
    r"d:\project1\三级分类数据导出.txt",
)

def _parse_int(s: str, default: int = 0) -> int:
    s = (s or "").strip()
    if not s:
        return default
    try:
        return int(s)
    except ValueError:
        return default


def _norm_row(raw: list[str]) -> list[str]:
    """保证至少 10 列；若示例列内含制表符则合并尾部。"""
    if len(raw) < 10:
        raw = list(raw) + [""] * (10 - len(raw))
    elif len(raw) > 10:
        raw = raw[:9] + ["\t".join(raw[9:])]
    return raw


def parse_catalog_tsv(path: Path) -> tuple[list[dict[str, str | int]], list[str]]:
    errors: list[str] = []
    rows: list[dict[str, str | int]] = []
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f, delimiter="\t")
        header = next(reader, None)
        if not header or not str(header[0]).strip().startswith("分类"):
            errors.append("第一行不是预期的表头（应以「分类ID」开头）")
        for line_no, raw in enumerate(reader, start=2):
            if not raw or not any((c or "").strip() for c in raw):
                continue
            raw = _norm_row(raw)
            rec = {
                "cat_id": _parse_int(raw[0], -1),
                "name": (raw[1] or "").strip(),
                "level": _parse_int(raw[2], 1),
                "sort_order": _parse_int(raw[3], 0),
                "parent_id": _parse_int(raw[4], 0),
                "parent_name": (raw[5] or "").strip(),
                "child_count": _parse_int(raw[6], 0),
                "spu_count": _parse_int(raw[7], 0),
                "sku_count": _parse_int(raw[8], 0),
                "examples": (raw[9] or "").strip(),
            }
            if rec["cat_id"] < 0:
                errors.append(f"第{line_no}行: 无效分类ID")
                continue
            if not rec["name"]:
                errors.append(f"第{line_no}行: 分类名称为空 (id={rec['cat_id']})")
                continue
            rec["_line"] = line_no
            rows.append(rec)
    return rows, errors


def split_example_titles(blob: str, max_titles: int) -> list[str]:
    blob = (blob or "").strip()
    if not blob or blob == "无":
        return []
    parts = re.split(r"[、，,]+", blob)
    out: list[str] = []
    for p in parts:
        t = p.strip()
        if not t or t == "无":
            continue
        out.append(t)
        if len(out) >= max_titles:
            break
    return out


def stable_product_key(platform: str, source_cat_id: int, title: str) -> tuple[str, str]:
    h = hashlib.sha256(f"{platform}\0{source_cat_id}\0{title}".encode("utf-8")).hexdigest()[:24]
    ext = f"catimp-{source_cat_id}-{h}"
    ext = ext[:100]
    url = f"https://import.local/{platform}/p/{source_cat_id}/{h}"
    return ext, url


def run_import(
    path: Path,
    platform: str,
    dry_run: bool,
    max_products: int | None,
    max_titles_per_row: int,
    prefer_export_category: bool,
    skip_products: bool,
) -> int:
    from application import create_app
    from extensions import db as sa_db
    from models.database import db as dbm
    from models.orm_models import Category, Product, ProductCategory

    rows, parse_errors = parse_catalog_tsv(path)
    for e in parse_errors:
        print(f"[parse] {e}")

    rows_sorted = sorted(rows, key=lambda r: (int(r["level"]), int(r["cat_id"])))

    stats = {
        "file_category_rows": len(rows),
        "example_titles": 0,
        "categories_upserted": 0,
        "products_insert_calls": 0,
        "products_skipped_cap": 0,
        "export_link_overrides": 0,
    }

    for r in rows:
        stats["example_titles"] += len(split_example_titles(str(r["examples"]), 99999))

    if dry_run:
        print(f"[dry-run] 文件: resolved category rows={len(rows)}, example title 条数(未截断)={stats['example_titles']}")
        print(f"[dry-run] 将按层级写入分类: level1~3 共 {len(rows)} 条（去重按 ID）")
        return 0

    app = create_app()
    with app.app_context():
        before_cat = Category.query.count()
        before_pc = ProductCategory.query.count()
        before_p = Product.query.count()

        # --- categories ---
        for r in rows_sorted:
            cid = int(r["cat_id"])
            parent = int(r["parent_id"])
            level = int(r["level"])
            sort_order = int(r["sort_order"])
            full_name = str(r["name"])
            name50 = full_name[:50]
            keywords = full_name[:8000]

            row = sa_db.session.get(Category, cid)
            if row:
                row.parent_id = parent
                row.level = level
                row.name = name50
                row.keywords = keywords
                row.sort_order = sort_order
            else:
                sa_db.session.add(
                    Category(
                        id=cid,
                        parent_id=parent,
                        level=level,
                        name=name50,
                        keywords=keywords,
                        sort_order=sort_order,
                    )
                )
            stats["categories_upserted"] += 1
        sa_db.session.commit()

        if skip_products:
            after_cat = Category.query.count()
            after_pc = ProductCategory.query.count()
            print("--- 完成（仅分类，已跳过商品） ---")
            print(f"categories 表行数: {before_cat} -> {after_cat}")
            print(f"product_categories 表行数: {before_pc} -> {after_pc}")
            print(f"本次处理分类行(upsert 次数): {stats['categories_upserted']}")
            return 0

        # --- products from examples ---
        remaining = max_products if max_products is not None else 10**9
        for r in rows:
            if remaining <= 0:
                break
            cid = int(r["cat_id"])
            titles = split_example_titles(str(r["examples"]), max_titles_per_row)
            for title in titles:
                if remaining <= 0:
                    stats["products_skipped_cap"] += 1
                    break
                ext_id, purl = stable_product_key(platform, cid, title)
                payload = {
                    "platform": platform,
                    "product_id": ext_id,
                    "title": title[:500],
                    "main_image": None,
                    "shop_name": None,
                    "product_url": purl[:1000],
                }
                pid = dbm.insert_product(payload)
                stats["products_insert_calls"] += 1
                if pid and prefer_export_category:
                    dbm.replace_product_category_links(pid, [{"id": cid, "score": 0.99}])
                    stats["export_link_overrides"] += 1
                remaining -= 1

        after_cat = Category.query.count()
        after_pc = ProductCategory.query.count()
        after_p = Product.query.count()

        print("--- 导入完成 ---")
        print(f"文件分类数据行: {stats['file_category_rows']}")
        print(f"示例标题总数(拆分数、未应用 per-row 上限): {stats['example_titles']}")
        print(f"分类 upsert 次数: {stats['categories_upserted']}")
        print(f"商品 insert_product 调用次数: {stats['products_insert_calls']}")
        if stats["products_skipped_cap"]:
            print(f"因 --max-products 截断跳过的示例条数: {stats['products_skipped_cap']}")
        print(f"按导出分类 ID 覆盖关联次数: {stats['export_link_overrides']}")
        print(f"categories 表行数: {before_cat} -> {after_cat}")
        print(f"products 表行数: {before_p} -> {after_p}")
        print(f"product_categories 表行数: {before_pc} -> {after_pc}")

        # 抽查：近期导入的 3 条商品及其分类路径
        from services.categorization_service import _load_category_maps, _path_label

        _, by_id, _ch = _load_category_maps()
        recent = (
            Product.query.filter_by(platform=platform)
            .order_by(Product.id.desc())
            .limit(3)
            .all()
        )
        if recent:
            print("--- 抽查(最新 3 条，平台=%s) ---" % platform)
            for p in recent:
                links = ProductCategory.query.filter_by(product_id=p.id).all()
                paths = []
                for lk in links[:3]:
                    if int(lk.category_id) in by_id:
                        paths.append(_path_label(int(lk.category_id), by_id))
                print(f"  id={p.id} title={p.title[:60]!r} -> {' | '.join(paths) or '(无关联)'}")

    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="从三级分类 TSV 导入 categories + 示例商品并打标")
    ap.add_argument("--file", dest="file", default=DEFAULT_EXPORT, help="导出 txt/tsv 路径")
    ap.add_argument(
        "--platform",
        default="catalog_import",
        help="写入 products.platform（默认 catalog_import）",
    )
    ap.add_argument("--dry-run", action="store_true", help="只解析统计，不写库")
    ap.add_argument(
        "--max-products",
        type=int,
        default=None,
        help="最多导入多少条示例商品（默认不限制）",
    )
    ap.add_argument(
        "--max-titles-per-row",
        type=int,
        default=40,
        help="每行「关联商品示例」最多拆成几条标题（默认 40）",
    )
    ap.add_argument(
        "--no-export-category-override",
        action="store_true",
        help="仅用 auto_categorize 结果，不用导出行的分类 ID 覆盖 product_categories",
    )
    ap.add_argument(
        "--categories-only",
        action="store_true",
        help="只写入/更新 categories，不导入商品",
    )
    args = ap.parse_args()
    path = Path(args.file)
    if not path.is_file():
        print(f"文件不存在: {path}", file=sys.stderr)
        return 1
    return run_import(
        path,
        platform=args.platform,
        dry_run=args.dry_run,
        max_products=args.max_products,
        max_titles_per_row=args.max_titles_per_row,
        prefer_export_category=not args.no_export_category_override,
        skip_products=args.categories_only,
    )


if __name__ == "__main__":
    raise SystemExit(main())
