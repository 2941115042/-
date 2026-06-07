"""清空指定站内商品 id 的 price_history 与对应 price_history_external（按平台 SKU）。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "backend"))
sys.path.insert(0, str(_ROOT))

from application import create_app  # noqa: E402
from extensions import db  # noqa: E402
from models.orm_models import PriceHistory, PriceHistoryExternal, Product  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("product_id", type=int, help="products.id（详情页 /product/<id>）")
    args = ap.parse_args()
    pid = args.product_id

    app = create_app()
    with app.app_context():
        p = db.session.get(Product, pid)
        if not p:
            print("ERROR: Product id", pid, "not found")
            sys.exit(1)
        ext_id = (p.external_product_id or "").strip()
        plat = (p.platform or "").strip()
        n_ph = PriceHistory.query.filter_by(product_id=pid).delete(
            synchronize_session=False
        )
        n_pe = 0
        if ext_id and plat:
            n_pe = PriceHistoryExternal.query.filter_by(
                product_id=ext_id, platform=plat
            ).delete(synchronize_session=False)
        db.session.commit()
        print("OK product", pid, "title:", (p.title or "")[:80])
        print("  platform_sku=", ext_id, "platform=", plat)
        print("  deleted price_history:", n_ph)
        print("  deleted price_history_external:", n_pe)


if __name__ == "__main__":
    main()
