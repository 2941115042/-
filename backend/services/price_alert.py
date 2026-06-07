"""订阅目标价等价格提醒（可扩展为邮件 / 推送 / 定时任务）。"""
from __future__ import annotations

import logging
from decimal import Decimal

from sqlalchemy import select

from extensions import db
from models.orm_models import Subscription

logger = logging.getLogger(__name__)


def _latest_price_subquery(product_id: int) -> Decimal | None:
    from models.orm_models import PriceHistory

    row = db.session.scalar(
        select(PriceHistory)
        .where(PriceHistory.product_id == product_id)
        .order_by(PriceHistory.record_date.desc())
        .limit(1)
    )
    return row.price if row else None


def check_price_alerts() -> list[str]:
    """
    扫描所有启用目标价的订阅，若当前价不高于目标价则收集提示文案。
    适合由定时任务或管理脚本调用；Web 层可在订阅列表展示状态而不反复 flash。
    """
    hints: list[str] = []
    try:
        subs = db.session.scalars(
            select(Subscription).where(
                Subscription.notify_on_target.is_(True),
                Subscription.target_price.isnot(None),
            )
        ).all()
        for s in subs:
            lp = _latest_price_subquery(s.product_id)
            if lp is None or s.target_price is None:
                continue
            if float(lp) <= float(s.target_price):
                title = (s.product.title if s.product else "")[:32]
                hints.append(
                    f"「{title}」当前 ¥{float(lp):.2f} 已达目标价 ¥{float(s.target_price):.2f}"
                )
    except Exception as exc:
        logger.warning("check_price_alerts: %s", exc)
    return hints
