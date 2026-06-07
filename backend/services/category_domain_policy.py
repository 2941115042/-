"""
类目「上架域」统一策略：列表展示与自动分类共用同一套标题↔类目域相容性判断。

- listing_domain 存于 categories.listing_domain（可为空，空则按面包屑路径推断）。
- 环境变量 EPC_SEARCH_PRECISION_MODE=0 时整条精化链路关闭（与 search_precision 一致）。
"""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# 与 init_db / backfill 脚本约定一致
DOMAIN_FRESH_PRODUCE = "fresh_produce"
DOMAIN_BOOK = "book"
DOMAIN_GAMING = "gaming"


def _precision_on() -> bool:
    try:
        from services.search_precision import is_enabled

        return is_enabled()
    except Exception:
        return True


@lru_cache(maxsize=16384)
def _path_names_tuple_for_category_id(category_id: int) -> Tuple[str, ...]:
    from extensions import db as sa_db
    from models.orm_models import Category

    names: List[str] = []
    cur: Category | None = sa_db.session.get(Category, int(category_id))
    while cur:
        if cur.name:
            names.append(str(cur.name).strip())
        pid = int(cur.parent_id) if cur.parent_id else 0
        if not pid:
            break
        cur = sa_db.session.get(Category, pid)
    return tuple(reversed(names))


def _path_names_for_category_id(category_id: int) -> List[str]:
    return list(_path_names_tuple_for_category_id(category_id))


def clear_category_path_name_cache() -> None:
    """categories 名称或父子关系变更后清空面包屑缓存。"""
    _path_names_tuple_for_category_id.cache_clear()


def _path_suggests_game_merchandise(path_names: List[str]) -> bool:
    for name in path_names:
        n = name or ""
        if any(
            k in n
            for k in (
                "游戏机",
                "游戏周边",
                "电竞",
                "手游",
                "单机游戏",
                "xbox",
                "ps5",
                "switch",
            )
        ):
            return True
    return False


def _path_has_narrow_drink_segment(path_names: List[str]) -> bool:
    for name in path_names:
        n = (name or "").strip()
        if not n:
            continue
        if n in ("酒水", "饮料", "酒类", "茶叶", "冲饮", "咖啡", "奶制品饮料"):
            return True
        if n.startswith("饮料") and len(n) <= 12:
            return True
    return False


def infer_listing_domain_from_path(path_names: List[str]) -> Optional[str]:
    """无 DB 字段时的域推断（与 backfill 逻辑保持一致）。"""
    if not path_names:
        return None
    if _path_suggests_game_merchandise(path_names):
        return DOMAIN_GAMING
    if _path_has_narrow_drink_segment(path_names):
        return None
    for name in path_names:
        n = name or ""
        if any(k in n for k in ("水果", "果品", "鲜果", "蔬菜", "农产品", "农产")):
            return DOMAIN_FRESH_PRODUCE
        if n == "生鲜" or (n.startswith("生鲜") and "酒水" not in n[:6]):
            return DOMAIN_FRESH_PRODUCE
    chain = ">".join(path_names)
    if any(
        k in chain
        for k in (
            "图书",
            "书籍",
            "教辅",
            "法律",
            "字帖",
            "书法",
            "心理",
            "保健",
            "文学",
            "汉语",
            "小说",
            "诗词",
            "教材",
            "司法",
            "法考",
            "律考",
            "司考",
            "考试",
        )
    ):
        return DOMAIN_BOOK
    if path_names:
        last = path_names[-1] or ""
        if last in ("图书", "书籍", "杂志", "报纸"):
            return DOMAIN_BOOK
    return None


def resolve_listing_domain(category_id: Optional[int], path_names: List[str]) -> Optional[str]:
    if category_id is not None:
        try:
            from extensions import db as sa_db
            from models.orm_models import Category

            row = sa_db.session.get(Category, int(category_id))
            if row is not None:
                raw = getattr(row, "listing_domain", None)
                if raw is not None and str(raw).strip():
                    return str(raw).strip()
        except Exception as exc:  # pragma: no cover
            logger.debug("resolve_listing_domain DB: %s", exc)
    return infer_listing_domain_from_path(path_names)


def _title_signals(title: str) -> set[str]:
    from services.search_precision import (
        title_strong_consumer_electronics_clash_fruit,
        title_strong_gaming_gadget,
        title_strong_industrial_beverage_not_raw_fruit,
    )

    s: set[str] = set()
    t = title or ""
    if title_strong_gaming_gadget(t):
        s.add("gaming_gear")
    if title_strong_consumer_electronics_clash_fruit(t):
        s.add("digital_accessory")
    if title_strong_industrial_beverage_not_raw_fruit(t):
        s.add("packaged_soda")
    return s


def _book_subpath_should_drop(title: str, path_names: List[str], chain: str) -> bool:
    t = title or ""
    if any(x in chain for x in ("心理", "保健")):
        exam_noise = (
            "考研数学",
            "考研英语",
            "数学一",
            "数学二",
            "数学三",
            "英语一",
            "英语二",
            "政治20",
            "408计算机",
            "311教育学",
            "333教育",
        )
        if any(e in t for e in exam_noise):
            remain = (
                "心理",
                "健康",
                "咨询",
                "疗愈",
                "睡眠",
                "情绪",
                "抑郁",
                "焦虑",
                "认知",
                "自控",
            )
            if not any(s in t for s in remain):
                return True
        if ("橡皮" in t or "橡皮擦" in t) and ("文具" not in t and "考试涂卡" not in t):
            return True

    if path_names and path_names[-1] == "管理" and ("图书" in chain or "书籍" in chain):
        try:
            from services import search_precision as _sp

            if _sp.title_pollutes_management_book_leaf(t):
                return True
        except Exception:
            pass
    return False


def _fallback_path_drop(title: str, path_names: List[str]) -> bool:
    """DB 域为空且路径推断也为空时的路径级兜底（与旧版 search_precision 行为一致）。"""
    if not path_names:
        return False
    chain = ">".join(path_names)
    t = title or ""
    from services.search_precision import (
        _category_path_implies_reading_or_textbook_context,
        _path_is_strict_fresh_fruit_listing,
        title_strong_consumer_electronics_clash_fruit,
        title_strong_gaming_gadget,
        title_strong_industrial_beverage_not_raw_fruit,
    )

    if _path_is_strict_fresh_fruit_listing(path_names):
        if title_strong_consumer_electronics_clash_fruit(t):
            return True
        if title_strong_industrial_beverage_not_raw_fruit(t):
            return True

    if _category_path_implies_reading_or_textbook_context(path_names) and title_strong_gaming_gadget(t):
        return True

    if _book_subpath_should_drop(title, path_names, chain):
        return True
    return False


def row_should_hide_in_category(
    title: str,
    category_id: Optional[int],
    path_names: List[str],
) -> bool:
    """在给定类目（及路径）下是否隐藏该标题的商品。"""
    if not _precision_on():
        return False
    from services import search_precision as sp

    leaf_name = (path_names[-1] or "").strip() if path_names else ""
    if sp.path_mingcha_variety_leaf(path_names) and sp.title_pollutes_mingcha_variety_leaf(
        title, leaf_name
    ):
        return True

    chain_early = ">".join(path_names)
    if sp.path_grocery_without_beauty_aisle(path_names):
        if sp.title_strong_color_cosmetic(title):
            return True
        if sp.title_strong_pet_food(title) and not any(
            x in chain_early for x in ("宠物", "猫粮", "狗粮", "水族", "园艺宠物")
        ):
            return True

    if sp.path_is_psychology_health_book_leaf(path_names) and sp.title_pollutes_psychology_health_book_leaf(
        title
    ):
        return True

    if sp.path_is_strict_apple_fruit_leaf(path_names) and sp.title_pollutes_strict_apple_fruit_leaf(title):
        return True
    if sp.path_is_sofa_furniture_leaf(path_names) and sp.title_pollutes_sofa_furniture_leaf(title):
        return True
    if sp.path_is_washing_machine_appliance_leaf(path_names) and sp.title_pollutes_washing_machine_appliance_leaf(
        title
    ):
        return True
    if sp.path_is_dashcam_leaf(path_names) and sp.title_pollutes_dashcam_leaf(title):
        return True
    if sp.path_is_management_book_leaf(path_names) and sp.title_pollutes_management_book_leaf(title):
        return True

    if sp.path_is_smart_webcam_leaf(path_names) and sp.title_pollutes_smart_webcam_leaf(title):
        return True
    if sp.path_is_phone_handset_leaf(path_names) and sp.title_pollutes_phone_handset_leaf(title):
        return True
    if sp.path_is_facial_cleanser_leaf(path_names) and sp.title_pollutes_facial_cleanser_leaf(title):
        return True
    if sp.path_is_lipstick_leaf(path_names) and sp.title_pollutes_lipstick_leaf(title):
        return True
    if sp.path_is_beauty_facial_care_hub_leaf(path_names) and sp.title_pollutes_beauty_facial_care_hub_leaf(
        title
    ):
        return True
    if sp.path_is_desk_lamp_leaf(path_names) and sp.title_pollutes_desk_lamp_leaf(title):
        return True

    if sp.path_is_bluetooth_earphone_leaf(path_names) and sp.title_pollutes_bluetooth_earphone_leaf(title):
        return True
    if sp.path_is_casual_snack_leaf(path_names) and sp.title_pollutes_casual_snack_leaf(title):
        return True

    if sp.path_is_wok_leaf(path_names) and sp.title_pollutes_wok_leaf(title):
        return True
    if sp.path_is_car_charger_leaf(path_names) and sp.title_pollutes_car_charger_leaf(title):
        return True
    if sp.path_is_cat_food_leaf(path_names) and sp.title_pollutes_cat_food_leaf(title):
        return True
    if sp.path_is_laptop_product_leaf(path_names) and sp.title_pollutes_laptop_product_leaf(title):
        return True
    if sp.path_is_mouse_leaf(path_names) and sp.title_pollutes_monitor_listing_on_peripheral_leaf(
        title, leaf_name
    ):
        return True
    if sp.path_is_keyboard_leaf(path_names) and sp.title_pollutes_monitor_listing_on_peripheral_leaf(
        title, leaf_name
    ):
        return True
    if sp.path_is_phone_battery_leaf(path_names) and sp.title_pollutes_phone_battery_leaf(title):
        return True
    if sp.path_is_central_ac_leaf(path_names) and sp.title_pollutes_central_ac_leaf(title):
        return True
    if sp.path_is_fridge_leaf(path_names) and sp.title_pollutes_fridge_leaf(title):
        return True
    if sp.path_is_sunscreen_leaf(path_names) and sp.title_pollutes_sunscreen_leaf(title):
        return True
    if sp.path_is_furniture_chair_leaf(path_names) and sp.title_pollutes_furniture_chair_leaf(title):
        return True

    domain = resolve_listing_domain(category_id, path_names)
    chain = ">".join(path_names)
    sig = _title_signals(title)

    if domain == DOMAIN_FRESH_PRODUCE:
        if "gaming_gear" in sig or "digital_accessory" in sig or "packaged_soda" in sig:
            return True
        return False

    if domain == DOMAIN_BOOK:
        if "gaming_gear" in sig:
            return True
        from services.search_precision import (
            _category_path_implies_reading_or_textbook_context,
            title_strong_gaming_gadget,
        )

        if _category_path_implies_reading_or_textbook_context(path_names) and title_strong_gaming_gadget(
            title
        ):
            return True
        if _book_subpath_should_drop(title, path_names, chain):
            return True
        return False

    if domain == DOMAIN_GAMING:
        return False

    return _fallback_path_drop(title, path_names)


def filter_product_rows_for_category(
    category_id: int,
    path_names: List[str],
    rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    if not rows:
        return rows
    from services.brand_leaf_guard import filter_product_rows_hot_brand_leaf

    out: List[Dict[str, Any]] = []
    for r in rows:
        title = r.get("title") or ""
        if row_should_hide_in_category(title, category_id, path_names):
            continue
        out.append(r)
    out = filter_product_rows_hot_brand_leaf(path_names, out)
    return out


def product_title_allowed_for_category_leaf(title: str, category_id: int) -> bool:
    """自动分类：候选叶子类目是否与标题相容。"""
    if not _precision_on():
        return True
    path = _path_names_for_category_id(category_id)
    from services.brand_leaf_guard import product_allowed_under_hot_brand_leaf

    if not product_allowed_under_hot_brand_leaf(title, path):
        return False
    return not row_should_hide_in_category(title, category_id, path)

