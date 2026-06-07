"""
外部历史价格服务

整合慢慢买爬虫和数据库存储，提供商品历史价格查询和存储功能。
支持多平台：京东、苏宁、拼多多、淘宝、天猫、抖音等。
"""
import json
import logging
from datetime import datetime, date, timedelta
from decimal import Decimal
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)


class PriceHistoryService:
    """外部历史价格服务"""

    def __init__(self, headless: bool = True, ocr_engine: str = "tesseract"):
        self.headless = headless
        self.ocr_engine = ocr_engine
        self._spider = None

    @property
    def spider(self):
        if self._spider is None:
            from spiders.manmanbuy_spider import ManmanbuySpider
            self._spider = ManmanbuySpider(
                headless=self.headless,
                ocr_engine=self.ocr_engine,
            )
        return self._spider

    def fetch_and_save(self, product_name: str, product_id: str = "",
                       platform: str = "jingdong", source_url: str = "",
                       reference_price: Optional[float] = None) -> Dict:
        """
        获取商品历史价格并保存到数据库。

        Args:
            product_name:    商品名称
            product_id:      平台商品ID
            platform:        来源平台
            source_url:      原始商品URL
            reference_price: 站内商品当前价；爬虫用作 sanity 基准，避免无关推荐写入

        Returns:
            {
                "success": bool,
                "product_id": str,
                "platform": str,
                "is_recommended": bool,
                "recommended_note": str,
                "saved_count": int,
                "prices": [...],
                "error": str | None
            }
        """
        result = {
            "success": False,
            "product_id": product_id,
            "platform": platform,
            "is_recommended": False,
            "recommended_note": "",
            "matched_name": "",
            "match_score": None,
            "mmb_detail_url": "",
            "mmb_price_updated_at": None,
            "price_source": "",
            "anti_bot_challenge": False,
            "saved_count": 0,
            "prices": [],
            "error": None,
        }

        # 1. 调用爬虫
        spider_result = self.spider.query(
            product_name=product_name,
            product_id=product_id,
            platform=platform,
            source_url=source_url,
            reference_price=reference_price,
        )

        if not spider_result.get("success"):
            result["error"] = spider_result.get("error", "爬虫查询失败")
            result["matched_name"] = spider_result.get("matched_name", "")
            result["match_score"] = spider_result.get("match_score")
            result["mmb_detail_url"] = spider_result.get("mmb_detail_url", "")
            result["mmb_price_updated_at"] = spider_result.get("mmb_price_updated_at")
            result["anti_bot_challenge"] = bool(spider_result.get("anti_bot_challenge"))
            return result

        result["is_recommended"] = spider_result.get("is_recommended", False)
        result["recommended_note"] = spider_result.get("recommended_note", "")
        result["prices"] = spider_result.get("prices", [])
        result["matched_name"] = spider_result.get("matched_name", "")
        result["match_score"] = spider_result.get("match_score")
        result["mmb_detail_url"] = spider_result.get("mmb_detail_url", "")
        result["mmb_price_updated_at"] = spider_result.get("mmb_price_updated_at")
        result["price_source"] = spider_result.get("price_source", "")
        result["anti_bot_challenge"] = bool(spider_result.get("anti_bot_challenge"))

        # 2. 保存到数据库
        saved = self._save_to_db(
            product_id=product_id or spider_result.get("product_id", ""),
            platform=platform,
            product_name=product_name,
            matched_name=spider_result.get("matched_name", ""),
            is_recommended=spider_result.get("is_recommended", False),
            recommended_note=spider_result.get("recommended_note", ""),
            source_url=source_url,
            mmb_detail_url=spider_result.get("mmb_detail_url", ""),
            prices=result["prices"],
        )
        result["saved_count"] = saved
        if saved <= 0:
            result["success"] = False
            if not result.get("error"):
                result["error"] = "未能将慢慢买价格点写入数据库"
        else:
            result["success"] = True
        return result

    def _save_to_db(self, product_id: str, platform: str, product_name: str,
                    matched_name: str, is_recommended: bool, recommended_note: str,
                    source_url: str, mmb_detail_url: str, prices: List[Dict]) -> int:
        """将价格数据保存到 price_history_external 表"""
        from extensions import db
        from models.orm_models import PriceHistoryExternal
        from spiders.manmanbuy_spider import _is_plausible_chart_price, _is_plausible_mmb_date

        saved = 0
        for item in prices:
            price_val = item.get("price")
            date_str = item.get("date")
            if not price_val or price_val <= 0 or not date_str:
                continue
            dkey = str(date_str).strip()[:10]
            if not _is_plausible_mmb_date(dkey):
                logger.warning(
                    "[price_history] 跳过离谱日期: %s",
                    date_str,
                )
                continue
            try:
                if not _is_plausible_chart_price(float(price_val)):
                    logger.warning(
                        "[price_history] 跳过异常价格（可能为 Unix 毫秒等非售价）: %s %s",
                        date_str,
                        price_val,
                    )
                    continue
            except (TypeError, ValueError):
                continue

            try:
                price_date = datetime.strptime(dkey, "%Y-%m-%d").date()
            except (ValueError, TypeError):
                continue

            # upsert
            existing = PriceHistoryExternal.query.filter_by(
                product_id=product_id,
                platform=platform,
                price_date=price_date,
                data_source="manmanbuy",
            ).first()

            if existing:
                existing.price = Decimal(str(price_val))
                existing.matched_name = matched_name
                existing.is_recommended = is_recommended
                existing.recommended_note = recommended_note
                existing.mmb_detail_url = mmb_detail_url
                existing.raw_data_json = json.dumps(item, ensure_ascii=False)
            else:
                record = PriceHistoryExternal(
                    product_id=product_id,
                    platform=platform,
                    product_name=product_name,
                    matched_name=matched_name,
                    is_recommended=is_recommended,
                    recommended_note=recommended_note,
                    source_url=source_url,
                    mmb_detail_url=mmb_detail_url,
                    price=Decimal(str(price_val)),
                    price_date=price_date,
                    data_source="manmanbuy",
                    raw_data_json=json.dumps(item, ensure_ascii=False),
                )
                db.session.add(record)
            saved += 1

        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error("[price_history] 数据库保存失败: %s", e)
            return 0
        return saved

    # ------------------------------------------------------------------
    # 查询已存储的数据
    # ------------------------------------------------------------------

    @staticmethod
    def get_stored_history(product_id: str, platform: str = "jingdong",
                           days: int = 365) -> List[Dict]:
        """获取已存储的历史价格"""
        from models.orm_models import PriceHistoryExternal

        start = date.today() - timedelta(days=days)
        records = PriceHistoryExternal.query.filter(
            PriceHistoryExternal.product_id == product_id,
            PriceHistoryExternal.platform == platform,
            PriceHistoryExternal.price_date >= start,
        ).order_by(PriceHistoryExternal.price_date.asc()).all()
        return [r.to_dict() for r in records]

    @staticmethod
    def get_price_statistics(product_id: str, platform: str = "jingdong") -> Dict:
        """获取价格统计信息"""
        from models.orm_models import PriceHistoryExternal

        records = PriceHistoryExternal.query.filter_by(
            product_id=product_id,
            platform=platform,
            data_source="manmanbuy",
        ).order_by(PriceHistoryExternal.price_date.asc()).all()

        if not records:
            return {
                "min_price": None, "max_price": None, "avg_price": None,
                "current_price": None, "price_count": 0,
                "lowest_date": None, "highest_date": None,
            }

        prices = [float(r.price) for r in records]
        min_idx = prices.index(min(prices))
        max_idx = prices.index(max(prices))

        return {
            "min_price": prices[min_idx],
            "max_price": prices[max_idx],
            "avg_price": round(sum(prices) / len(prices), 2),
            "current_price": prices[-1],
            "price_count": len(prices),
            "lowest_date": records[min_idx].price_date.isoformat(),
            "highest_date": records[max_idx].price_date.isoformat(),
        }


def ensure_manmanbuy_history(
    external_product_id: str,
    platform: str,
    title: str,
    source_url: str = "",
    *,
    force: bool = False,
    reference_price: Optional[float] = None,
) -> Dict:
    """
    若 price_history_external 中无慢慢买记录，则尝试抓取并入库。
    force=True 时即使已有数据也重新拉取（慎用）。
    reference_price 传入站内商品当前价，作为 sanity 基准；强烈建议传。
    返回: attempted, success, saved, error, had_data
    """
    from sqlalchemy import func, select

    from extensions import db
    from models.orm_models import PriceHistoryExternal

    pid = (external_product_id or "").strip()
    plat = (platform or "jingdong").strip()
    out: Dict = {
        "attempted": False,
        "success": False,
        "saved": 0,
        "error": None,
        "had_data": False,
        "matched_title": None,
        "match_score": None,
        "mmb_detail_url": None,
        "mmb_price_updated_at": None,
        "price_source": None,
        "anti_bot_challenge": False,
        "is_recommended": None,
        "recommended_note": None,
    }
    if not pid:
        out["error"] = "缺少平台商品 ID"
        return out
    if not (title or "").strip():
        out["error"] = "缺少商品标题"
        return out

    cnt = db.session.scalar(
        select(func.count())
        .select_from(PriceHistoryExternal)
        .where(
            PriceHistoryExternal.product_id == pid,
            PriceHistoryExternal.platform == plat,
            PriceHistoryExternal.data_source == "manmanbuy",
        )
    )
    cnt = int(cnt or 0)
    if cnt > 0:
        out["had_data"] = True
        if not force:
            out["success"] = True
            return out

    out["attempted"] = True
    svc = PriceHistoryService(headless=True)
    try:
        r = svc.fetch_and_save(
            product_name=(title or "")[:500],
            product_id=pid,
            platform=plat,
            source_url=source_url or "",
            reference_price=reference_price,
        )
        out["success"] = bool(r.get("success"))
        out["saved"] = int(r.get("saved_count") or 0)
        out["error"] = r.get("error")
        out["matched_title"] = r.get("matched_name")
        out["match_score"] = r.get("match_score")
        out["mmb_detail_url"] = r.get("mmb_detail_url")
        out["mmb_price_updated_at"] = r.get("mmb_price_updated_at")
        out["price_source"] = r.get("price_source")
        out["anti_bot_challenge"] = bool(r.get("anti_bot_challenge"))
        out["is_recommended"] = r.get("is_recommended")
        out["recommended_note"] = r.get("recommended_note")
        if out["success"] and out["saved"] > 0:
            out["had_data"] = True
    except Exception as exc:
        logger.exception("ensure_manmanbuy_history: %s", exc)
        out["success"] = False
        out["error"] = str(exc)
    return out


def build_detail_compare_series(keyword: str) -> Dict:
    """组装详情页多平台 + 慢慢买图表数据（供 API / 服务层复用）。"""
    from models.database import db

    return db.get_compare_series_detail((keyword or "").strip())
