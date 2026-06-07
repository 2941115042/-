"""一次性：确保 categories.listing_domain 列存在（与 ORM / init_db 一致）。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)


def main() -> int:
    from application import create_app
    from extensions import db
    from sqlalchemy import text

    app = create_app()
    with app.app_context():
        try:
            db.session.execute(
                text(
                    "ALTER TABLE categories ADD COLUMN listing_domain VARCHAR(32) NULL "
                    "COMMENT '上架域 fresh_produce/book/gaming 等，空则按路径推断'"
                )
            )
            db.session.commit()
            print("[OK] Added categories.listing_domain")
        except Exception as e:
            db.session.rollback()
            err = str(e)
            if "1060" in err or "Duplicate column" in err:
                print("[OK] categories.listing_domain already exists")
            else:
                raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
