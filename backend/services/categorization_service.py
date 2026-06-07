"""
基于标题与库内三级分类关键词的智能分类（Top3 + 置信度）。
"""
from __future__ import annotations

import logging
import os
import re
from collections import defaultdict
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple

from services.search_precision import title_looks_fresh_produce_apple

logger = logging.getLogger(__name__)

CATEGORY_WEIGHT = 2.0
EXCLUDE_PENALTY = 5.0

_GAMING_STRONG = (
    "游戏手柄",
    "手柄",
    "xbox",
    "ps5",
    "switch",
    "steam",
    "任天堂",
    "索尼",
    "微软",
    "电竞",
    "游戏机",
    "joy-con",
    "joycon",
    "摇杆",
    "操纵杆",
    "ns手柄",
    "黑武士",
    "北通",
    "飞智",
    "八位堂",
)
_LAW_STRONG = (
    "法律",
    "法学",
    "律师",
    "法硕",
    "法考",
    "民法",
    "刑法",
    "宪法",
    "司法",
    "政法",
    "法条",
    "司法解释",
    "模拟法庭",
)
_NON_PRODUCT_TITLE_RES = (
    re.compile(r"^\d{4}年\d{1,2}月"),
    re.compile(r"^第\d+[集章节回篇]"),
    re.compile(r"^https?://"),
    re.compile(r".{0,8}广告.{0,8}"),
)

_LAW_FALSE_POSITIVE_WHEN_KW_IS = {
    "法": (
        "玩法",
        "办法",
        "方法",
        "用法",
        "说法",
        "想法",
        "语法",
        "魔法",
        "道法",
        "算法",
        "加法",
        "减法",
        "乘法",
        "除法",
        "合法",
        "吃法",
        "看法",
        "做法",
    ),
}

_ACCESSORY_TOKENS = (
    "壳",
    "保护套",
    "手机套",
    "手机壳",
    "贴膜",
    "钢化",
    "水凝膜",
    "充电器",
    "数据线",
    "充电头",
    "快充线",
    "适配器",
    "移动电源",
    "充电宝",
    "支架",
    "挂绳",
)


def _title_has_accessory(title: str) -> bool:
    t = title or ""
    return any(x in t for x in _ACCESSORY_TOKENS)


def _plausible_product_title(title: str) -> bool:
    t = (title or "").strip()
    if len(t) < 5:
        return False
    for rx in _NON_PRODUCT_TITLE_RES:
        if rx.search(t):
            return False
    return True


def _title_domain_bias(title: str) -> Optional[str]:
    """商品标题领域提示：用于压制「游戏用品 ↔ 法律图书」等互斥误分。"""
    t = title or ""
    if not t.strip():
        return None
    tl = t.lower()
    has_g = any(k in t for k in _GAMING_STRONG)
    has_l = any(k in t for k in _LAW_STRONG)
    if not has_g:
        for tok in ("xbox", "ps5", "switch", "steam", "controller", "gamepad"):
            if tok in tl:
                has_g = True
                break
    if has_g and not has_l:
        return "gaming"
    if has_l and not has_g:
        return "law"
    return None


def _chain_looks_gaming(chain: str) -> bool:
    return any(x in chain for x in ("游戏", "手柄", "电竞", "游戏机", "Xbox", "索尼", "任天堂"))


def _chain_looks_law_book(chain: str) -> bool:
    return any(
        x in chain
        for x in ("法律", "法学", "图书", "司法", "法考", "教辅", "政法", "考试", "教材", "字典")
    )


_category_maps_cache: Optional[Tuple[List[Any], Dict[int, Any], Dict[int, List[int]]]] = None


def clear_category_maps_cache() -> None:
    """类目树有变更时清空缓存（管理端改 categories 后可调）。"""
    global _category_maps_cache
    _category_maps_cache = None
    _match_leaf_by_path_hints_cached.cache_clear()
    try:
        from services.category_domain_policy import clear_category_path_name_cache

        clear_category_path_name_cache()
    except Exception:
        pass


def _load_category_maps():
    global _category_maps_cache
    if _category_maps_cache is not None:
        return _category_maps_cache[0], _category_maps_cache[1], _category_maps_cache[2]
    from models.orm_models import Category

    rows: List[Category] = Category.query.order_by(Category.id).all()
    by_id = {r.id: r for r in rows}
    children: Dict[int, List[int]] = defaultdict(list)
    for r in rows:
        children[r.parent_id].append(r.id)
    _category_maps_cache = (rows, by_id, children)
    return rows, by_id, children


def _db_keyword_in_title(kw: str, title: str, title_lower: str) -> bool:
    """库内类目关键词命中；对「法」等易误判片段做排除。"""
    kw = (kw or "").strip()
    if len(kw) < 2:
        return False
    kw_l = kw.lower()
    hit = kw in title or (len(kw_l) >= 2 and kw_l in title_lower)
    if not hit:
        return False
    fp = _LAW_FALSE_POSITIVE_WHEN_KW_IS.get(kw)
    if fp and any(fragment in title for fragment in fp):
        return False
    return True


def _path_tuple(category_id: int, by_id: dict[int, Any]) -> Tuple[int, ...]:
    chain: List[int] = []
    cur: int | None = category_id
    while cur:
        c = by_id.get(cur)
        if not c:
            break
        chain.append(cur)
        cur = int(c.parent_id) if c.parent_id else None
        if cur == 0:
            break
    return tuple(reversed(chain))


def _path_label(category_id: int, by_id: dict[int, Any]) -> str:
    return ">".join(by_id[i].name for i in _path_tuple(category_id, by_id) if i in by_id)


@lru_cache(maxsize=16384)
def _match_leaf_by_path_hints_cached(a: str, b: str, c: str) -> Tuple[Optional[int], str, float]:
    rows, by_id, _ = _load_category_maps()
    if not rows:
        return None, "", 0.0
    best_id: Optional[int] = None
    best_path: Optional[str] = None
    best_s = 0.0
    for cat in rows:
        if int(cat.level) != 3:
            continue
        path = _path_label(cat.id, by_id)
        s = 0.0
        if a and a in path:
            s += 4.0
        if b and b in path:
            s += 3.0
        if c and c in path:
            s += 3.0
        cn = (getattr(cat, "name", None) or "").strip()
        if c and cn and (c in cn or cn in c):
            s += 2.0
        if s > best_s:
            best_s = s
            best_id = cat.id
            best_path = path
    if best_id is None or best_s < 2.5:
        return None, "", 0.0
    norm = min(0.95, 0.45 + best_s * 0.07)
    return best_id, best_path or "", norm


def match_leaf_by_path_hints(
    l1: str,
    l2: str,
    l3: str,
) -> Tuple[Optional[int], Optional[str], float]:
    """
    用一级/二级/三级名称提示在数据库叶子类中找最相近项。
    返回 (category_id, path, confidence 0~1)；无匹配时 (None, None, 0)。
    """
    a, b, c = (l1 or "").strip(), (l2 or "").strip(), (l3 or "").strip()
    bid, pth, norm = _match_leaf_by_path_hints_cached(a, b, c)
    if bid is None:
        return None, None, 0.0
    return bid, pth or None, norm


def _chain_names(category_id: int, by_id: dict[int, Any]) -> str:
    return "".join(by_id[i].name for i in _path_tuple(category_id, by_id) if i in by_id)


def _under_branch(category_id: int, by_id: dict[int, Any], *needles: str) -> bool:
    return any(n in _chain_names(category_id, by_id) for n in needles)


def _category_keyword_tokens(cat: Any) -> List[str]:
    """Split stored keywords (or name) into tokens for title matching."""
    raw = (getattr(cat, "keywords", None) or "").strip() or (getattr(cat, "name", None) or "").strip()
    if not raw:
        return []
    parts = [p.strip() for p in re.split(r"[\s,，、|;；/\n]+", raw) if p.strip()]
    seen: List[str] = []
    for p in parts:
        if p not in seen:
            seen.append(p)
    name = (getattr(cat, "name", None) or "").strip()
    if name and name not in seen:
        seen.insert(0, name)
    return seen


def _domain_filter_candidates(title: str, candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """与类目上架域一致，去掉标题与叶子类目明显冲突的候选。"""
    if not candidates:
        return []
    from services.category_domain_policy import product_title_allowed_for_category_leaf

    out: List[Dict[str, Any]] = []
    for c in candidates:
        try:
            cid = int(c.get("id"))
        except (TypeError, ValueError):
            continue
        if product_title_allowed_for_category_leaf(title, cid):
            out.append(c)
    return out


def auto_categorize_product(title: str, platform: str = "") -> List[Dict[str, Any]]:
    """
    返回最多 3 条：{"id": category_id, "score": 0.xx, "path": "一级>二级>三级"}。

    顺序：大规模关键词 + 可选语义向量（bert-base-chinese）→ 本地微调 BERT（若配置）→ 库内关键词打分。
    """
    title = (title or "").strip()
    _max_chars = int((os.environ.get("EPC_CLASSIFY_TITLE_MAX_CHARS") or "4096").strip())
    if _max_chars > 256 and len(title) > _max_chars:
        title = title[:_max_chars]
    if not title:
        return []
    if not _plausible_product_title(title):
        return []

    hybrid: List[Dict[str, Any]] = []
    try:
        from services.bert_classifier import BERTClassifier

        hybrid = BERTClassifier().predict_topk(title, "", k=3)
        if hybrid and hybrid[0].get("score", 0) >= 0.72:
            return _domain_filter_candidates(title, hybrid)
    except Exception as exc:
        # 用 exception() 带 traceback 输出，便于定位 transformers/torch 加载问题
        logger.exception("混合关键词/BERT 向量分类失败，继续尝试其它策略: %s", exc)

    try:
        from services.bert_classifier import get_bert_classifier

        clf = get_bert_classifier()
        if clf is not None:
            from services.bert_classifier import _filter_keyword_domain_rows

            bert_out = clf.predict_topk(title, k=3)
            if bert_out:
                bert_out = _filter_keyword_domain_rows(title, bert_out)
            if bert_out:
                return _domain_filter_candidates(title, bert_out)
    except Exception as exc:
        logger.exception("微调 BERT 分类不可用: %s", exc)

    rows, by_id, _children = _load_category_maps()
    if not rows:
        return []

    accessory = _title_has_accessory(title)
    tl = title.lower()
    fruitish = title_looks_fresh_produce_apple(title)

    scored: List[Tuple[int, float, str]] = []

    for cat in rows:
        if int(cat.level) != 3:
            continue
        s = 0.0
        chain = _chain_names(cat.id, by_id)
        ptext = _path_label(cat.id, by_id)

        cn = chain
        acc_branch = any(
            x in cn
            for x in ("保护套", "贴膜", "充电器", "手机壳", "配件", "数据线", "移动电源")
        )
        phone_main_branch = ("手机" in cn or "通讯" in cn or _under_branch(cat.id, by_id, "手机通讯")) and not acc_branch

        if fruitish:
            if phone_main_branch:
                s -= EXCLUDE_PENALTY * 2.5
            if acc_branch:
                s -= EXCLUDE_PENALTY * 2.0

        if accessory:
            if phone_main_branch:
                s -= EXCLUDE_PENALTY
            if acc_branch:
                s += CATEGORY_WEIGHT
        else:
            if acc_branch and not _title_has_accessory(title):
                s -= EXCLUDE_PENALTY * 0.6
            if phone_main_branch and not accessory:
                s += CATEGORY_WEIGHT * 0.5

        kws = _category_keyword_tokens(cat)
        for kw in kws:
            if _db_keyword_in_title(kw, title, tl):
                s += CATEGORY_WEIGHT

        bias = _title_domain_bias(title)
        if bias == "gaming" and _chain_looks_law_book(chain):
            s -= EXCLUDE_PENALTY * 2
        elif bias == "law" and _chain_looks_gaming(chain):
            s -= EXCLUDE_PENALTY * 2

        if cat.name and cat.name in title:
            s += 3.0

        if cat.name and cat.name.lower() in tl:
            s += CATEGORY_WEIGHT * 0.5

        if platform == "jingdong" and "自营" in title and "京东" in chain:
            s += 0.2

        if s > 0:
            scored.append((cat.id, s, ptext))

    scored.sort(key=lambda x: -x[1])
    top3 = scored[:3]
    if not top3:
        return _domain_filter_candidates(title, hybrid if hybrid else [])

    mx = top3[0][1]
    out: List[Dict[str, Any]] = []
    for cid, raw, pth in top3:
        norm = min(0.99, round(0.55 + 0.44 * (raw / mx if mx else 1.0), 2))
        out.append({"id": cid, "score": norm, "path": pth})
    if hybrid:
        seen = {x["id"] for x in out}
        for h in hybrid:
            if h["id"] not in seen:
                out.append(h)
                seen.add(h["id"])
            if len(out) >= 3:
                break
    return _domain_filter_candidates(title, out)[:3]


def auto_categorize_product_by_id(product_id: int) -> List[Dict[str, Any]]:
    """按主键读取商品标题后给出分类建议（不入库）。"""
    from models.orm_models import Product

    row = Product.query.get(product_id)
    if not row:
        return []
    return auto_categorize_product(row.title or "", row.platform or "")


def get_category_suggestions(title: str, platform: str = "") -> List[Dict[str, Any]]:
    """对外 API：仅返回建议，不写库。"""
    return auto_categorize_product(title, platform)


def auto_categorize_all_products(batch_size: int = 200) -> Dict[str, Any]:
    """批量重写 product_categories；返回简单统计。"""
    from models.database import db as dbm
    from models.orm_models import Product

    stats: Dict[str, Any] = {
        "total": 0,
        "linked": 0,
        "no_match": 0,
        "batch_size": batch_size,
    }
    q = Product.query.order_by(Product.id.asc())
    buf: List[Any] = []
    for p in q:
        buf.append(p)
        if len(buf) >= batch_size:
            for x in buf:
                stats["total"] += 1
                m = auto_categorize_product(x.title or "", x.platform or "")
                if m:
                    dbm.replace_product_category_links(x.id, m)
                    stats["linked"] += 1
                else:
                    stats["no_match"] += 1
            buf = []
    for x in buf:
        stats["total"] += 1
        m = auto_categorize_product(x.title or "", x.platform or "")
        if m:
            dbm.replace_product_category_links(x.id, m)
            stats["linked"] += 1
        else:
            stats["no_match"] += 1
    return stats


def apply_categories_to_product(product_id: int, title: str, platform: str = "") -> None:
    from models.database import db

    try:
        matches = auto_categorize_product(title, platform)
        db.replace_product_category_links(product_id, matches)
    except Exception as exc:
        logger.warning("apply_categories_to_product %s: %s", product_id, exc)
