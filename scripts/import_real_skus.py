#!/usr/bin/env python3
"""
从「商品SKU全量导出」TSV 导入真实 SKU：写入 products、price_history，并打 product_categories。

分类打标策略（重要）：
    导出里经常出现「分类 ID / 路径」与「商品标题」不一致（数据源错标）。
    仅在「分类名称」与标题可信匹配时，才使用导出中的分类 ID / 分类路径 覆盖关联；否则只保留
    insert_product 触发的 auto_categorize 结果。

用法（项目根目录）::
    venv\\Scripts\\python.exe scripts/import_real_skus.py --file "D:\\project1\\商品SKU全量导出.txt"
    venv\\Scripts\\python.exe scripts/import_real_skus.py --dry-run --file "..."
    venv\\Scripts\\python.exe scripts/import_real_skus.py --max-rows 100 --file "..."
    venv\\Scripts\\python.exe scripts/import_real_skus.py --relink-only --file "..."   # 只重算已存在 SKU 的分类关联
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

DEFAULT_FILE = os.environ.get(
    "IMPORT_SKU_TXT",
    r"D:\project1\商品SKU全量导出.txt",
)

# 与站内 crawl / 路由一致
PLATFORM_ALIASES = {
    "jd": "jingdong",
    "jingdong": "jingdong",
    "taobao": "taobao",
    "pdd": "pinduoduo",
    "pinduoduo": "pinduoduo",
    "suning": "suning",
}

# 过短或过泛的「分类名称」容易在标题中误匹配，不信任导出分类
_BLOCKED_CATEGORY_NAMES = frozenset(
    {
        "图书",
        "文具",
        "办公",
        "数码",
        "家电",
        "食品",
        "女装",
        "男装",
        "手机",
        "电脑",
        "用品",
        "配件",
        "服饰",
        "运动",
        "美妆",
        "护肤",
        "游戏",
        "文娱",
        "家居",
        "母婴",
        "箱包",
        "鞋靴",
    }
)


def _safe_int(s: str, default: int = 0) -> int:
    s = (s or "").strip()
    if not s:
        return default
    try:
        return int(s)
    except ValueError:
        return default


def normalize_platform(raw: str) -> str:
    p = (raw or "").strip().lower()
    return PLATFORM_ALIASES.get(p, p or "jingdong")


def _parse_decimal(s: str) -> Decimal | None:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def split_category_path(path_str: str) -> list[str]:
    return [p.strip() for p in re.split(r"[>＞]", path_str or "") if p.strip()]


def trust_export_category(row: dict[str, str], title: str, *, always_trust: bool) -> bool:
    """
    是否采信导出文件中的分类 ID / 路径来覆盖 product_categories。
    默認要求「分类名称」完整出现在标题中且非泛化词，避免源站/爬虫错标（如标题为考研书而分类为保健心理类书籍）。
    """
    if always_trust:
        return True
    cat_name = (row.get("分类名称") or "").strip()
    title = title or ""
    if not cat_name or cat_name in _BLOCKED_CATEGORY_NAMES:
        return False
    if len(cat_name) < 4:
        return False
    return cat_name in title


def resolve_trusted_category_id(
    row: dict[str, str],
    cpath: str,
    path_cache: dict[str, int | None],
    stats: dict[str, int],
) -> int | None:
    """优先使用导出「分类ID」（若库中已有该主键），否则按路径 ensure。"""
    from extensions import db as sa_db
    from models.orm_models import Category

    file_cid = _safe_int(row.get("分类ID", ""), 0)
    if file_cid > 0 and sa_db.session.get(Category, file_cid) is not None:
        return file_cid
    if cpath:
        return ensure_category_path(cpath, path_cache, stats)
    return None


def ensure_category_path(
    path_str: str,
    path_cache: dict[str, int | None],
    stats: dict[str, int],
) -> int | None:
    """按「一级>二级>三级」创建或复用分类，返回叶子 category id。"""
    if path_str in path_cache:
        return path_cache[path_str]

    from extensions import db as sa_db
    from models.orm_models import Category

    parts = split_category_path(path_str)
    if not parts:
        path_cache[path_str] = None
        return None

    parent_id = 0
    leaf_id: int | None = None
    for level, pname in enumerate(parts, start=1):
        name50 = pname[:50]
        row = Category.query.filter_by(
            parent_id=parent_id, level=level, name=name50
        ).first()
        if row is None:
            kw = ">".join(parts[:level])
            row = Category(
                parent_id=parent_id,
                level=level,
                name=name50,
                keywords=(kw if len(kw) > len(name50) else pname)[:8000],
                sort_order=0,
            )
            sa_db.session.add(row)
            sa_db.session.flush()
            stats["categories_created"] += 1
        leaf_id = row.id
        parent_id = row.id

    path_cache[path_str] = leaf_id
    return leaf_id


def row_to_payload(row: dict[str, str], line_no: int) -> tuple[dict[str, Any] | None, str | None]:
    """转为 insert_product / insert_price_history 所需字段。错误时返回 (None, message)。"""
    platform = normalize_platform(row.get("platform", ""))
    ext = (row.get("平台商品ID") or "").strip()
    title = (row.get("商品标题") or "").strip()
    url = (row.get("商品链接") or "").strip()
    shop = (row.get("店铺信息") or "").strip()

    if not ext:
        return None, f"第{line_no}行: 缺少平台商品ID"
    if not title:
        return None, f"第{line_no}行: 缺少商品标题"
    if not url:
        return None, f"第{line_no}行: 缺少商品链接"

    sku_img = (row.get("SKU主图URL") or "").strip()
    spu_img = (row.get("SPU主图URL") or "").strip()
    main_image = sku_img or spu_img
    if main_image:
        main_image = main_image[:500]

    price_cur = _parse_decimal(row.get("当前价", ""))
    price_coupon = _parse_decimal(row.get("券后价", ""))
    price_hist = _parse_decimal(row.get("历史最低价", ""))

    # 与需求一致：price=当前价，original_price=历史最低价；券后差额记入 discount
    price_val = price_cur
    orig_val = price_hist
    discount_val = None
    if price_cur is not None and price_coupon is not None and price_coupon < price_cur:
        try:
            discount_val = price_cur - price_coupon
        except Exception:
            pass

    payload: dict[str, Any] = {
        "platform": platform,
        "product_id": ext[:100],
        "title": title[:500],
        "main_image": main_image or None,
        "shop_name": (shop[:200] if shop else None),
        "product_url": url[:1000],
        "_price_row": {
            "price": price_val,
            "original_price": orig_val if orig_val is not None else price_cur,
            "discount": discount_val,
        },
    }
    return payload, None


def run(
    path: Path,
    dry_run: bool,
    max_rows: int | None,
    skip_categories: bool,
    always_trust: bool,
    relink_only: bool,
) -> int:
    required = (
        "分类路径",
        "商品标题",
        "商品链接",
        "platform",
        "平台商品ID",
    )
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter="\t")
        if not reader.fieldnames:
            print("文件无表头", file=sys.stderr)
            return 1
        header = [h.strip() if h else h for h in reader.fieldnames]
        missing = [c for c in required if c not in reader.fieldnames]
        if missing:
            print(f"缺少必要列: {missing}；实际表头: {header[:15]}...", file=sys.stderr)
            return 1

        rows: list[dict[str, str]] = []
        for i, raw in enumerate(reader):
            if max_rows is not None and i >= max_rows:
                break
            # 统一 strip 键值
            row = {((k or "").strip()): ((v or "").strip()) for k, v in raw.items()}
            rows.append(row)

    stats = {
        "rows": len(rows),
        "products_imported": 0,
        "prices_written": 0,
        "price_skipped": 0,
        "categories_created": 0,
        "path_link_overrides": 0,
        "auto_category_only": 0,
        "errors": 0,
    }

    uniq_paths = {r.get("分类路径", "").strip() for r in rows if r.get("分类路径", "").strip()}
    print(f"读取 {stats['rows']} 行（上限: {max_rows or '无'}），分类路径去重 {len(uniq_paths)} 条")

    sample = min(5000, len(rows))
    trust_n = sum(
        1
        for r in rows[:sample]
        if trust_export_category(r, (r.get("商品标题") or "").strip(), always_trust=always_trust)
    )
    print(
        f"标题与导出「分类名称」可信匹配（抽样前 {sample} 行）: {trust_n} 行"
        + ("；已开启 --always-trust-export-category，将全部采信导出分类" if always_trust else "")
    )

    if dry_run:
        p0, err = row_to_payload(rows[0], 2) if rows else (None, "无数据行")
        if err:
            print(f"[dry-run] 首行校验: {err}")
        else:
            pr = p0["_price_row"] if p0 else {}
            print(
                "[dry-run] 首行样例: platform=%s product_id=%s price=%s original=%s title=%s..."
                % (
                    p0.get("platform"),
                    p0.get("product_id"),
                    pr.get("price"),
                    pr.get("original_price"),
                    (p0.get("title") or "")[:48],
                )
            )
        if relink_only:
            print("[dry-run] relink-only：将仅更新已存在商品的 product_categories（不写 products / 价格）")
        return 0

    from application import create_app
    from models.database import db as dbm
    from models.orm_models import Category, Product, ProductCategory
    from services.categorization_service import apply_categories_to_product

    app = create_app()
    path_cache: dict[str, int | None] = {}
    with app.app_context():
        before_cat = Category.query.count()
        before_p = Product.query.count()

        if relink_only:
            relink_stats = {
                "relink_rows": 0,
                "relink_export_cat": 0,
                "relink_auto_only": 0,
                "relink_missing_product": 0,
            }
            for idx, row in enumerate(rows):
                platform = normalize_platform(row.get("platform", ""))
                ext = (row.get("平台商品ID") or "").strip()[:100]
                if not ext:
                    continue
                p = Product.query.filter_by(
                    platform=platform, external_product_id=ext
                ).first()
                if not p:
                    relink_stats["relink_missing_product"] += 1
                    continue
                relink_stats["relink_rows"] += 1
                title = (p.title or "").strip()
                cpath = (row.get("分类路径") or "").strip()
                trusted = trust_export_category(row, title, always_trust=always_trust)
                leaf_id = None
                if not skip_categories and trusted:
                    leaf_id = resolve_trusted_category_id(row, cpath, path_cache, stats)
                if leaf_id is not None:
                    dbm.replace_product_category_links(
                        p.id, [{"id": leaf_id, "score": 0.99}]
                    )
                    relink_stats["relink_export_cat"] += 1
                else:
                    apply_categories_to_product(p.id, title, platform)
                    relink_stats["relink_auto_only"] += 1
                if (idx + 1) % 500 == 0:
                    print(f"  … relink 已处理 {idx + 1}/{stats['rows']}")

            after_cat = Category.query.count()
            after_pc = ProductCategory.query.count()
            print("--- relink-only 完成 ---")
            print(f"匹配到商品行数: {relink_stats['relink_rows']}")
            print(f"使用导出分类打标: {relink_stats['relink_export_cat']}")
            print(f"仅用自动分类: {relink_stats['relink_auto_only']}")
            print(f"未找到商品(SKU 未入库): {relink_stats['relink_missing_product']}")
            print(f"新建分类节点数: {stats['categories_created']}")
            print(f"categories: {before_cat} -> {after_cat}")
            print(f"product_categories(当前总行数): {after_pc}")
            return 0

        for idx, row in enumerate(rows):
            line_no = idx + 2
            payload, err = row_to_payload(row, line_no)
            if err:
                stats["errors"] += 1
                if stats["errors"] <= 20:
                    print(err, file=sys.stderr)
                continue

            title_for_trust = (row.get("商品标题") or "").strip()
            cpath = (row.get("分类路径") or "").strip()
            trusted = trust_export_category(row, title_for_trust, always_trust=always_trust)
            leaf_id: int | None = None
            if not skip_categories and trusted:
                leaf_id = resolve_trusted_category_id(row, cpath, path_cache, stats)

            pdata = {k: v for k, v in payload.items() if not k.startswith("_")}
            price_blob = payload["_price_row"]
            pid = dbm.insert_product(pdata)
            stats["products_imported"] += 1

            if leaf_id is not None:
                dbm.replace_product_category_links(pid, [{"id": leaf_id, "score": 0.99}])
                stats["path_link_overrides"] += 1
            else:
                stats["auto_category_only"] += 1

            if price_blob.get("price") is not None:
                ok = dbm.insert_price_history(
                    pid,
                    {
                        "price": float(price_blob["price"]),
                        "original_price": float(price_blob["original_price"])
                        if price_blob.get("original_price") is not None
                        else None,
                        "discount": float(price_blob["discount"])
                        if price_blob.get("discount") is not None
                        else None,
                    },
                    record_date=date.today(),
                )
                if ok:
                    stats["prices_written"] += 1
                else:
                    stats["errors"] += 1
            else:
                stats["price_skipped"] += 1

            if (idx + 1) % 500 == 0:
                print(f"  … 已处理 {idx + 1}/{stats['rows']}")

        after_cat = Category.query.count()
        after_p = Product.query.count()
        after_pc = ProductCategory.query.count()

        print("--- 完成 ---")
        print(f"成功调用 import 行数(有效): {stats['products_imported']}")
        print(f"新建分类节点数(估算): {stats['categories_created']}")
        print(f"按导出分类打标(可信): {stats['path_link_overrides']}")
        print(f"仅自动分类(导出与标题不匹配或未采信): {stats['auto_category_only']}")
        print(f"写入价格记录: {stats['prices_written']}（跳过无售价: {stats['price_skipped']}）")
        print(f"解析/入库错误行(含价格失败): {stats['errors']}")
        print(f"categories: {before_cat} -> {after_cat}")
        print(f"products: {before_p} -> {after_p}")
        print(f"product_categories(当前总行数): {after_pc}")

    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="导入商品SKU全量导出 TSV")
    ap.add_argument("--file", default=DEFAULT_FILE, help="TSV 路径")
    ap.add_argument("--dry-run", action="store_true", help="只解析校验，不写库")
    ap.add_argument("--max-rows", type=int, default=None, help="只导入前 N 条")
    ap.add_argument(
        "--skip-categories",
        action="store_true",
        help="不根据导出创建/解析分类；不打导出分类（insert 后仅自动分类）",
    )
    ap.add_argument(
        "--always-trust-export-category",
        action="store_true",
        help="始终采信导出文件中的分类 ID/路径（旧逻辑；源站错标时会误分类）",
    )
    ap.add_argument(
        "--relink-only",
        action="store_true",
        help="仅对已存在的商品按本脚本规则重算 product_categories（不写商品与价格）",
    )
    args = ap.parse_args()
    path = Path(args.file)
    if not path.is_file():
        print(f"文件不存在: {path}", file=sys.stderr)
        return 1
    return run(
        path,
        dry_run=args.dry_run,
        max_rows=args.max_rows,
        skip_categories=args.skip_categories,
        always_trust=args.always_trust_export_category,
        relink_only=args.relink_only,
    )


if __name__ == "__main__":
    raise SystemExit(main())
