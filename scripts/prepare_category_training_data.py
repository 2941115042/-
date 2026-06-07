#!/usr/bin/env python3
"""
从 product_categories + categories 导出 BERT 微调样本（标题 -> 三级分类 id）。

只使用 match_score 高于阈值、且分类为 level=3 的关联；每个商品保留置信度最高的一条。

输出：
  data/category_train.tsv   两列：category_id\\ttitle（无表头）
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

DEFAULT_OUT = ROOT / "data" / "category_train.tsv"


def main() -> int:
    ap = argparse.ArgumentParser(description="导出 BERT 分类训练 TSV")
    ap.add_argument("--min-score", type=float, default=0.8, help="最低 match_score")
    ap.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUT,
        help="输出 TSV 路径",
    )
    args = ap.parse_args()

    from application import create_app
    from extensions import db as sa_db

    app = create_app()
    args.output.parent.mkdir(parents=True, exist_ok=True)

    sql = text(
        """
        SELECT p.id AS product_id, p.title, pc.category_id, pc.match_score
        FROM products p
        INNER JOIN product_categories pc ON pc.product_id = p.id
        INNER JOIN categories c ON c.id = pc.category_id
        WHERE pc.match_score >= :min_score
          AND c.level = 3
          AND CHAR_LENGTH(TRIM(COALESCE(p.title, ''))) > 0
        """
    )

    with app.app_context():
        rows = sa_db.session.execute(sql, {"min_score": args.min_score}).mappings().all()

    best: dict[int, tuple[float, int, str]] = {}
    for r in rows:
        pid = int(r["product_id"])
        title = (r["title"] or "").strip().replace("\t", " ").replace("\r", " ").replace("\n", " ")
        if not title:
            continue
        cid = int(r["category_id"])
        sc = float(r["match_score"] or 0)
        if pid not in best or sc > best[pid][0]:
            best[pid] = (sc, cid, title)

    cat_counts: dict[int, int] = defaultdict(int)
    written = 0
    with args.output.open("w", encoding="utf-8", newline="\n") as f:
        for _pid, (_sc, cid, title) in sorted(best.items()):
            f.write(f"{cid}\t{title}\n")
            cat_counts[cid] += 1
            written += 1

    n_labels = len(cat_counts)
    print(f"商品数(去重后): {written}")
    print(f"叶子类目数(标签种类): {n_labels}")
    print(f"已写入: {args.output}")
    if n_labels < 2:
        print("警告: 标签种类少于 2，无法训练分类模型。", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
