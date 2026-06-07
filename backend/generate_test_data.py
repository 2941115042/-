"""在数据库中写入演示商品与价格记录（需在仓库根目录执行 ``python generate_test_data.py``）。

默认从 ``data/demo_seed_products.json`` 加载约 24 条真实口红/唇釉类商品（由项目库导出），
覆盖淘宝、京东、苏宁等平台，便于搜索、比价与详情图表演示。
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_BACKEND = Path(__file__).resolve().parent
sys.path[:0] = [str(_BACKEND), str(_ROOT)]

from application import create_app
from models.database import db

_SEED_FILE = _ROOT / "data" / "demo_seed_products.json"


def _load_samples() -> list[dict]:
    env_path = os.getenv("DEMO_SEED_PATH", "").strip()
    path = Path(env_path) if env_path else _SEED_FILE
    if not path.is_file():
        print(f"未找到种子文件 {path}，请确认附件中包含 data/demo_seed_products.json")
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw:
        print(f"种子文件为空或格式错误: {path}")
        return []
    return raw


def main() -> None:
    app = create_app()
    with app.app_context():
        if not db.connect():
            print("数据库连接失败，请先配置 .env 并运行 init_db.py。")
            return

        samples = _load_samples()
        if not samples:
            return

        print(f"从 {_SEED_FILE.name} 写入 {len(samples)} 条演示商品…")
        ok = 0
        for s in samples:
            pid = db.insert_product(
                {
                    "platform": s["platform"],
                    "product_id": str(s["product_id"]),
                    "title": s["title"],
                    "main_image": s.get("main_image") or "",
                    "shop_name": s.get("shop_name") or "",
                    "product_url": s.get("product_url") or "",
                }
            )
            if not pid:
                continue
            prices = s.get("prices") or []
            if not prices:
                continue
            for pr in prices:
                days_ago = int(pr.get("days_ago") or 0)
                record_date = date.today() - timedelta(days=days_ago)
                db.insert_price_history(
                    pid,
                    {
                        "price": pr["price"],
                        "original_price": pr.get("original_price"),
                        "discount": pr.get("discount") or 0,
                        "sales_volume": pr.get("sales_volume") or "",
                        "good_rate": pr.get("good_rate") or "",
                    },
                    record_date,
                )
            ok += 1
            title_preview = (s.get("title") or "")[:28]
            print(f"  + {s['platform']} id={pid} {title_preview}…")

        print(f"完成，共写入 {ok} 条商品（含价格历史）。")


if __name__ == "__main__":
    main()
