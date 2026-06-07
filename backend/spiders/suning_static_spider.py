"""
苏宁 — Requests + BeautifulSoup 静态兜底（project0124 suning_crawler_static 迁移）。

无浏览器；适合作为 SUNING_ENGINE=http 时的低依赖路径（列表页需服务端返回完整 HTML）。
"""
from __future__ import annotations

import os
import re
import sys
import time
from typing import Dict, List, Optional
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.database import db

SEARCH_URL = "https://search.suning.com/emall/search.do"


class SuningStaticSpider:
    def __init__(self):
        self.platform = "suning"
        self._session: Optional[requests.Session] = None

    def start(self):
        self._session = requests.Session()
        self._session.headers.update(
            {
                "User-Agent": os.getenv(
                    "SUNING_HTTP_UA",
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                ),
                "Accept-Language": "zh-CN,zh;q=0.9",
            }
        )

    def close(self):
        if self._session:
            self._session.close()
            self._session = None

    def search_products(self, keyword: str, max_pages: int = 3) -> List[Dict]:
        if not self._session:
            self.start()
        assert self._session is not None
        all_rows: List[Dict] = []
        for page in range(1, max_pages + 1):
            print(f"正在抓取苏宁第 {page} 页 (HTTP 静态)...")
            url = f"{SEARCH_URL}?keyword={quote(keyword)}&currentPage={page}&st=0&ps=20&cp=0"
            try:
                r = self._session.get(url, timeout=20)
                r.raise_for_status()
            except Exception as e:
                print(f"苏宁请求失败: {e}")
                break
            soup = BeautifulSoup(r.text, "lxml")
            cards = soup.select("li.item-wrap")
            page_items: List[Dict] = []
            for card in cards:
                p = self._parse_card(card)
                if p:
                    page_items.append(p)
            all_rows.extend(page_items)
            try:
                from services.crawl_runner import crawl_report_fetch_progress

                crawl_report_fetch_progress(len(all_rows), page)
            except Exception:
                pass
            for p in page_items:
                self._save_product(p)
            if not page_items:
                break
            time.sleep(float(os.getenv("SUNING_HTTP_DELAY", "1.5")))
        return all_rows

    def _parse_card(self, card) -> Optional[Dict]:
        title_a = card.select_one("div.title-selling-point a") or card.select_one(
            "a.sell-point"
        )
        if not title_a:
            return None
        title = " ".join(title_a.get_text(strip=True).split())
        if not title:
            return None

        url = title_a.get("href") or ""
        if url.startswith("//"):
            url = "https:" + url

        price_el = card.select_one("div.price-box span.def-price") or card.select_one(
            "span.def-price"
        )
        if not price_el:
            return None
        price_text = price_el.get_text(" ", strip=True)
        nums = re.findall(r"[\d.]+", price_text)
        if not nums:
            return None
        try:
            price = float(nums[0])
        except ValueError:
            return None
        if price <= 0:
            return None

        external_id = ""
        datasku = price_el.get("datasku") or ""
        if datasku:
            parts = datasku.split("|")
            if parts and parts[0].isdigit():
                external_id = parts[0]
        if not external_id and url:
            m = re.search(r"/(\d{6,})\.html", url)
            if m:
                external_id = m.group(1)
        if not external_id:
            return None

        img_el = card.select_one("div.res-img img") or card.select_one("img")
        image_url = ""
        if img_el:
            image_url = (
                img_el.get("src")
                or img_el.get("src2")
                or img_el.get("data-lazy-img")
                or ""
            )
        if image_url.startswith("//"):
            image_url = "https:" + image_url

        if not url:
            url = f"https://product.suning.com/{external_id}.html"

        # 评价数（如"300+评价"、"2.5万+评价"）
        sales_volume = ""
        review_el = card.select_one("a.count")
        if review_el:
            sales_volume = review_el.get_text(strip=True)

        # 店铺标识（如"苏宁自营"）
        shop_name = ""
        shop_el = card.select_one("span.store-type")
        if shop_el:
            shop_name = shop_el.get_text(strip=True)

        return {
            "platform": self.platform,
            "product_id": external_id,
            "title": title,
            "main_image": image_url,
            "price": price,
            "original_price": None,
            "discount": None,
            "sales_volume": sales_volume,
            "good_rate": "",
            "shop_name": shop_name,
            "product_url": url,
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
                print(f"已保存苏宁商品: {product['title'][:30]}...")
        except Exception as e:
            print(f"保存苏宁商品失败: {e}")

