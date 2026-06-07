"""Print sample jingdong main_image from DB (run from project root)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for p in (ROOT / "backend", ROOT):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

from sqlalchemy import text

from application import create_app
from extensions import db

app = create_app()
with app.app_context():
    rows = db.session.execute(
        text(
            "SELECT id, title, main_image, platform, CHAR_LENGTH(main_image) AS ml "
            "FROM products WHERE platform = 'jingdong' LIMIT 10"
        )
    ).fetchall()
    print("count", len(rows))
    for r in rows:
        m = r._mapping
        print("---")
        print("id", m["id"])
        print("title", (m["title"] or "")[:60])
        print("main_image repr:", repr(m["main_image"]))
        print("char_length", m["ml"])
