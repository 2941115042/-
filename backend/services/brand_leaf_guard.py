"""
「热门品牌」等叶子类目下的标题一致性：错分入库时，列表页/自动分类可据此隐藏或降权。

- 仅在路径中出现「热门品牌」且叶子名有配置时使用；未配置的叶子不额外过滤（避免误伤）。
- 与 EPC_SEARCH_PRECISION_MODE 一致：search_precision.is_enabled() 为 False 时不生效。
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set

# 可随业务扩展；key 为叶子类目名称（与 categories.name 一致）
BRAND_LEAF_PROFILES: Dict[str, Dict[str, Any]] = {
    "三只松鼠": {"require_brand_in_title": True, "domain_keywords": ["三只松鼠"]},
    "茅台": {
        "forbidden_in_title": ["外包装", "包装箱", "纸箱", "瓦楞", "专用箱", "酒盒纸", "定制箱", "收纳箱"],
        "domain_keywords": ["飞天茅台", "贵州茅台酒"],
    },
    "金龙鱼": {"require_brand_in_title": True, "domain_keywords": ["金龙鱼"]},
    "雀巢": {"require_brand_in_title": True, "domain_keywords": ["雀巢", "Nestle", "Nescafe", "NESCAFE"]},
    "蒙牛": {"domain_keywords": ["蒙牛", "特仑苏", "纯甄", "新养道", "真果粒", "酸酸乳", "未来星"]},
    "伊利": {"require_brand_in_title": True, "domain_keywords": ["伊利", "金典", "安慕希", "QQ星"]},
    "京鲜生": {"require_brand_in_title": True, "domain_keywords": ["京鲜生"]},
    "公牛": {
        "aliases_en": [r"\bbull\b"],  # 包装外文
        "domain_keywords": [
            "插座",
            "排插",
            "插线板",
            "插板",
            "开关",
            "面板",
            "转换器",
            "延长线",
            "延长插座",
            "电工",
            "轨道",
            "底盒",
            "漏电",
            "断路器",
            "空开",
            "usb插",
            "分控",
            "过载保护",
        ],
        # 标题中出现这些且不含「公牛」时，基本可判定错链
        "other_brand_or_category_conflict": [
            "晨光",
            "得力",
            "真彩",
            "M&G",
            "mg晨光",
            "国誉",
            "斑马",
            "百乐",
            "打火机",
            "防风打火",
            "万次火柴",
            "台灯光",
            "台灯宿舍",
            "绘图尺规",
            "钢笔直液",
            "窗帘",
            "驰瑞森",
            "台灯",
            "宿舍台灯",
            "阅读台灯",
        ],
    },
    "华为": {
        "require_brand_in_title": True,
        "domain_keywords": ["华为", "HUAWEI", "huawei", "鸿蒙", "Mate ", "nova", "畅享", "Pocket", "Pura"],
    },
    "小米": {
        "require_brand_in_title": True,
        "domain_keywords": ["小米", "Xiaomi", "xiaomi", "红米", "Redmi", "redmi", "米家", "MIUI"],
        "other_brand_or_category_conflict": ["苏泊尔", "美的", "九阳", "荣事达", "小熊"],
    },
    "vivo": {
        "require_brand_in_title": True,
        "domain_keywords": ["vivo", "VIVO", "iQOO", "iqoo"],
    },
    "联想": {
        "require_brand_in_title": True,
        "domain_keywords": ["联想", "Lenovo", "lenovo", "ThinkPad", "thinkpad", "ThinkBook", "拯救者", "扬天"],
    },
    "惠普": {
        "require_brand_in_title": True,
        "domain_keywords": ["惠普", "暗影精灵", "光影精灵", "战66", "战99"],
    },
    "得力": {
        "require_brand_in_title": True,
        "domain_keywords": ["得力", "Deli", "DeLi"],
    },
    "耐克": {"require_brand_in_title": True, "domain_keywords": ["耐克", "Nike", "nike", "NIKE", "空军一号", "阿甘鞋"]},
    "安踏": {"require_brand_in_title": True, "domain_keywords": ["安踏", "ANTA", "anta"]},
    "回力": {"require_brand_in_title": True, "domain_keywords": ["回力", "Warrior", "warrior"]},
    "阿迪达斯": {
        "require_brand_in_title": True,
        "domain_keywords": ["阿迪达斯", "阿迪", "adidas", "ADIDAS", "三叶草"],
    },
    "罗技": {
        "require_brand_in_title": True,
        "domain_keywords": ["罗技", "Logitech", "logitech", "G502", "GPW", "狗屁王", "MX Master", "MX Anywhere"],
    },
    "巴黎欧莱雅": {
        "require_brand_in_title": True,
        "domain_keywords": ["欧莱雅", "L'Oréal", "Loreal", "loreal", "欧莱雅男士", "巴黎欧莱雅", "LOreal"],
        "other_brand_or_category_conflict": [
            "IVORPO",
            "雷鸟",
            "Air4",
            "水龙头",
            "面盆",
            "台上盆",
            "AR眼镜",
            "蝙蝠侠",
        ],
    },
}


HOT_BRAND_SEGMENT = "热门品牌"


def _precision_on() -> bool:
    try:
        from services.search_precision import is_enabled

        return is_enabled()
    except Exception:
        return True


def path_has_hot_brand_parent(path_names: List[str]) -> bool:
    return bool(path_names) and any(HOT_BRAND_SEGMENT in (n or "") for n in path_names)


def hot_brand_leaf_name(path_names: List[str]) -> Optional[str]:
    if not path_names or not path_has_hot_brand_parent(path_names):
        return None
    leaf = (path_names[-1] or "").strip()
    return leaf or None


def _alias_en_hit(title: str, patterns: List[str]) -> bool:
    tl = title or ""
    for p in patterns:
        if re.search(p, tl, re.I):
            return True
    return False


def title_plausible_for_brand_leaf(brand: str, title: str) -> bool:
    """该商品标题是否可能属于「热门品牌 > brand」叶子。"""
    prof = BRAND_LEAF_PROFILES.get((brand or "").strip())
    if not prof:
        return True
    t = title or ""
    if not t.strip():
        return False
    for fb in prof.get("forbidden_in_title") or []:
        if fb and fb in t:
            return False
    conflicts: List[str] = prof.get("other_brand_or_category_conflict") or []
    if brand and brand in t:
        for c in conflicts:
            if c and c in t:
                return False
        return True
    pats = prof.get("aliases_en") or []
    if pats and _alias_en_hit(t, pats):
        return True
    for kw in prof.get("domain_keywords") or []:
        if kw and kw in t:
            for c in conflicts:
                if c and c in t:
                    return False
            return True
    if prof.get("require_brand_in_title"):
        return False
    return False


def filter_product_rows_hot_brand_leaf(path_names: List[str], rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not _precision_on() or not rows:
        return rows
    brand = hot_brand_leaf_name(path_names)
    if not brand or brand not in BRAND_LEAF_PROFILES:
        return rows
    out: List[Dict[str, Any]] = []
    for r in rows:
        title = r.get("title") or ""
        if title_plausible_for_brand_leaf(brand, title):
            out.append(r)
    return out


def product_allowed_under_hot_brand_leaf(title: str, path_names: List[str]) -> bool:
    if not _precision_on():
        return True
    brand = hot_brand_leaf_name(path_names)
    if not brand or brand not in BRAND_LEAF_PROFILES:
        return True
    return title_plausible_for_brand_leaf(brand, title)


def scan_bad_links_for_category(
    category_id: int,
    *,
    path_names: List[str],
    titles_by_product_id: Dict[int, str],
    linked_product_ids: Set[int],
) -> List[int]:
    """返回在该类目下应移除关联的商品 id 列表（仅针对已配置画像的品牌叶）。"""
    brand = hot_brand_leaf_name(path_names)
    if not brand or brand not in BRAND_LEAF_PROFILES:
        return []
    bad: List[int] = []
    for pid in linked_product_ids:
        t = titles_by_product_id.get(int(pid)) or ""
        if not title_plausible_for_brand_leaf(brand, t):
            bad.append(int(pid))
    return bad
