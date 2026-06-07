"""Subscription price refresh from database (after login)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from extensions import db
from models.orm_models import PriceHistory, Product, Subscription


def _latest_price(product_id: int) -> Decimal | None:
    row = db.session.scalar(
        select(PriceHistory)
        .where(PriceHistory.product_id == product_id)
        .order_by(PriceHistory.record_date.desc())
        .limit(1)
    )
    return row.price if row else None


def refresh_subscriptions_for_user(user_id: int) -> int:
    """Compare latest DB price to stored last_price; update direction. Returns count."""
    subs = db.session.scalars(
        select(Subscription).where(Subscription.user_id == user_id)
    ).all()
    updated = 0
    for s in subs:
        new_p = _latest_price(s.product_id)
        if new_p is None:
            continue
        new_f = float(new_p)
        if s.last_price is not None:
            old_f = float(s.last_price)
            if new_f < old_f - 1e-6:
                s.last_direction = "down"
            elif new_f > old_f + 1e-6:
                s.last_direction = "up"
            else:
                s.last_direction = "same"
        s.last_price = new_p
        s.last_check_at = datetime.now()
        updated += 1
    if subs:
        db.session.commit()
    return updated


def _price_changed(a: Decimal | None, b: Decimal | None) -> bool:
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) > 1e-6


def count_subscription_price_alerts(user_id: int) -> int:
    """订阅商品相对用户上次已读价（last_notified_price）是否有变化；用于导航角标。"""
    subs = db.session.scalars(
        select(Subscription).where(Subscription.user_id == user_id)
    ).all()
    n = 0
    for s in subs:
        lp = _latest_price(s.product_id)
        if lp is None:
            continue
        ref = s.last_notified_price
        if ref is None:
            ref = s.last_price
        if ref is None:
            continue
        if _price_changed(lp, ref):
            n += 1
    return n


def acknowledge_subscription_price_alerts(user_id: int) -> None:
    """进入订阅页时标记已读：将 last_notified_price 同步为当前库内最新价。"""
    subs = db.session.scalars(
        select(Subscription).where(Subscription.user_id == user_id)
    ).all()
    touched = False
    for s in subs:
        lp = _latest_price(s.product_id)
        if lp is None:
            continue
        s.last_notified_price = lp
        touched = True
        db.session.commit()


def subscribe_product(
    user_id: int,
    product_id: int,
    keyword: str,
    target_price: Decimal | None = None,
) -> tuple[bool, str | None]:
    product = db.session.get(Product, product_id)
    if not product:
        return False, "商品不存在"
    kw = (keyword or "").strip()
    if not kw:
        return False, "需要搜索关键词以便跨平台比价"
    existing = db.session.scalar(
        select(Subscription).where(
            Subscription.user_id == user_id,
            Subscription.product_id == product_id,
        )
    )
    if existing:
        existing.keyword = kw
        if target_price is not None:
            existing.target_price = target_price
        lp = _latest_price(product_id)
        if lp is not None:
            existing.last_price = lp
            existing.last_notified_price = lp
        db.session.commit()
        return True, None
    sub = Subscription(user_id=user_id, product_id=product_id, keyword=kw)
    if target_price is not None:
        sub.target_price = target_price
    lp = _latest_price(product_id)
    if lp is not None:
        sub.last_price = lp
        sub.last_notified_price = lp
    db.session.add(sub)
    db.session.commit()
    return True, None

