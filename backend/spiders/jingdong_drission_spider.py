"""
京东爬虫 — DrissionPage 版（自 project0124 的 jd_crawler_dp 迁移）。

访客搜索页抓取；遇 passport 登录且无 CRAWLER_REQUIRE_LOGIN 时跳过；可选 Cookie 复用。
"""
from __future__ import annotations

import logging
import os
import re
import sys
from typing import Dict, List, Optional
from urllib.parse import quote

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.database import db
from services.drission_browser import DrissionBrowserSession
from utils.jd_image_url import normalize_jd_cdn_image_url

logger = logging.getLogger(__name__)


class JingdongDrissionSpider:
    """京东（DrissionPage + Edge）"""

    def __init__(self):
        self.platform = "jingdong"
        self._session = DrissionBrowserSession("jd")

    def start(self):
        self._session.get_page()

    def close(self):
        self._session.close()

    def search_products(self, keyword: str, max_pages: int = 3) -> List[Dict]:
        out: List[Dict] = []
        page = self._session.get_page()

        for p in range(1, max_pages + 1):
            print(f"正在抓取京东第 {p} 页 (DrissionPage)...")
            chunk = self._search_one_page(page, keyword, p)
            out.extend(chunk)
            for item in chunk:
                self._save_product(item)
            if not chunk:
                break
            if p < max_pages:
                self._session.human_delay(2, 4)
        return out

    def _search_one_page(self, page_obj, keyword: str, page: int) -> List[Dict]:
        try:
            self._session.load_cookies(page_obj)

            jd_page = 2 * page - 1
            search_url = (
                f"https://search.jd.com/Search?keyword={quote(keyword)}"
                f"&page={jd_page}&enc=utf-8"
            )
            logger.info("[jd] get %s", search_url)
            page_obj.get(search_url)
            self._session.human_delay(3, 5)

            url = page_obj.url or ""
            if "passport.jd.com" in url:
                if not self._session.require_login:
                    logger.warning("[jd] 跳转登录页，无登录模式跳过")
                    return []
                logger.info("[jd] 等待手动登录…")
                if not self._wait_login(page_obj, max_wait=120):
                    return []
                page_obj.get(search_url)
                self._session.human_delay(3, 5)

            if self._session.check_anti_crawl(page_obj):
                logger.warning("[jd] 反爬页，等待解除…")
                if not self._session.wait_anti_crawl(page_obj, max_wait=90):
                    return []

            self._session.human_scroll(page_obj, scroll_times=5)
            items = self._extract_products(page_obj)
            if items:
                self._session.save_cookies(page_obj)
            return [self._normalize(i) for i in items]

        except Exception as exc:
            logger.exception("[jd] 搜索异常: %s", exc)
            return []

    def _wait_login(self, page_obj, max_wait: int = 120) -> bool:
        import time

        start = time.time()
        while time.time() - start < max_wait:
            time.sleep(3)
            if "passport.jd.com" not in (page_obj.url or ""):
                self._session.save_cookies(page_obj)
                return True
        return False

    def _extract_products(self, page_obj) -> List[dict]:
        items = []
        cards = page_obj.eles("css:div[data-sku]")
        if not cards:
            cards = page_obj.eles("css:li.gl-item") or page_obj.eles("css:div.gl-i-wrap")
        if not cards:
            return []
        for card in cards:
            try:
                parsed = self._parse_card(card)
                if parsed:
                    items.append(parsed)
            except Exception:
                continue
        return items

    def _parse_card(self, card) -> Optional[dict]:
        sku = card.attr("data-sku") or ""
        if not sku:
            return None

        title = ""
        title_el = card.ele("css:[class*='goods_title_container'] span[title]", timeout=2)
        if title_el:
            title = title_el.attr("title") or title_el.text.strip()
        if not title:
            title_el = card.ele("css:.p-name em", timeout=2) or card.ele(
                "css:.p-name a", timeout=2
            )
            if title_el:
                title = title_el.text.strip()
        if not title:
            return None

        price = 0.0
        price_el = card.ele("css:[class*='_price_'] span", timeout=2)
        if price_el:
            pt = re.sub(r"[^\d.]", "", price_el.text.strip())
            try:
                price = float(pt)
            except ValueError:
                pass
        if price <= 0:
            price_el = card.ele("css:.p-price strong i", timeout=2)
            if price_el:
                try:
                    price = float(price_el.text.strip())
                except ValueError:
                    pass
        if price <= 0:
            return None

        image_url = ""
        img_el = card.ele("tag:img", timeout=2)
        if img_el:
            image_url = img_el.attr("data-src") or img_el.attr("src") or ""
            if image_url.startswith("//"):
                image_url = "https:" + image_url

        return {
            "title": title,
            "price": price,
            "image_url": image_url,
            "url": f"https://item.jd.com/{sku}.html",
            "external_id": sku,
            "platform": "jingdong",
        }

    def _normalize(self, raw: dict) -> Dict:
        return {
            "platform": self.platform,
            "product_id": raw["external_id"],
            "title": raw["title"],
            "main_image": normalize_jd_cdn_image_url(raw.get("image_url") or ""),
            "price": raw["price"],
            "original_price": None,
            "discount": None,
            "sales_volume": "",
            "good_rate": "",
            "shop_name": "",
            "product_url": raw["url"],
        }

    def _save_product(self, product: Dict):
        try:
            product_data = {
                "product_id": product["product_id"],
                "platform": product["platform"],
                "title": product["title"],
                "main_image": product.get("main_image") or "",
                "shop_name": product.get("shop_name") or "",
                "product_url": product["product_url"],
            }
            price_data = {
                "price": product["price"],
                "original_price": product.get("original_price"),
                "discount": product.get("discount"),
                "sales_volume": product.get("sales_volume", ""),
                "good_rate": product.get("good_rate", ""),
            }
            pid = db.insert_product(product_data)
            if pid:
                db.insert_price_history(pid, price_data)
                print(f"已保存京东商品: {product['title'][:30]}...")
        except Exception as exc:
            print(f"保存京东商品失败: {exc}")


if __name__ == "__main__":
    from application import create_app

    app = create_app()
    with app.app_context():
        s = JingdongDrissionSpider()
        try:
            s.start()
            s.search_products("鼠标", max_pages=1)
        finally:
            s.close()

