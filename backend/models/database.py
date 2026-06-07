"""
Database access layer (Flask-SQLAlchemy).

All callers must run inside a Flask application context (including CLI:
``with create_app().app_context():``).
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import bindparam, func, select, text

from extensions import db as sa_db
from models.orm_models import (
    Category,
    CookiePoolEntry,
    PriceHistory,
    PriceHistoryExternal,
    Product,
    ProductCategory,
    ProxyPoolEntry,
)

logger = logging.getLogger(__name__)

# 慢慢买走势图约 60 日窗口，相邻采样间隔通常 ≤2 周；大于此间隔视为另一段数据（OCR 离群点）
_MANMANBUY_CLUSTER_MAX_GAP_DAYS = 45


def _price_history_row_dict(row: Any) -> Dict[str, Any]:
    """Normalize PriceHistory ORM row to serializable dict."""
    return {
        "id": row.id,
        "product_id": row.product_id,
        "price": float(row.price) if row.price is not None else None,
        "original_price": float(row.original_price) if row.original_price is not None else None,
        "discount": float(row.discount) if row.discount is not None else None,
        "sales_volume": row.sales_volume,
        "good_rate": row.good_rate,
        "record_date": row.record_date.isoformat() if row.record_date else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def _filter_manmanbuy_contiguous_cluster(
    points: List[Dict[str, Any]], max_gap_days: int = _MANMANBUY_CLUSTER_MAX_GAP_DAYS
) -> List[Dict[str, Any]]:
    """
    只保留时间上最密集的一段连续走势点，避免无关日期上的个例噪点与主曲线同时展示。
    """
    parsed: List[tuple] = []
    for p in points or []:
        d_raw = p.get("price_date")
        pr = p.get("price")
        if d_raw is None or pr is None:
            continue
        dstr = str(d_raw).strip()[:10]
        try:
            d0 = datetime.strptime(dstr, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            continue
        try:
            if float(pr) <= 0:
                continue
        except (TypeError, ValueError):
            continue
        parsed.append((d0, p))
    if len(parsed) <= 1:
        return [p for _, p in parsed]
    parsed.sort(key=lambda x: x[0])
    segments: List[List[tuple]] = []
    cur: List[tuple] = [parsed[0]]
    for i in range(1, len(parsed)):
        prev_d, _ = cur[-1]
        d0, item = parsed[i]
        if (d0 - prev_d).days <= max_gap_days:
            cur.append((d0, item))
        else:
            segments.append(cur)
            cur = [(d0, item)]
    segments.append(cur)
    best = max(segments, key=lambda seg: (len(seg), seg[-1][0]))
    return [p for _, p in best]


class DatabaseManager:
    """Compatibility facade used by spiders and legacy scripts."""

    def __init__(self):
        self.connection = None  # legacy attribute; SQLAlchemy manages connections

    def connect(self) -> bool:
        try:
            sa_db.session.execute(text("SELECT 1"))
            return True
        except Exception as exc:
            logger.error("Database connect check failed: %s", exc)
            return False

    def disconnect(self):
        sa_db.session.remove()

    def _maybe_precision_filter_rows(
        self, keyword: str, rows: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        try:
            from services.search_precision import filter_product_rows

            return filter_product_rows(keyword, rows)
        except Exception as exc:  # pragma: no cover
            logger.debug("search_precision filter skipped: %s", exc)
            return rows

    def execute_query(self, query: str, params: Optional[tuple] = None) -> List[Dict[str, Any]]:
        try:
            result = sa_db.session.execute(text(query), params or {})
            if not result.returns_rows:
                return []
            return [dict(row._mapping) for row in result]
        except Exception as exc:
            logger.exception("Query failed: %s", exc)
            return []

    def execute_update(self, query: str, params: Optional[tuple] = None) -> int:
        try:
            result = sa_db.session.execute(text(query), params or {})
            sa_db.session.commit()
            return result.rowcount or 0
        except Exception as exc:
            logger.exception("Update failed: %s", exc)
            sa_db.session.rollback()
            return 0

    def insert_product(self, product_data: Dict) -> Optional[int]:
        from utils.jd_image_url import normalize_jd_cdn_image_url

        platform = product_data["platform"]
        ext_id = product_data["product_id"]
        main_image = product_data.get("main_image")
        if platform == "jingdong" and main_image:
            main_image = normalize_jd_cdn_image_url(str(main_image))

        row = Product.query.filter_by(
            platform=platform, external_product_id=ext_id
        ).first()

        if row:
            row.title = product_data["title"]
            row.main_image = main_image
            row.shop_name = product_data.get("shop_name")
            row.product_url = product_data["product_url"]
            sa_db.session.commit()
            self._sync_categories_safe(row.id, row.title, platform)
            return row.id

        row = Product(
            external_product_id=ext_id,
            platform=platform,
            title=product_data["title"],
            main_image=main_image,
            shop_name=product_data.get("shop_name"),
            product_url=product_data["product_url"],
        )
        sa_db.session.add(row)
        sa_db.session.commit()
        self._sync_categories_safe(row.id, row.title, platform)
        return row.id

    def _sync_categories_safe(self, product_id: int, title: str, platform: str) -> None:
        try:
            from services.categorization_service import apply_categories_to_product

            apply_categories_to_product(product_id, title or "", platform or "")
        except Exception as exc:
            logger.warning("sync categories failed pid=%s: %s", product_id, exc)

    def insert_price_history(
        self,
        product_id: int,
        price_data: Dict,
        record_date: Optional[date] = None,
    ) -> bool:
        """写入或更新某日价格；无效、缺失或非正价格不入库，避免爬虫解析失败时污染 0 元假数据。

        数据来源（当前架构，便于后续优化时不破坏既有约定）：

        1. **主来源**：各平台爬虫在入库商品时调用本方法写入 ``price_history``。
           以 ``record_date``（默认当天）为粒度：**同一天多次写入会对该行做 UPDATE**（最后一次为准）。
        2. **补种**：详情接口在 ``price_history`` 完全无记录时，通过
           ``infer_detail_seed_price``（比价组 / 关键词检索现价）+ ``ensure_price_history_seed``
           写入**当天一条** seed，仅用于图表与「历史最低」等不空跑；**不会**在用户每次打开详情时自动追加新日期。
        3. **慢慢买**：浏览器自动化解析写入 ``price_history_external``（键为平台 ``product_id`` 字符串），
           与店内走势在图表侧叠加展示；**不会自动回填进** ``price_history``。

        常见产品向问题：若未跑定时爬虫，多数商品长期只有 0～1 个点；详情「历史最低」可能仅反映自建库而非慢慢买全长曲线。
        """
        raw = price_data.get("price")
        try:
            price_val = Decimal(str(raw))
        except (InvalidOperation, TypeError, ValueError, ArithmeticError):
            logger.warning(
                "insert_price_history skipped: invalid price product_id=%s raw=%r",
                product_id,
                raw,
            )
            return False
        if not price_val.is_finite() or price_val <= 0:
            logger.warning(
                "insert_price_history skipped: non-positive price product_id=%s price=%s",
                product_id,
                price_val,
            )
            return False

        if record_date is None:
            record_date = date.today()

        existing = PriceHistory.query.filter_by(
            product_id=product_id, record_date=record_date
        ).first()

        created_new = existing is None
        if existing:
            existing.price = price_val
            existing.original_price = price_data.get("original_price")
            existing.discount = price_data.get("discount")
            existing.sales_volume = price_data.get("sales_volume")
            existing.good_rate = price_data.get("good_rate")
        else:
            sa_db.session.add(
                PriceHistory(
                    product_id=product_id,
                    price=price_val,
                    original_price=price_data.get("original_price"),
                    discount=price_data.get("discount"),
                    sales_volume=price_data.get("sales_volume"),
                    good_rate=price_data.get("good_rate"),
                    record_date=record_date,
                )
            )
        try:
            sa_db.session.commit()
            if created_new:
                try:
                    from services.crawl_runner import crawl_notify_price_saved

                    crawl_notify_price_saved(product_id, price_data)
                except Exception:
                    pass
            return True
        except Exception as exc:
            logger.exception("insert_price_history failed: %s", exc)
            sa_db.session.rollback()
            return False

    def get_price_history(self, product_id: int) -> List[Dict[str, Any]]:
        rows = (
            PriceHistory.query.filter_by(product_id=product_id)
            .order_by(PriceHistory.record_date.asc())
            .all()
        )
        return [_price_history_row_dict(r) for r in rows]

    def ensure_price_history_seed(self, product_id: int, seed_price: Any = None) -> bool:
        """本条商品在 price_history 中完全无记录时，用有效 seed_price 写入当天一条（便于图表与展示）。"""
        cnt = sa_db.session.scalar(
            select(func.count())
            .select_from(PriceHistory)
            .where(PriceHistory.product_id == product_id)
        )
        if int(cnt or 0) > 0:
            return False
        if seed_price is None:
            return False
        try:
            v = float(seed_price)
        except (TypeError, ValueError):
            return False
        if v <= 0:
            return False
        return self.insert_price_history(product_id, {"price": v})

    def infer_detail_seed_price(
        self,
        product_id: int,
        keyword: Optional[str],
        compare_group: Optional[List[Dict[str, Any]]],
    ) -> Optional[float]:
        """比价条或搜索结果中可见的报价，用于给无历史记录的商品补一条当日价。"""
        for p in compare_group or []:
            if int(p.get("id") or 0) != int(product_id):
                continue
            pr = p.get("price")
            if pr is not None:
                try:
                    fv = float(pr)
                    if fv > 0:
                        return fv
                except (TypeError, ValueError):
                    pass
            break
        kw = (keyword or "").strip()
        if not kw:
            return None
        for p in self.search_products(kw, None):
            if int(p.get("id") or 0) != int(product_id):
                continue
            pr = p.get("price")
            if pr is None:
                return None
            try:
                fv = float(pr)
                return fv if fv > 0 else None
            except (TypeError, ValueError):
                return None
        return None

    def enrich_recommendation_rows(
        self,
        rows: List[Dict[str, Any]],
        keyword: Optional[str],
        *,
        fallback_title: Optional[str] = None,
    ) -> None:
        """同类/猜你喜欢：无 join 到价格时，尝试用关键词检索价并补 seed + 回写展示字段。"""
        base_kw = (keyword or "").strip()
        if not base_kw and fallback_title:
            base_kw = (fallback_title or "").strip()[:80]
        for r in rows:
            pid = int(r.get("id") or 0)
            if not pid:
                continue
            pr = r.get("price")
            try:
                has_price = pr is not None and float(pr) > 0
            except (TypeError, ValueError):
                has_price = False
            if has_price:
                continue
            seed = self.infer_detail_seed_price(pid, base_kw, None)
            if not seed or seed <= 0:
                continue
            self.ensure_price_history_seed(pid, seed)
            hist = self.get_price_history(pid)
            if hist:
                try:
                    r["price"] = float(hist[-1]["price"])
                except (KeyError, TypeError, ValueError):
                    r["price"] = seed
            else:
                r["price"] = seed

    def get_historical_min_prices(self, product_ids: List[int]) -> Dict[int, float]:
        """各商品在库内的历史最低价（用于订阅列表等）。"""
        ids = [int(x) for x in product_ids if x]
        if not ids:
            return {}
        in_b = bindparam("ids", expanding=True)
        sql = text(
            """
            SELECT product_id, MIN(price) AS mn
            FROM price_history
            WHERE product_id IN :ids
            GROUP BY product_id
            """
        ).bindparams(in_b)
        rows = sa_db.session.execute(sql, {"ids": ids})
        out: Dict[int, float] = {}
        for r in rows:
            m = r._mapping
            pid = int(m["product_id"])
            v = m["mn"]
            if v is not None:
                out[pid] = float(v)
        return out

    def delete_product_by_platform_external(
        self, platform: str, external_product_id: str
    ) -> bool:
        """按平台 + 平台商品 ID 删除商品及其价格历史（订阅等依赖 CASCADE）。"""
        ext = (external_product_id or "").strip()
        if not ext:
            return False
        row = Product.query.filter_by(
            platform=platform, external_product_id=ext
        ).first()
        if not row:
            return False
        try:
            sa_db.session.delete(row)
            sa_db.session.commit()
            return True
        except Exception as exc:
            logger.exception("delete_product_by_platform_external failed: %s", exc)
            sa_db.session.rollback()
            return False

    def get_internal_id_by_platform_external(
        self, platform: str, external_product_id: str
    ) -> Optional[int]:
        ext = (external_product_id or "").strip()
        if not ext:
            return None
        row = Product.query.filter_by(
            platform=platform, external_product_id=ext
        ).first()
        return int(row.id) if row else None

    def get_products_by_ids(
        self,
        ids: List[int],
        platform: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """按主键 ID 列表拉取商品 + 最新价格（与 search_products 行结构一致）。"""
        clean_ids: List[int] = []
        for i in ids or []:
            try:
                clean_ids.append(int(i))
            except (TypeError, ValueError):
                continue
        if not clean_ids:
            return []
        # 去重且保持顺序
        seen: set[int] = set()
        ordered: List[int] = []
        for i in clean_ids:
            if i not in seen:
                seen.add(i)
                ordered.append(i)
        in_sql = ",".join(str(i) for i in ordered)
        plat_sql = ""
        params: Dict[str, Any] = {}
        if platform:
            plat_sql = " AND p.platform = :plat"
            params["plat"] = platform
        sql = f"""
            SELECT p.*, ph.price, ph.original_price, ph.discount, ph.sales_volume,
                   ph.good_rate, ph.record_date
            FROM products p
            LEFT JOIN (
                SELECT product_id, price, original_price, discount, sales_volume,
                       good_rate, record_date,
                       ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                FROM price_history
            ) ph ON p.id = ph.product_id AND ph.rn = 1
            WHERE p.id IN ({in_sql}) {plat_sql}
        """
        rows = sa_db.session.execute(text(sql), params)
        by_id = {dict(r._mapping)["id"]: dict(r._mapping) for r in rows}
        return [by_id[i] for i in ordered if i in by_id]

    def attach_crawl_comparisons(
        self,
        rows: List[Dict[str, Any]],
        comparisons: Optional[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """把任务 result_summary.product_comparisons 合并进查询行（不改变库表）。"""
        if not comparisons:
            return rows
        out: List[Dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            mid = d.get("id")
            if mid is None:
                out.append(d)
                continue
            m = comparisons.get(str(int(mid)))
            if isinstance(m, dict):
                d["kept_reason"] = m.get("kept_reason") or ""
                d["beaten_by"] = m.get("beaten_by") or []
            out.append(d)
        return out

    def search_products(
        self, keyword: str, platform: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        kw = f"%{keyword}%"
        if platform:
            sql = """
                SELECT p.*, ph.price, ph.original_price, ph.discount, ph.sales_volume,
                       ph.good_rate, ph.record_date
                FROM products p
                LEFT JOIN (
                    SELECT product_id, price, original_price, discount, sales_volume,
                           good_rate, record_date,
                           ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                    FROM price_history
                ) ph ON p.id = ph.product_id AND ph.rn = 1
                WHERE p.title LIKE :kw AND p.platform = :plat
                ORDER BY ph.price ASC
            """
            rows = sa_db.session.execute(text(sql), {"kw": kw, "plat": platform})
        else:
            sql = """
                SELECT p.*, ph.price, ph.original_price, ph.discount, ph.sales_volume,
                       ph.good_rate, ph.record_date
                FROM products p
                LEFT JOIN (
                    SELECT product_id, price, original_price, discount, sales_volume,
                           good_rate, record_date,
                           ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                    FROM price_history
                ) ph ON p.id = ph.product_id AND ph.rn = 1
                WHERE p.title LIKE :kw
                ORDER BY ph.price ASC
            """
            rows = sa_db.session.execute(text(sql), {"kw": kw})
        out = [dict(r._mapping) for r in rows]
        return self._maybe_precision_filter_rows(keyword, out)

    @staticmethod
    def _crawl_keyword_variants(keyword: str) -> List[str]:
        """生成若干标题 LIKE 候选：完整词、前缀缩短、英文连续片段。"""
        import re

        k = (keyword or "").strip()
        if not k:
            return []
        variants: List[str] = []
        for length in range(len(k), 1, -1):
            part = k[:length]
            if len(part) >= 2 and part not in variants:
                variants.append(part)
            if len(variants) >= 8:
                break
        for m in re.finditer(r"[A-Za-z]{2,}", k):
            t = m.group(0)
            low = [x.lower() for x in variants if x.isascii()]
            if t.lower() not in low and t not in variants:
                variants.append(t)
        return variants

    def search_products_for_crawl_task(
        self,
        keyword: str,
        platform: Optional[str] = None,
        task: Any = None,
    ) -> List[Dict[str, Any]]:
        """多候选关键词合并去重；仍无结果则按任务创建时间附近 + 平台回退（演示环境兜底）。"""
        merged: Dict[int, Dict[str, Any]] = {}
        order: List[int] = []
        for part in self._crawl_keyword_variants(keyword):
            for row in self.search_products(part, platform):
                rid = row["id"]
                if rid not in merged:
                    merged[rid] = row
                    order.append(rid)
        rows = [merged[i] for i in order]
        if rows or task is None:
            return rows
        return self._products_since_task_created(task, platform)

    def _products_since_task_created(
        self,
        task: Any,
        platform: Optional[str] = None,
        minutes_before: int = 15,
        limit: int = 800,
    ) -> List[Dict[str, Any]]:
        from datetime import timedelta

        allowed = ("taobao", "jingdong", "pinduoduo", "suning")
        if platform and platform in allowed:
            plats = [platform]
        else:
            try:
                plats = [p for p in task.platforms_list() if p in allowed]
            except Exception:
                plats = []
            if not plats:
                plats = list(allowed)
        created = getattr(task, "created_at", None)
        if created is None:
            return []
        since = created - timedelta(minutes=minutes_before)
        in_clause = ",".join(repr(p) for p in plats)
        sql = f"""
            SELECT p.*, ph.price, ph.original_price, ph.discount, ph.sales_volume,
                   ph.good_rate, ph.record_date
            FROM products p
            LEFT JOIN (
                SELECT product_id, price, original_price, discount, sales_volume,
                       good_rate, record_date,
                       ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                FROM price_history
            ) ph ON p.id = ph.product_id AND ph.rn = 1
            WHERE p.platform IN ({in_clause}) AND p.updated_at >= :since
            ORDER BY p.updated_at DESC
            LIMIT :lim
        """
        rows = sa_db.session.execute(text(sql), {"since": since, "lim": limit})
        return [dict(r._mapping) for r in rows]

    def get_product_by_id(self, product_id: int) -> Optional[Dict[str, Any]]:
        row = sa_db.session.get(Product, product_id)
        if not row:
            return None
        d = row.to_dict()
        d["product_id"] = row.external_product_id
        return d

    def add_cookie(self, platform: str, cookie_text: str) -> bool:
        sa_db.session.add(
            CookiePoolEntry(platform=platform, cookie_text=cookie_text)
        )
        try:
            sa_db.session.commit()
            return True
        except Exception as exc:
            logger.exception("add_cookie failed: %s", exc)
            sa_db.session.rollback()
            return False

    def get_valid_cookies(self, platform: str) -> List[Dict[str, Any]]:
        rows = CookiePoolEntry.query.filter_by(platform=platform, is_valid=True).all()
        return [
            {
                "id": r.id,
                "platform": r.platform,
                "cookie_text": r.cookie_text,
                "is_valid": r.is_valid,
                "last_used": r.last_used,
                "created_at": r.created_at,
            }
            for r in rows
        ]

    def add_proxy(self, ip: str, port: int, protocol: str = "http") -> bool:
        sa_db.session.add(
            ProxyPoolEntry(ip=ip, port=port, protocol=protocol)
        )
        try:
            sa_db.session.commit()
            return True
        except Exception as exc:
            logger.exception("add_proxy failed: %s", exc)
            sa_db.session.rollback()
            return False

    def get_valid_proxies(self) -> List[Dict[str, Any]]:
        rows = (
            ProxyPoolEntry.query.filter_by(is_valid=True)
            .order_by(text("RAND()"))
            .limit(10)
            .all()
        )
        return [
            {
                "id": r.id,
                "ip": r.ip,
                "port": r.port,
                "protocol": r.protocol,
                "is_valid": r.is_valid,
                "success_count": r.success_count,
                "fail_count": r.fail_count,
                "last_used": r.last_used,
                "created_at": r.created_at,
            }
            for r in rows
        ]

    def get_cross_platform_by_keyword(self, keyword: str) -> List[Dict[str, Any]]:
        """Each platform's current lowest-price row for this search keyword (title LIKE)."""
        products = self.search_products(keyword, None)
        by_plat: Dict[str, Dict[str, Any]] = {}
        for p in products:
            plat = p["platform"]
            pr = p.get("price")
            if pr is None:
                continue
            fp = float(pr)
            existing = by_plat.get(plat)
            if existing is None or fp < float(existing.get("price") or 1e18):
                by_plat[plat] = p
        items = list(by_plat.values())
        items.sort(key=lambda x: float(x.get("price") or 1e18))
        return items

    def get_manmanbuy_price_points(self, internal_product_id: int) -> List[Dict[str, Any]]:
        row = sa_db.session.get(Product, internal_product_id)
        if not row:
            return []
        try:
            stmt = (
                select(PriceHistoryExternal)
                .where(
                    PriceHistoryExternal.product_id == row.external_product_id,
                    PriceHistoryExternal.platform == row.platform,
                    PriceHistoryExternal.data_source == "manmanbuy",
                )
                .order_by(PriceHistoryExternal.price_date.asc())
            )
            ext_rows = sa_db.session.scalars(stmt).all()
        except Exception as exc:  # pragma: no cover - missing table / DB variance
            logger.warning("get_manmanbuy_price_points failed: %s", exc)
            return []
        out: List[Dict[str, Any]] = []
        for r in ext_rows:
            out.append(
                {
                    "price_date": r.price_date.isoformat() if r.price_date else None,
                    "price": float(r.price) if r.price is not None else None,
                }
            )
        raw_n = len(out)
        out = _filter_manmanbuy_contiguous_cluster(out)
        if raw_n and len(out) < raw_n:
            logger.info(
                "manmanbuy points cluster filter: %s -> %s (product_id=%s)",
                raw_n,
                len(out),
                internal_product_id,
            )
        return out

    def get_manmanbuy_insight(self, internal_product_id: int) -> Dict[str, Any]:
        """返回详情页展示所需的慢慢买说明信息。"""
        row = sa_db.session.get(Product, internal_product_id)
        if not row:
            return {"has_data": False}
        try:
            stmt = (
                select(PriceHistoryExternal)
                .where(
                    PriceHistoryExternal.product_id == row.external_product_id,
                    PriceHistoryExternal.platform == row.platform,
                    PriceHistoryExternal.data_source == "manmanbuy",
                )
                .order_by(PriceHistoryExternal.price_date.asc())
            )
            ext_rows = sa_db.session.scalars(stmt).all()
        except Exception as exc:  # pragma: no cover
            logger.warning("get_manmanbuy_insight failed: %s", exc)
            return {"has_data": False}
        if not ext_rows:
            return {"has_data": False}

        latest = ext_rows[-1]
        prev = ext_rows[-2] if len(ext_rows) >= 2 else None
        latest_price = float(latest.price) if latest.price is not None else None
        prev_price = float(prev.price) if prev and prev.price is not None else None
        change_since_prev = None
        change_rate_percent = None
        change_direction = "flat"
        if latest_price is not None and prev_price is not None:
            change_since_prev = round(latest_price - prev_price, 2)
            if abs(change_since_prev) < 0.005:
                change_direction = "flat"
            elif change_since_prev > 0:
                change_direction = "up"
            else:
                change_direction = "down"
            if prev_price > 0:
                change_rate_percent = round((change_since_prev / prev_price) * 100.0, 2)

        latest_mmb_date = latest.price_date.isoformat() if latest.price_date else None
        matched_title = ""
        detail_url = ""
        for r in reversed(ext_rows):
            if not matched_title and (r.matched_name or "").strip():
                matched_title = (r.matched_name or "").strip()
            if not detail_url and (r.mmb_detail_url or "").strip():
                detail_url = (r.mmb_detail_url or "").strip()
            if matched_title and detail_url:
                break

        cutoff = date.today() - timedelta(days=30)
        recent = [r for r in ext_rows if r.price_date and r.price_date >= cutoff]
        if not recent:
            recent = ext_rows
        low_row = min(recent, key=lambda r: float(r.price) if r.price is not None else 1e18)
        high_row = max(recent, key=lambda r: float(r.price) if r.price is not None else -1)

        return {
            "has_data": True,
            "matched_title": matched_title or None,
            "latest_history_date": latest_mmb_date,
            "latest_price": latest_price,
            "previous_price": prev_price,
            "change_since_prev": change_since_prev,
            "change_rate_percent": change_rate_percent,
            "change_direction": change_direction,
            "change_direction_label": (
                "上涨" if change_direction == "up" else "下降" if change_direction == "down" else "持平"
            ),
            "lowest_30d_price": float(low_row.price) if low_row.price is not None else None,
            "lowest_30d_date": low_row.price_date.isoformat() if low_row.price_date else None,
            "highest_30d_price": float(high_row.price) if high_row.price is not None else None,
            "highest_30d_date": high_row.price_date.isoformat() if high_row.price_date else None,
            "mmb_detail_url": detail_url or None,
            "is_recommended": bool(latest.is_recommended),
            "recommended_note": latest.recommended_note,
        }

    def get_compare_series_detail(self, keyword: str) -> Dict[str, Any]:
        """多平台库内价格线 + 慢慢买叠加（与最近入库日同一天为实线，否则虚线）。"""
        group = self.get_cross_platform_by_keyword(keyword)
        if not group:
            return {
                "dates": [],
                "series": {},
                "mmb_solid": {},
                "mmb_dashed": {},
                "mmb_meta": {},
                "lowest_platform": None,
                "lowest_price": None,
            }
        all_dates: set[str] = set()
        internal_maps: Dict[str, Dict[str, float]] = {}
        latest_internal: Dict[str, Optional[str]] = {}
        lowest_plat = None
        lowest_val = None
        for p in group:
            plat = p["platform"]
            pid = int(p["id"])
            hist = self.get_price_history(pid)
            mapping = {str(h["record_date"]): float(h["price"]) for h in hist}
            if not mapping and p.get("price") is not None:
                try:
                    snap = float(p["price"])
                    if snap > 0:
                        mapping = {date.today().isoformat(): snap}
                except (TypeError, ValueError):
                    pass
            internal_maps[plat] = mapping
            all_dates.update(mapping.keys())
            latest_internal[plat] = max(mapping.keys()) if mapping else None
            cp = p.get("price")
            if cp is not None:
                fv = float(cp)
                if lowest_val is None or fv < lowest_val:
                    lowest_val = fv
                    lowest_plat = plat

        mmb_maps: Dict[str, Dict[str, float]] = {}
        mmb_meta: Dict[str, Any] = {}
        for p in group:
            plat = p["platform"]
            pid = int(p["id"])
            pts = self.get_manmanbuy_price_points(pid)
            if not pts:
                mmb_maps[plat] = {}
                mmb_meta[plat] = {"has_data": False, "disclaimer": None, "latest_mmb_date": None}
                continue
            mdb: Dict[str, float] = {}
            for x in pts:
                d, pr = x.get("price_date"), x.get("price")
                if d and pr is not None:
                    mdb[str(d)] = float(pr)
                    all_dates.add(str(d))
            mmb_maps[plat] = mdb
            last_mmb = max(mdb.keys()) if mdb else None
            ing = latest_internal.get(plat)
            disclaimer = None
            if last_mmb and ing and last_mmb != ing:
                disclaimer = f"数据来源：慢慢买（{last_mmb}）"
            elif last_mmb and not ing:
                disclaimer = f"数据来源：慢慢买（{last_mmb}）"
            mmb_meta[plat] = {
                "has_data": True,
                "disclaimer": disclaimer,
                "latest_mmb_date": last_mmb,
            }

        dates_sorted = sorted(all_dates)
        series_out: Dict[str, List[Optional[float]]] = {}
        mmb_solid: Dict[str, List[Optional[float]]] = {}
        mmb_dashed: Dict[str, List[Optional[float]]] = {}
        for plat, imap in internal_maps.items():
            series_out[plat] = [imap.get(d) for d in dates_sorted]
            limap = mmb_maps.get(plat) or {}
            ling = latest_internal.get(plat)
            sv: List[Optional[float]] = []
            dv: List[Optional[float]] = []
            for d in dates_sorted:
                mv = limap.get(d)
                if mv is None:
                    sv.append(None)
                    dv.append(None)
                    continue
                if ling is not None and d == ling:
                    sv.append(mv)
                    dv.append(None)
                else:
                    sv.append(None)
                    dv.append(mv)
            mmb_solid[plat] = sv
            mmb_dashed[plat] = dv

        return {
            "dates": dates_sorted,
            "series": series_out,
            "mmb_solid": mmb_solid,
            "mmb_dashed": mmb_dashed,
            "mmb_meta": mmb_meta,
            "lowest_platform": lowest_plat,
            "lowest_price": lowest_val,
        }

    def get_platform_analytics_bundle(self, platform: str) -> Dict[str, Any]:
        from datetime import timedelta

        out: Dict[str, Any] = {
            "product_count": 0,
            "price_buckets": [],
            "top_products": [],
            "trend_7d": {"labels": [], "counts": []},
            "trend_30d": {"labels": [], "counts": []},
        }
        try:
            out["product_count"] = (
                sa_db.session.execute(
                    text("SELECT COUNT(*) FROM products WHERE platform = :p"),
                    {"p": platform},
                ).scalar()
                or 0
            )
            bsql = """
                WITH latest AS (
                    SELECT product_id, price, record_date,
                           ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                    FROM price_history
                )
                SELECT
                    CASE
                        WHEN ph.price < 100 THEN '0-99'
                        WHEN ph.price < 500 THEN '100-499'
                        WHEN ph.price < 2000 THEN '500-1999'
                        ELSE '2000+'
                    END AS bucket,
                    COUNT(*) AS cnt
                FROM products p
                INNER JOIN latest ph ON ph.product_id = p.id AND ph.rn = 1
                WHERE p.platform = :p
                GROUP BY bucket
            """
            rows = sa_db.session.execute(text(bsql), {"p": platform})
            order = ["0-99", "100-499", "500-1999", "2000+"]
            bucket_map = {str(r._mapping["bucket"]): int(r._mapping["cnt"]) for r in rows}
            out["price_buckets"] = [{"label": lab, "count": bucket_map.get(lab, 0)} for lab in order]

            topsql = """
                SELECT p.id, p.title, p.platform, p.shop_name, ph.price, ph.record_date
                FROM products p
                INNER JOIN (
                    SELECT product_id, price, record_date,
                           ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                    FROM price_history
                ) ph ON p.id = ph.product_id AND ph.rn = 1
                WHERE p.platform = :p
                ORDER BY ph.record_date DESC, ph.price ASC
                LIMIT 10
            """
            tops = sa_db.session.execute(text(topsql), {"p": platform})
            for r in tops:
                drow = dict(r._mapping)
                if drow.get("record_date") is not None:
                    drow["record_date"] = str(drow["record_date"])
                if drow.get("price") is not None:
                    drow["price"] = float(drow["price"])
                out["top_products"].append(drow)

            def fill_trend(days: int) -> Dict[str, List[Any]]:
                sql = """
                    SELECT ph.record_date AS d, COUNT(*) AS cnt
                    FROM price_history ph
                    INNER JOIN products p ON p.id = ph.product_id
                    WHERE p.platform = :p AND ph.record_date >= DATE_SUB(CURDATE(), INTERVAL :days DAY)
                    GROUP BY ph.record_date
                    ORDER BY ph.record_date
                """
                trows = sa_db.session.execute(text(sql), {"p": platform, "days": days}).all()
                by_d = {str(r._mapping["d"]): int(r._mapping["cnt"]) for r in trows}
                cur = date.today()
                labels: List[str] = []
                counts: List[int] = []
                for i in range(days - 1, -1, -1):
                    d = (cur - timedelta(days=i)).isoformat()
                    labels.append(d)
                    counts.append(by_d.get(d, 0))
                return {"labels": labels, "counts": counts}

            out["trend_7d"] = fill_trend(7)
            out["trend_30d"] = fill_trend(30)
        except Exception as exc:
            logger.warning("get_platform_analytics_bundle failed: %s", exc)
        return out

    # ---------- 首页数据方法 ----------

    def get_home_stats(self) -> Dict[str, Any]:
        """首页统计：商品总数、今日价格记录、活跃任务、平台数。"""
        stats: Dict[str, Any] = {}
        try:
            stats["product_count"] = sa_db.session.execute(
                text("SELECT COUNT(*) FROM products")
            ).scalar() or 0
            stats["price_records"] = sa_db.session.execute(
                text("SELECT COUNT(*) FROM price_history")
            ).scalar() or 0
            stats["platform_count"] = sa_db.session.execute(
                text("SELECT COUNT(DISTINCT platform) FROM products")
            ).scalar() or 0
            stats["today_records"] = sa_db.session.execute(
                text("SELECT COUNT(*) FROM price_history WHERE record_date = CURDATE()")
            ).scalar() or 0
        except Exception as exc:
            logger.warning("get_home_stats failed: %s", exc)
            stats = {"product_count": 0, "price_records": 0, "platform_count": 0, "today_records": 0}
        return stats

    def get_platform_stats(self) -> Dict[str, int]:
        """各 platform 商品数量（首页侧边栏快速入口等）。"""
        try:
            rows = sa_db.session.execute(
                text("SELECT platform, CAST(COUNT(*) AS SIGNED) AS cnt FROM products GROUP BY platform")
            ).all()
            return {str(r._mapping["platform"]): int(r._mapping["cnt"] or 0) for r in rows}
        except Exception as exc:
            logger.warning("get_platform_stats failed: %s", exc)
            return {}

    def get_recent_products(
        self, limit: int = 24, platform: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """获取最近有价格记录的商品（用于首页展示），按最新价格日期降序。"""
        plat_clause = ""
        params: Dict[str, Any] = {"lim": limit}
        if platform and platform.strip():
            plat_clause = " AND p.platform = :plat "
            params["plat"] = platform.strip()
        sql = f"""
            SELECT p.*, ph.price, ph.original_price, ph.discount, ph.sales_volume,
                   ph.good_rate, ph.record_date
            FROM products p
            INNER JOIN (
                SELECT product_id, price, original_price, discount, sales_volume,
                       good_rate, record_date,
                       ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                FROM price_history
            ) ph ON p.id = ph.product_id AND ph.rn = 1
            WHERE 1=1 {plat_clause}
            ORDER BY ph.record_date DESC, p.id DESC
            LIMIT :lim
        """
        rows = sa_db.session.execute(text(sql), params)
        return [dict(r._mapping) for r in rows]

    def get_paginated_feed(
        self,
        *,
        platform: Optional[str] = None,
        price_min: Optional[float] = None,
        price_max: Optional[float] = None,
        sort_by: str = "latest",
        page: int = 1,
        page_size: int = 8,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """首页/列表分页：基于商品最新一条价格记录进行平台/价格筛选与分页。

        返回 (rows, total_count)。``sort_by`` 取 ``latest``（默认，按最新记录日期降序）
        或 ``earliest``（按最新记录日期升序，即"最早更新的在前"）。
        """
        page = max(1, int(page or 1))
        page_size = max(1, min(int(page_size or 8), 60))
        offset = (page - 1) * page_size

        clauses: List[str] = ["1=1"]
        params: Dict[str, Any] = {}
        if platform and platform.strip():
            clauses.append("p.platform = :plat")
            params["plat"] = platform.strip()
        if price_min is not None:
            clauses.append("ph.price >= :pmin")
            params["pmin"] = float(price_min)
        if price_max is not None:
            clauses.append("ph.price <= :pmax")
            params["pmax"] = float(price_max)
        where_sql = " AND ".join(clauses)

        order_dir = "ASC" if str(sort_by).lower() in ("earliest", "asc", "date_asc") else "DESC"

        base_join = """
            FROM products p
            INNER JOIN (
                SELECT product_id, price, original_price, discount, sales_volume,
                       good_rate, record_date,
                       ROW_NUMBER() OVER (
                           PARTITION BY product_id
                           ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END,
                                    record_date DESC
                       ) AS rn
                FROM price_history
            ) ph ON p.id = ph.product_id AND ph.rn = 1
            WHERE {where}
        """.format(where=where_sql)

        count_sql = f"SELECT COUNT(*) AS cnt {base_join}"
        list_sql = f"""
            SELECT p.*, ph.price, ph.original_price, ph.discount, ph.sales_volume,
                   ph.good_rate, ph.record_date
            {base_join}
            ORDER BY ph.record_date {order_dir}, p.id DESC
            LIMIT :lim OFFSET :off
        """

        list_params = dict(params, lim=page_size, off=offset)
        try:
            total = int(
                sa_db.session.execute(text(count_sql), params).scalar() or 0
            )
            rows = sa_db.session.execute(text(list_sql), list_params)
            return [dict(r._mapping) for r in rows], total
        except Exception as exc:
            logger.warning("get_paginated_feed failed: %s", exc)
            return [], 0

    def get_hot_products(
        self, limit: int = 24, platform: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """首页热门：按浏览次数（browse_history）为主，其次为最近更新。"""
        plat_clause = ""
        params: Dict[str, Any] = {"lim": limit}
        if platform and platform.strip():
            plat_clause = " AND p.platform = :plat "
            params["plat"] = platform.strip()
        sql = f"""
            SELECT p.*, ph.price, ph.original_price, ph.discount, ph.sales_volume,
                   ph.good_rate, ph.record_date,
                   COALESCE(v.cnt, 0) AS browse_score
            FROM products p
            INNER JOIN (
                SELECT product_id, price, original_price, discount, sales_volume,
                       good_rate, record_date,
                       ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                FROM price_history
            ) ph ON p.id = ph.product_id AND ph.rn = 1
            LEFT JOIN (
                SELECT product_id, COUNT(*) AS cnt FROM browse_history GROUP BY product_id
            ) v ON v.product_id = p.id
            WHERE 1=1 {plat_clause}
            ORDER BY browse_score DESC, ph.record_date DESC, p.id DESC
            LIMIT :lim
        """
        try:
            rows = sa_db.session.execute(text(sql), params)
            return [dict(r._mapping) for r in rows]
        except Exception as exc:
            logger.warning("get_hot_products fallback to recent: %s", exc)
            return self.get_recent_products(limit, platform)

    @staticmethod
    def _titles_likely_same_sku(title_a: str, title_b: str) -> bool:
        """两条标题是否像同一商品的多平台抓取，用于安全借用主图（避免跨 SKU）。"""
        a = (title_a or "").strip()
        b = (title_b or "").strip()
        if not a or not b:
            return False
        mlen = min(len(a), len(b))
        for k in (14, 12, 10, 8, 7):
            if mlen >= k and a[:k] == b[:k]:
                return True
        n = min(len(a), len(b), 16)
        if n < 6:
            return False
        if a[:n] in b or b[:n] in a:
            return True
        if len(a) >= 12 and len(b) >= 12 and a[:12] == b[:12]:
            return True
        return False

    def find_main_image_peer_row(
        self, internal_id: int, *, replace_existing: bool = False
    ) -> Optional[Dict[str, Any]]:
        """查找可借用的主图记录。replace_existing=True 时在已有 main_image 时仍寻找更可靠的同款 peer（如死链）。"""
        row = sa_db.session.get(Product, int(internal_id))
        if not row:
            return None
        cur_img = (row.main_image or "").strip()
        if cur_img and not replace_existing:
            return None
        base = (row.title or "").strip()
        if len(base) < 6:
            return None
        for length in (22, 18, 14, 10, 8):
            if length > len(base):
                continue
            pref_pattern = base[:length] + "%"
            sql = text(
                """
                SELECT id, title, platform, main_image
                FROM products
                WHERE id != :xid
                  AND main_image IS NOT NULL AND TRIM(main_image) != ''
                  AND title LIKE :tpref
                ORDER BY updated_at DESC
                LIMIT 24
                """
            )
            try:
                hits = sa_db.session.execute(sql, {"xid": int(internal_id), "tpref": pref_pattern})
            except Exception as exc:
                logger.warning("find_main_image_peer_row: %s", exc)
                continue
            for hit in hits:
                m = dict(hit._mapping)
                peer_title = (m.get("title") or "").strip()
                if not self._titles_likely_same_sku(base, peer_title):
                    continue
                img = (m.get("main_image") or "").strip()
                if not img:
                    continue
                if replace_existing and cur_img and img.rstrip("/") == cur_img.rstrip("/"):
                    continue
                return m
        return None

    def backfill_main_image_from_title_peers(
        self, internal_id: int, *, replace_existing: bool = False
    ) -> bool:
        """从同质标题 peer 写回 main_image；replace_existing 允许覆盖已有 URL（整治 CDN 死链）。"""
        row = sa_db.session.get(Product, int(internal_id))
        if not row:
            return False
        cur_img = (row.main_image or "").strip()
        if cur_img and not replace_existing:
            return False
        peer = self.find_main_image_peer_row(internal_id, replace_existing=replace_existing)
        if not peer:
            return False
        img = (peer.get("main_image") or "").strip()
        if not img:
            return False
        plat = (row.platform or "").strip()
        if plat == "jingdong":
            try:
                from utils.jd_image_url import normalize_jd_cdn_image_url

                img = normalize_jd_cdn_image_url(str(img)) or img
            except Exception:
                pass
        row.main_image = str(img)[:500]
        try:
            sa_db.session.commit()
            logger.info(
                "backfill main_image internal_id=%s from peer_id=%s replace_existing=%s",
                internal_id,
                peer.get("id"),
                replace_existing,
            )
            return True
        except Exception as exc:
            logger.warning("backfill main_image commit failed: %s", exc)
            sa_db.session.rollback()
            return False

    def record_browse_history(self, user_id: int, product_id: int) -> None:
        try:
            from models.orm_models import BrowseHistory

            sa_db.session.add(BrowseHistory(user_id=user_id, product_id=product_id))
            sa_db.session.commit()
        except Exception as exc:
            logger.warning("record_browse_history: %s", exc)
            sa_db.session.rollback()

    def get_today_price_drops(
        self, platforms: List[str], limit: int = 24
    ) -> List[Dict[str, Any]]:
        """今日相对上一笔记录降价幅度最大的商品（最新一条记录须为当日）。"""
        plats = [p for p in platforms if p] or ["taobao", "jingdong", "pinduoduo", "suning"]
        in_b = bindparam("plats", expanding=True)
        sql = text(
            """
            WITH ranked AS (
                SELECT ph.product_id, ph.price AS cur_price, ph.record_date,
                       LAG(ph.price) OVER (
                           PARTITION BY ph.product_id ORDER BY ph.record_date ASC
                       ) AS prev_price,
                       ROW_NUMBER() OVER (
                           PARTITION BY ph.product_id ORDER BY ph.record_date DESC
                       ) AS rn
                FROM price_history ph
                INNER JOIN products p ON p.id = ph.product_id
                WHERE p.platform IN :plats
            )
            SELECT r.product_id AS id, p.title, p.platform, p.main_image, p.product_url,
                   r.cur_price AS price, r.prev_price AS original_price
            FROM ranked r
            INNER JOIN products p ON p.id = r.product_id
            WHERE r.rn = 1
              AND r.record_date = CURDATE()
              AND r.prev_price IS NOT NULL AND r.prev_price > 0
              AND r.cur_price IS NOT NULL AND r.cur_price < r.prev_price
            ORDER BY (r.prev_price - r.cur_price) / r.prev_price DESC
            LIMIT :lim
            """
        ).bindparams(in_b)
        try:
            rows = sa_db.session.execute(sql, {"plats": plats, "lim": limit})
            out = []
            for row in rows:
                m = dict(row._mapping)
                cur = float(m["price"]) if m.get("price") is not None else 0
                prev = float(m["original_price"]) if m.get("original_price") is not None else 0
                m["drop_pct"] = round((prev - cur) / prev * 100, 1) if prev > 0 else 0
                out.append(m)
            return out
        except Exception as exc:
            logger.warning("get_today_price_drops failed: %s", exc)
            return []

    def get_hot_under_category_root(
        self, root_category_id: int, platforms: List[str], limit: int = 4
    ) -> List[Dict[str, Any]]:
        """一级分类树下最近更新的商品 TopN。"""
        plats = [p for p in platforms if p] or ["taobao", "jingdong", "pinduoduo", "suning"]
        cids = self.get_descendant_category_ids(root_category_id)
        if not cids:
            return []
        in_c = bindparam("cids", expanding=True)
        in_b = bindparam("plats", expanding=True)
        sql = text(
            """
            SELECT sub.* FROM (
                SELECT p.id, p.product_id, p.platform, p.title, p.main_image, p.shop_name,
                       p.product_url, p.created_at, p.updated_at,
                       ph.price, ph.original_price, ph.discount, ph.sales_volume,
                       ph.good_rate, ph.record_date,
                       ROW_NUMBER() OVER (
                           PARTITION BY p.id ORDER BY ph.record_date DESC
                       ) AS prn
                FROM products p
                INNER JOIN product_categories pc ON pc.product_id = p.id
                INNER JOIN (
                    SELECT product_id, price, original_price, discount, sales_volume,
                           good_rate, record_date,
                           ROW_NUMBER() OVER (
                               PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC
                           ) AS rn
                    FROM price_history
                ) ph ON p.id = ph.product_id AND ph.rn = 1
                WHERE pc.category_id IN :cids AND p.platform IN :plats
            ) sub
            WHERE sub.prn = 1
            ORDER BY sub.record_date DESC
            LIMIT :lim
            """
        ).bindparams(in_c, in_b)
        try:
            rows = sa_db.session.execute(sql, {"cids": cids, "plats": plats, "lim": limit})
            return [dict(r._mapping) for r in rows]
        except Exception as exc:
            logger.warning("get_hot_under_category_root failed: %s", exc)
            return []

    def search_title_suggestions(self, q: str, limit: int = 8) -> List[str]:
        """标题前缀模糊联想（仅非空前缀）。"""
        q = (q or "").strip()
        if len(q) < 1:
            return []
        pref = f"{q[:80]}%"
        try:
            rows = sa_db.session.execute(
                text(
                    """
                    SELECT title FROM products
                    WHERE title LIKE :pref
                    ORDER BY id DESC
                    LIMIT :lim
                    """
                ),
                {"pref": pref, "lim": limit * 3},
            )
            seen: set[str] = set()
            out: List[str] = []
            for r in rows:
                t = (dict(r._mapping).get("title") or "").strip()
                if t and t not in seen:
                    seen.add(t)
                    out.append(t)
                if len(out) >= limit:
                    break
            return out
        except Exception as exc:
            logger.warning("search_title_suggestions failed: %s", exc)
            return []

    def get_similar_products(self, product_id: int, keyword: str, limit: int = 6) -> List[Dict[str, Any]]:
        """获取同类商品推荐（同关键词搜索，排除当前商品）。"""
        kw = f"%{keyword}%"
        sql = """
            SELECT p.*, ph.price, ph.original_price, ph.discount, ph.sales_volume,
                   ph.good_rate, ph.record_date
            FROM products p
            LEFT JOIN (
                SELECT product_id, price, original_price, discount, sales_volume,
                       good_rate, record_date,
                       ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                FROM price_history
            ) ph ON p.id = ph.product_id AND ph.rn = 1
            WHERE p.title LIKE :kw AND p.id != :pid
            ORDER BY CASE WHEN ph.price IS NULL OR ph.price <= 0 THEN 1 ELSE 0 END,
                     ph.price ASC
            LIMIT :lim
        """
        rows = sa_db.session.execute(text(sql), {"kw": kw, "pid": product_id, "lim": limit})
        out = [dict(r._mapping) for r in rows]
        return self._maybe_precision_filter_rows(keyword, out)

    def replace_product_category_links(
        self, product_id: int, matches: List[Dict[str, Any]]
    ) -> None:
        # 分类结果为空时不动现有 link：避免"DELETE 又不 INSERT"导致重分类时
        # 把已有归类抹平为「未分类」（多见于 BERT 对英文 / 长尾标题返回空）。
        clean_matches = [m for m in (matches or []) if m and m.get("id") is not None]
        if not clean_matches:
            return
        ProductCategory.query.filter_by(product_id=product_id).delete()
        for m in clean_matches[:3]:
            cid = int(m["id"])
            sc = float(m.get("score") or 0.9)
            sa_db.session.add(
                ProductCategory(product_id=product_id, category_id=cid, match_score=sc)
            )
        try:
            sa_db.session.commit()
        except Exception as exc:
            logger.exception("replace_product_category_links: %s", exc)
            sa_db.session.rollback()

    def get_category_nav_tree(self) -> List[Dict[str, Any]]:
        from collections import defaultdict

        rows = Category.query.order_by(Category.sort_order, Category.id).all()
        by_parent: Dict[int, List[Category]] = defaultdict(list)
        for r in rows:
            by_parent[r.parent_id].append(r)

        def build(pid: int) -> List[Dict[str, Any]]:
            out: List[Dict[str, Any]] = []
            for c in by_parent.get(pid, []):
                out.append(
                    {
                        "id": c.id,
                        "name": c.name,
                        "level": int(c.level),
                        "children": build(c.id),
                    }
                )
            return out

        return build(0)

    def get_category_breadcrumbs(self, category_id: int) -> List[Dict[str, Any]]:
        chain: List[Dict[str, Any]] = []
        cur: Category | None = sa_db.session.get(Category, category_id)
        while cur:
            chain.append({"id": cur.id, "name": cur.name, "level": int(cur.level)})
            pid = int(cur.parent_id) if cur.parent_id else 0
            if not pid:
                break
            cur = sa_db.session.get(Category, pid)
        return list(reversed(chain))

    def get_descendant_category_ids(self, root_id: int) -> List[int]:
        from collections import defaultdict

        rows = Category.query.all()
        children: Dict[int, List[int]] = defaultdict(list)
        for r in rows:
            children[r.parent_id].append(r.id)
        seen: set[int] = set()
        stack = [root_id]
        while stack:
            cid = stack.pop()
            if cid in seen:
                continue
            seen.add(cid)
            for ch in children.get(cid, []):
                stack.append(ch)
        return list(seen)

    def search_products_by_category(
        self,
        category_id: int,
        platform: Optional[str] = None,
        brand_kw: Optional[str] = None,
        price_min: Optional[float] = None,
        price_max: Optional[float] = None,
        sort: str = "price_asc",
        limit: int = 200,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        cids = self.get_descendant_category_ids(category_id)
        if not cids:
            return []
        order_map = {
            "price_asc": "(ph.price IS NULL), ph.price ASC, p.id ASC",
            "price_desc": "(ph.price IS NULL), ph.price DESC, p.id ASC",
            "date_desc": "ph.record_date DESC, p.id DESC",
        }
        order_sql = order_map.get(sort, order_map["price_asc"])
        kw = f"%{brand_kw.strip()}%" if brand_kw and brand_kw.strip() else None
        stmt = text(
            f"""
            SELECT p.*, ph.price, ph.original_price, ph.discount, ph.sales_volume,
                   ph.good_rate, ph.record_date
            FROM products p
            INNER JOIN product_categories pc ON pc.product_id = p.id
            LEFT JOIN (
                SELECT product_id, price, original_price, discount, sales_volume,
                       good_rate, record_date,
                       ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                FROM price_history
            ) ph ON p.id = ph.product_id AND ph.rn = 1
            WHERE pc.category_id IN :cids
            AND (:plat IS NULL OR p.platform = :plat)
            AND (:kw IS NULL OR p.title LIKE :kw)
            AND (:pmin IS NULL OR ph.price IS NULL OR ph.price >= :pmin)
            AND (:pmax IS NULL OR ph.price IS NULL OR ph.price <= :pmax)
            ORDER BY {order_sql}
            LIMIT :lim OFFSET :off
            """
        ).bindparams(bindparam("cids", expanding=True))
        rows = sa_db.session.execute(
            stmt,
            {
                "cids": cids,
                "plat": platform or None,
                "kw": kw,
                "pmin": price_min,
                "pmax": price_max,
                "lim": limit,
                "off": offset,
            },
        )
        out = [dict(r._mapping) for r in rows]
        try:
            from services.category_domain_policy import filter_product_rows_for_category

            bc = self.get_category_breadcrumbs(category_id)
            path_names = [str(x.get("name") or "") for x in bc if x.get("name")]
            out = filter_product_rows_for_category(category_id, path_names, out)
        except Exception as exc:  # pragma: no cover
            logger.debug("filter_product_rows_for_category skipped: %s", exc)
        if brand_kw and str(brand_kw).strip():
            out = self._maybe_precision_filter_rows(str(brand_kw).strip(), out)
        return out

    def get_analysis_center_data(self, platforms: List[str], days: int = 30) -> Dict[str, Any]:
        from collections import defaultdict
        from datetime import timedelta

        days = max(1, min(int(days), 365))
        plats = [p for p in platforms if p] or ["taobao", "jingdong", "pinduoduo", "suning"]
        out: Dict[str, Any] = {
            "platforms": plats,
            "days": days,
            "totals": {
                "product_count": 0,
                "price_records": 0,
                "platform_count_used": len(set(plats)),
                "today_records": 0,
                "active_products": 0,
            },
            "l1_category_counts": [],
            "platform_trend": {"labels": [], "series": {}},
            "leaderboard": [],
            "price_buckets": [],
            "platform_radar": {"indicator": [], "series": []},
            "hot_activity": [],
        }
        try:
            in_b = bindparam("plats", expanding=True)
            out["totals"]["product_count"] = (
                sa_db.session.execute(
                    text("SELECT COUNT(*) FROM products WHERE platform IN :plats").bindparams(in_b),
                    {"plats": plats},
                ).scalar()
                or 0
            )
            out["totals"]["price_records"] = (
                sa_db.session.execute(
                    text(
                        """SELECT COUNT(*) FROM price_history ph
                        INNER JOIN products p ON p.id = ph.product_id
                        WHERE p.platform IN :plats
                        AND ph.record_date >= DATE_SUB(CURDATE(), INTERVAL :days DAY)"""
                    ).bindparams(in_b),
                    {"plats": plats, "days": days},
                ).scalar()
                or 0
            )
            out["totals"]["today_records"] = (
                sa_db.session.execute(
                    text(
                        """SELECT COUNT(*) FROM price_history ph
                        INNER JOIN products p ON p.id = ph.product_id
                        WHERE p.platform IN :plats AND ph.record_date = CURDATE()"""
                    ).bindparams(in_b),
                    {"plats": plats},
                ).scalar()
                or 0
            )
            out["totals"]["active_products"] = (
                sa_db.session.execute(
                    text(
                        """SELECT COUNT(DISTINCT ph.product_id) FROM price_history ph
                        INNER JOIN products p ON p.id = ph.product_id
                        WHERE p.platform IN :plats
                        AND ph.record_date >= DATE_SUB(CURDATE(), INTERVAL :days DAY)"""
                    ).bindparams(in_b),
                    {"plats": plats, "days": days},
                ).scalar()
                or 0
            )

            rows = Category.query.all()
            by_id = {r.id: r for r in rows}

            def l1_of(cid: int) -> tuple[Optional[int], Optional[str]]:
                cur: Optional[int] = cid
                while cur and cur in by_id:
                    c = by_id[cur]
                    if int(c.level) == 1:
                        return c.id, c.name
                    pid = int(c.parent_id) if c.parent_id else 0
                    if not pid:
                        break
                    cur = pid
                return None, None

            l1c: Dict[str, int] = defaultdict(int)
            for pc in ProductCategory.query.all():
                _, name = l1_of(pc.category_id)
                if name:
                    l1c[name] += 1
            out["l1_category_counts"] = [
                {"name": k, "count": v} for k, v in sorted(l1c.items(), key=lambda x: -x[1])[:24]
            ]

            trows = sa_db.session.execute(
                text(
                    """SELECT ph.record_date AS d, p.platform AS plat, COUNT(*) AS cnt
                    FROM price_history ph
                    INNER JOIN products p ON p.id = ph.product_id
                    WHERE p.platform IN :plats
                    AND ph.record_date >= DATE_SUB(CURDATE(), INTERVAL :days DAY)
                    GROUP BY ph.record_date, p.platform
                    ORDER BY ph.record_date"""
                ).bindparams(in_b),
                {"plats": plats, "days": days},
            )
            by_d: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
            for r in trows:
                d = str(r._mapping["d"])
                plat = str(r._mapping["plat"])
                by_d[d][plat] = int(r._mapping["cnt"])
            cur = date.today()
            labels = [(cur - timedelta(days=days - 1 - i)).isoformat() for i in range(days)]
            series: Dict[str, List[int]] = {p: [0] * days for p in plats}
            for i, lab in enumerate(labels):
                for p in plats:
                    series[p][i] = int(by_d.get(lab, {}).get(p, 0))
            out["platform_trend"] = {"labels": labels, "series": series}

            lb_sql = text(
                """
                WITH ranked AS (
                    SELECT ph.product_id, ph.price AS cur_price, ph.record_date,
                           LAG(ph.price) OVER (
                               PARTITION BY ph.product_id ORDER BY ph.record_date
                           ) AS prev_price,
                           ROW_NUMBER() OVER (
                               PARTITION BY ph.product_id ORDER BY ph.record_date DESC
                           ) AS rn
                    FROM price_history ph
                    INNER JOIN products p ON p.id = ph.product_id
                    WHERE p.platform IN :plats
                    AND ph.record_date >= DATE_SUB(CURDATE(), INTERVAL :days DAY)
                )
                SELECT r.product_id, r.cur_price, r.prev_price, p.title, p.platform
                FROM ranked r
                INNER JOIN products p ON p.id = r.product_id
                WHERE r.rn = 1 AND r.prev_price IS NOT NULL AND r.prev_price > 0
                AND r.cur_price IS NOT NULL
                ORDER BY ABS(r.cur_price - r.prev_price) / r.prev_price DESC
                LIMIT 15
                """
            ).bindparams(in_b)
            for r in sa_db.session.execute(lb_sql, {"plats": plats, "days": days}):
                m = dict(r._mapping)
                curp = float(m["cur_price"])
                prevp = float(m["prev_price"])
                pct = round((curp - prevp) / prevp * 100, 2)
                m["pct"] = pct
                m["title"] = (m.get("title") or "")[:80]
                out["leaderboard"].append(m)

            bucket_sql = text(
                """
                SELECT CASE
                  WHEN ph.price < 50 THEN '¥0-50'
                  WHEN ph.price < 100 THEN '¥50-100'
                  WHEN ph.price < 300 THEN '¥100-300'
                  WHEN ph.price < 500 THEN '¥300-500'
                  WHEN ph.price < 1000 THEN '¥500-1000'
                  ELSE '¥1000+'
                END AS bucket, COUNT(*) AS cnt
                FROM products p
                INNER JOIN (
                    SELECT product_id, price,
                      ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                    FROM price_history
                ) ph ON p.id = ph.product_id AND ph.rn = 1
                WHERE p.platform IN :plats AND ph.price IS NOT NULL AND ph.price > 0
                GROUP BY bucket
                """
            ).bindparams(in_b)
            for r in sa_db.session.execute(bucket_sql, {"plats": plats}):
                out["price_buckets"].append(
                    {"name": str(r._mapping["bucket"]), "value": int(r._mapping["cnt"])}
                )

            hot_sql = text(
                """
                SELECT p.id AS product_id, p.title, p.platform, x.cnt AS activity_score, ph.price AS cur_price
                FROM (
                    SELECT ph2.product_id, COUNT(*) AS cnt
                    FROM price_history ph2
                    INNER JOIN products p2 ON p2.id = ph2.product_id
                    WHERE p2.platform IN :plats
                    AND ph2.record_date >= DATE_SUB(CURDATE(), INTERVAL :days DAY)
                    GROUP BY ph2.product_id
                ) x
                INNER JOIN products p ON p.id = x.product_id
                INNER JOIN (
                    SELECT product_id, price,
                      ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                    FROM price_history
                ) ph ON p.id = ph.product_id AND ph.rn = 1
                ORDER BY x.cnt DESC
                LIMIT 10
                """
            ).bindparams(in_b)
            for r in sa_db.session.execute(hot_sql, {"plats": plats, "days": days}):
                m = dict(r._mapping)
                m["title"] = (m.get("title") or "")[:80]
                if m.get("cur_price") is not None:
                    m["cur_price"] = float(m["cur_price"])
                out["hot_activity"].append(m)

            radar_raw: Dict[str, Dict[str, float]] = {}
            total_l3 = (
                sa_db.session.execute(text("SELECT COUNT(*) FROM categories WHERE level = 3")).scalar()
                or 1
            )
            for plat in plats:
                pc = (
                    sa_db.session.execute(
                        text("SELECT COUNT(*) FROM products WHERE platform = :p"), {"p": plat}
                    ).scalar()
                    or 0
                )
                avg_row = sa_db.session.execute(
                    text(
                        """
                        SELECT AVG(ph.price) AS ap FROM products p
                        INNER JOIN (
                            SELECT product_id, price,
                              ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                            FROM price_history
                        ) ph ON p.id = ph.product_id AND ph.rn = 1
                        WHERE p.platform = :p AND ph.price > 0
                        """
                    ),
                    {"p": plat},
                ).first()
                avg_p = float(avg_row._mapping["ap"]) if avg_row and avg_row._mapping.get("ap") else 0.0
                rec_c = (
                    sa_db.session.execute(
                        text(
                            """
                            SELECT COUNT(*) FROM price_history ph
                            INNER JOIN products p ON p.id = ph.product_id
                            WHERE p.platform = :p
                            AND ph.record_date >= DATE_SUB(CURDATE(), INTERVAL :days DAY)
                            """
                        ),
                        {"p": plat, "days": days},
                    ).scalar()
                    or 0
                )
                upd = float(rec_c) / max(int(pc), 1)
                dist_cat = (
                    sa_db.session.execute(
                        text(
                            """
                            SELECT COUNT(DISTINCT pc.category_id) FROM product_categories pc
                            INNER JOIN products p ON p.id = pc.product_id WHERE p.platform = :p
                            """
                        ),
                        {"p": plat},
                    ).scalar()
                    or 0
                )
                cov = float(dist_cat) / max(int(total_l3), 1)
                radar_raw[plat] = {
                    "products": float(pc),
                    "avg_price": avg_p,
                    "updates": upd,
                    "coverage": min(cov, 1.0) * 100,
                }

            def _norm(key: str) -> Dict[str, float]:
                vals = [radar_raw[p][key] for p in plats]
                lo, hi = min(vals), max(vals)
                if hi <= lo:
                    return {p: 50.0 for p in plats}
                return {p: round((radar_raw[p][key] - lo) / (hi - lo) * 100, 1) for p in plats}

            n1, n2, n3, n4 = _norm("products"), _norm("avg_price"), _norm("updates"), _norm("coverage")
            out["platform_radar"] = {
                "indicator": [
                    {"name": "商品数量", "max": 100},
                    {"name": "平均价格", "max": 100},
                    {"name": "更新频率", "max": 100},
                    {"name": "分类覆盖", "max": 100},
                ],
                "series": [
                    {
                        "platform": plat,
                        "value": [n1[plat], n2[plat], n3[plat], n4[plat]],
                    }
                    for plat in plats
                ],
            }
        except Exception as exc:
            logger.warning("get_analysis_center_data failed: %s", exc)
        return out


    # ===================== 管理端方法 =====================

    def admin_list_products(
        self,
        keyword: Optional[str] = None,
        platform: Optional[str] = None,
        category_id: Optional[int] = None,
        has_price: Optional[bool] = None,
        sort_field: str = "created_at",
        sort_order: str = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """管理端商品列表查询（支持分页和筛选）"""
        where_clauses = ["1=1"]
        params: Dict[str, Any] = {}
        
        if keyword and keyword.strip():
            where_clauses.append("p.title LIKE :kw")
            params["kw"] = f"%{keyword.strip()}%"
        
        if platform and platform.strip():
            where_clauses.append("p.platform = :plat")
            params["plat"] = platform.strip()
        
        if category_id:
            where_clauses.append("EXISTS (SELECT 1 FROM product_categories pc WHERE pc.product_id = p.id AND pc.category_id = :cid)")
            params["cid"] = category_id
        
        sort_map = {
            "created_at": "p.created_at",
            "price": "ph.price",
            "title": "p.title",
        }
        order_col = sort_map.get(sort_field, "p.created_at")
        order_dir = "DESC" if sort_order.lower() == "desc" else "ASC"
        
        where_sql = " AND ".join(where_clauses)
        
        base_sql = f"""
            FROM products p
            LEFT JOIN (
                SELECT product_id, price, original_price, discount, sales_volume,
                       good_rate, record_date,
                       ROW_NUMBER() OVER (PARTITION BY product_id ORDER BY CASE WHEN price IS NOT NULL AND price > 0 THEN 0 ELSE 1 END, record_date DESC) AS rn
                FROM price_history
            ) ph ON p.id = ph.product_id AND ph.rn = 1
            WHERE {where_sql}
        """
        
        price_filter = ""
        if has_price is True:
            price_filter = " AND ph.price IS NOT NULL AND ph.price > 0"
        elif has_price is False:
            price_filter = " AND (ph.price IS NULL OR ph.price <= 0)"
        
        count_sql = f"SELECT COUNT(*) {base_sql}{price_filter}"
        try:
            total = sa_db.session.execute(text(count_sql), params).scalar() or 0
        except Exception as exc:
            logger.exception("admin_list_products count failed: %s", exc)
            total = 0
        
        data_sql = f"""
            SELECT p.id, p.product_id AS external_product_id, p.platform, p.title, p.main_image,
                   p.shop_name, p.product_url, p.created_at, p.updated_at,
                   ph.price, ph.original_price, ph.discount, ph.sales_volume,
                   ph.good_rate, ph.record_date
            {base_sql}{price_filter}
            ORDER BY {order_col} {order_dir}, p.id DESC
            LIMIT :lim OFFSET :off
        """
        params["lim"] = page_size
        params["off"] = (page - 1) * page_size
        
        try:
            rows = sa_db.session.execute(text(data_sql), params)
            out = [dict(r._mapping) for r in rows]
            
            if out:
                pids = [r["id"] for r in out]
                cat_rows = sa_db.session.execute(
                    text("""
                        SELECT pc.product_id, c.id, c.name
                        FROM product_categories pc
                        JOIN categories c ON pc.category_id = c.id
                        WHERE pc.product_id IN :pids
                    """).bindparams(bindparam("pids", expanding=True)),
                    {"pids": pids},
                )
                cat_map: Dict[int, List[Dict]] = {}
                for r in cat_rows:
                    m = dict(r._mapping)
                    pid = m["product_id"]
                    if pid not in cat_map:
                        cat_map[pid] = []
                    cat_map[pid].append({"id": m["id"], "name": m["name"]})
                
                for r in out:
                    r["categories"] = cat_map.get(r["id"], [])
            
            return out, total
        except Exception as exc:
            logger.exception("admin_list_products query failed: %s", exc)
            return [], 0

    def admin_delete_product(self, product_id: int) -> bool:
        """管理端删除商品（物理删除）"""
        try:
            row = sa_db.session.get(Product, product_id)
            if not row:
                return False
            sa_db.session.delete(row)
            sa_db.session.commit()
            logger.info("admin_delete_product: deleted product_id=%s", product_id)
            return True
        except Exception as exc:
            logger.exception("admin_delete_product failed: %s", exc)
            sa_db.session.rollback()
            return False

    def admin_update_product_category(self, product_id: int, category_id: Optional[int]) -> bool:
        """修改商品分类归属"""
        try:
            deleted = ProductCategory.query.filter_by(product_id=product_id).delete()
            logger.debug("admin_update_product_category: deleted %s old links", deleted)
            
            if category_id:
                sa_db.session.add(
                    ProductCategory(
                        product_id=product_id,
                        category_id=category_id,
                        match_score=1.0,
                    )
                )
            
            sa_db.session.commit()
            logger.info("admin_update_product_category: product_id=%s -> category_id=%s", product_id, category_id)
            return True
        except Exception as exc:
            logger.exception("admin_update_product_category failed: %s", exc)
            sa_db.session.rollback()
            return False

    def admin_get_product_detail(self, product_id: int) -> Optional[Dict[str, Any]]:
        """管理端商品详情"""
        try:
            row = sa_db.session.get(Product, product_id)
            if not row:
                return None
            
            d = row.to_dict()
            d["product_id"] = row.external_product_id
            
            latest_price = (
                PriceHistory.query.filter_by(product_id=product_id)
                .order_by(PriceHistory.record_date.desc())
                .first()
            )
            if latest_price:
                d["latest_price"] = _price_history_row_dict(latest_price)
            else:
                d["latest_price"] = None
            
            cat_rows = sa_db.session.execute(
                text("""
                    SELECT c.id, c.name, c.level
                    FROM product_categories pc
                    JOIN categories c ON pc.category_id = c.id
                    WHERE pc.product_id = :pid
                """),
                {"pid": product_id},
            )
            d["categories"] = [dict(r._mapping) for r in cat_rows]
            
            price_count = sa_db.session.execute(
                text("SELECT COUNT(*) FROM price_history WHERE product_id = :pid"),
                {"pid": product_id},
            ).scalar()
            d["price_history_count"] = price_count
            
            return d
        except Exception as exc:
            logger.exception("admin_get_product_detail failed: %s", exc)
            return None

    def admin_get_price_history(
        self,
        product_id: int,
        page: int = 1,
        page_size: int = 20,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """获取商品价格历史（分页）"""
        try:
            total = (
                sa_db.session.execute(
                    text("SELECT COUNT(*) FROM price_history WHERE product_id = :pid"),
                    {"pid": product_id},
                ).scalar()
                or 0
            )
            
            rows = sa_db.session.execute(
                text("""
                    SELECT id, price, original_price, discount, sales_volume,
                           good_rate, record_date, created_at
                    FROM price_history
                    WHERE product_id = :pid
                    ORDER BY record_date DESC
                    LIMIT :lim OFFSET :off
                """),
                {
                    "pid": product_id,
                    "lim": page_size,
                    "off": (page - 1) * page_size,
                },
            )
            out = [dict(r._mapping) for r in rows]
            return out, total
        except Exception as exc:
            logger.exception("admin_get_price_history failed: %s", exc)
            return [], 0
db = DatabaseManager()