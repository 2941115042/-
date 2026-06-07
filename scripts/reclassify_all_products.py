#!/usr/bin/env python3
"""
用当前 categorization 策略批量重算 product_categories。

venv\\Scripts\\python.exe scripts\\reclassify_all_products.py
venv\\Scripts\\python.exe scripts\\reclassify_all_products.py --dry-run --limit 500
venv\\Scripts\\python.exe scripts\\reclassify_all_products.py --min-id 9500   # 断点续跑：仅 id 更大的商品

BERT/镜像（可选）: set HF_ENDPOINT=https://hf-mirror.com
向量回退（可选）: set EPC_USE_BERT_EMBED_FALLBACK=1
超长标题（可选）: set EPC_CLASSIFY_TITLE_MAX_CHARS=4096  # 避免关键词扫描卡死
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import traceback
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)


def _configure_stdio_utf8() -> None:
    """减轻 Windows PowerShell 下中文进度乱码；失败则忽略。"""
    for stream in (sys.stdout, sys.stderr):
        if stream is None:
            continue
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main() -> int:
    ap = argparse.ArgumentParser(description="批量重算商品分类关联")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument(
        "--min-id",
        type=int,
        default=None,
        help="仅处理 Product.id 大于该值的商品（用于中断后续跑，不重复已处理的前面 id）",
    )
    ap.add_argument(
        "--platform",
        default="",
        help="仅处理指定 platform（空为全部）",
    )
    ap.add_argument(
        "--errors-log",
        default=str(ROOT / "reports" / "reclassify_errors.log"),
        help="单条分类异常时追加写入此日志（仍继续后续商品）",
    )
    ap.add_argument(
        "--round",
        type=int,
        default=None,
        metavar="N",
        help="回合编号；若指定则向 reports/reclassify_round_summary.jsonl 追加一行汇总 JSON",
    )
    args = ap.parse_args()

    _configure_stdio_utf8()
    logging.basicConfig(level=logging.WARNING)

    from application import create_app
    from models.database import db as dbm
    from models.orm_models import Product
    from services.categorization_service import _load_category_maps, auto_categorize_product

    print("=" * 60)
    print("智比购 · 商品分类清洗")
    print("=" * 60)

    app = create_app()
    with app.app_context():
        q = Product.query.order_by(Product.id.asc())
        if args.min_id is not None:
            q = q.filter(Product.id > int(args.min_id))
        if args.platform.strip():
            q = q.filter_by(platform=args.platform.strip())
        if args.limit:
            q = q.limit(args.limit)
        rows = q.all()
        n = len(rows)
        print(f"开始处理：共 {n} 条商品（dry_run={args.dry_run}，min_id={args.min_id}）\n")
        print(
            "提示：「Loading weights 100%」仅表示向量模型加载完成；"
            "随后会静默逐条分类。进度每 100 条打印一次。\n",
            flush=True,
        )
        _load_category_maps()
        print("已加载类目树到内存（避免对每条商品重复全表扫描）。\n", flush=True)
        path_counter: Counter[str] = Counter()
        linked = 0
        no_match = 0
        err_write = 0
        err_path = Path(args.errors_log)
        err_path.parent.mkdir(parents=True, exist_ok=True)
        for i, p in enumerate(rows):
            t_loop = time.perf_counter()
            title = (p.title or "").strip()
            plat = (p.platform or "").strip()
            try:
                matches = auto_categorize_product(title, plat)
            except Exception as exc:  # noqa: BLE001 — 批量任务必须单条容错
                err_write += 1
                matches = []
                line = (
                    f"{time.strftime('%Y-%m-%d %H:%M:%S')} "
                    f"id={p.id} platform={plat!r} err={type(exc).__name__}: {exc}\n"
                    f"{traceback.format_exc()}\n---\n"
                )
                try:
                    err_path.open("a", encoding="utf-8").write(line)
                except OSError:
                    pass
                print(f"  [err] id={p.id} {type(exc).__name__}（详情见 {err_path}）", flush=True)
            elapsed = time.perf_counter() - t_loop
            if elapsed > 20.0:
                print(
                    f"  [warn] 本条耗时 {elapsed:.1f}s id={p.id} title={title[:60]!r}…",
                    flush=True,
                )
            top = matches[0] if matches else None
            if top and top.get("path"):
                path_counter[str(top["path"])] += 1
            if matches:
                linked += 1
            else:
                no_match += 1
            if args.dry_run:
                if i < 8:
                    print(f"  id={p.id} title={title[:48]!r} -> {top}", flush=True)
                continue
            try:
                dbm.replace_product_category_links(p.id, matches)
            except Exception as exc:  # noqa: BLE001
                err_write += 1
                line = (
                    f"{time.strftime('%Y-%m-%d %H:%M:%S')} "
                    f"id={p.id} DB err={type(exc).__name__}: {exc}\n{traceback.format_exc()}\n---\n"
                )
                try:
                    err_path.open("a", encoding="utf-8").write(line)
                except OSError:
                    pass
                print(f"  [err] id={p.id} 写库失败 {type(exc).__name__}", flush=True)
            if (i + 1) % 100 == 0 or (i + 1) == n:
                print(f"  … 已处理 {i + 1}/{n}（末条商品 id={p.id}）", flush=True)
        print("\n" + "=" * 60)
        print("分类分布 Top 20（按每条商品的首条匹配累计）")
        print("=" * 60)
        for path, cnt in path_counter.most_common(20):
            print(f"  {cnt:5d}  {path}")
        print("\n" + "=" * 60)
        print("汇总")
        print("=" * 60)
        print(f"  总商品数: {n}")
        print(f"  有匹配建议: {linked}")
        print(f"  无匹配: {no_match}")
        print(f"  异常条数(已跳过并记日志): {err_write}")
        if args.dry_run:
            print("\n（dry-run：未写入数据库）")
        else:
            print("\n分类完成，已写入 product_categories。")
        if args.round is not None:
            summary_path = ROOT / "reports" / "reclassify_round_summary.jsonl"
            summary_path.parent.mkdir(parents=True, exist_ok=True)
            top20 = [{"path": p, "count": c} for p, c in path_counter.most_common(20)]
            rec = {
                "round": int(args.round),
                "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                "dry_run": bool(args.dry_run),
                "min_id": args.min_id,
                "platform": (args.platform or "").strip() or None,
                "total": n,
                "linked": linked,
                "no_match": no_match,
                "errors_logged": err_write,
                "top_paths": top20,
            }
            with summary_path.open("a", encoding="utf-8") as sf:
                sf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"  回合汇总已追加 → {summary_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
