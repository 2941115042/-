#!/usr/bin/env python3
"""将「保健心理类书籍」叶子的 keywords 设为可匹配的细词（原常为路径串，不利打分）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

NEW_KW = (
    "心理学,心理学科,心理咨询,心理健康,心理自助,精神卫生,身心障碍,情绪管理,"
    "抑郁,焦虑,睡眠,减压,心理疏导,通俗心理学,心理治疗,认知,人际心理,社会心理"
)

TARGET_IDS = (3,)  # 保健心理类书籍；若你以后迁移 id，改此处或改成按 name 查


def main() -> int:
    from application import create_app
    from extensions import db as sa_db
    from models.orm_models import Category

    app = create_app()
    with app.app_context():
        for cid in TARGET_IDS:
            row = sa_db.session.get(Category, cid)
            if not row:
                print("missing category id=%s" % cid)
                continue
            old = (row.keywords or "")[:80]
            row.keywords = NEW_KW
            print("[OK] id=%s name=%r keywords was: %s..." % (cid, row.name, old))
        sa_db.session.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
