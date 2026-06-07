"""商品详情页 API 与 SSR 共用的数据组装逻辑。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from models.database import db


def compute_price_hints(
    price_history: List[dict],
    compare_group: List[dict],
) -> tuple[Optional[float], Optional[float], Optional[float], Optional[str]]:
    display_price = None
    historical_min = None
    for r in price_history:
        try:
            v = float(r["price"])
            if v > 0:
                if historical_min is None or v < historical_min:
                    historical_min = v
        except (TypeError, ValueError, KeyError):
            continue
    if price_history:
        try:
            lp = float(price_history[-1]["price"])
            if lp > 0:
                display_price = lp
        except (TypeError, ValueError, KeyError):
            display_price = None
        if display_price is None:
            for r in reversed(price_history):
                try:
                    v = float(r["price"])
                    if v > 0:
                        display_price = v
                        break
                except (TypeError, ValueError, KeyError):
                    continue

    compare_min_price = None
    for p in compare_group or []:
        pr = p.get("price")
        if pr is None:
            continue
        try:
            fv = float(pr)
            if fv > 0 and (compare_min_price is None or fv < compare_min_price):
                compare_min_price = fv
        except (TypeError, ValueError):
            continue
    if compare_min_price is not None:
        compare_min_price = float(compare_min_price)

    price_suggestion = None
    if display_price and historical_min and historical_min > 0:
        ratio = display_price / historical_min
        if ratio <= 1.05:
            price_suggestion = "当前价格接近历史最低，建议购买"
        elif ratio <= 1.12:
            price_suggestion = "价格处于中等区间，可关注大促或通过比价选购"
        else:
            price_suggestion = "价格仍明显高于历史低位，建议等待或对比其他平台"
    elif not display_price:
        price_suggestion = "暂无足够价格数据，建议加入订阅观察走势"
    else:
        price_suggestion = "建议结合右侧走势图与平台比价表做购买决策"

    return display_price, historical_min, compare_min_price, price_suggestion


def build_product_detail_payload(
    product_id: int,
    *,
    keyword: str = "",
    focus: int | None = None,
    refresh_mmb: bool = False,
    browse_user_id: int | None = None,
) -> Dict[str, Any] | None:
    if browse_user_id is not None:
        db.record_browse_history(browse_user_id, product_id)

    product = db.get_product_by_id(product_id)
    if not product:
        return None

    compare_group = db.get_cross_platform_by_keyword(keyword) if keyword else []

    if compare_group:
        ids_in_group = {int(p["id"]) for p in compare_group}
        if focus and focus in ids_in_group:
            sel_id = focus
        elif product_id in ids_in_group:
            sel_id = product_id
        else:
            sel_id = compare_group[0]["id"]
    else:
        sel_id = product_id

    sel_card = db.get_product_by_id(sel_id)
    if not sel_card:
        sel_card = product

    seed = db.infer_detail_seed_price(sel_id, keyword, compare_group)
    db.ensure_price_history_seed(sel_id, seed)
    price_history = db.get_price_history(sel_id)

    similar = db.get_similar_products(product_id, keyword, 6) if keyword else []
    gkw = ""
    if isinstance(sel_card, dict):
        gkw = (keyword or (sel_card.get("title") or ""))[:80]
    guess_like: list = []
    raw_gl = db.get_similar_products(product_id, gkw or "精选", 12)
    seen_g = {product_id}
    for x in raw_gl:
        pid = x.get("id")
        if not pid or pid in seen_g:
            continue
        seen_g.add(pid)
        guess_like.append(x)
        if len(guess_like) >= 4:
            break

    ft = ""
    if isinstance(sel_card, dict):
        ft = (sel_card.get("title") or "")[:120]
    db.enrich_recommendation_rows(similar, keyword, fallback_title=ft)
    db.enrich_recommendation_rows(guess_like, keyword, fallback_title=ft)

    display_price, historical_min, compare_min_price, price_suggestion = compute_price_hints(
        price_history, compare_group
    )

    manmanbuy_status = None
    if isinstance(sel_card, dict):
        if refresh_mmb:
            from services.manmanbuy_service import ensure_manmanbuy_history

            manmanbuy_status = ensure_manmanbuy_history(
                str(sel_card.get("product_id") or ""),
                sel_card.get("platform") or "jingdong",
                sel_card.get("title") or "",
                sel_card.get("product_url") or "",
                force=True,
            )
        else:
            manmanbuy_status = {"attempted": False, "skipped": True, "click_to_fetch": True}

    return {
        "product": product,
        "sel_product": sel_card,
        "sel_id": sel_id,
        "price_history": price_history,
        "compare_group": compare_group,
        "compare_min_price": compare_min_price,
        "similar": similar,
        "guess_like": guess_like,
        "keyword": keyword,
        "display_price": display_price,
        "historical_min": historical_min,
        "price_suggestion": price_suggestion,
        "manmanbuy_status": manmanbuy_status,
    }
