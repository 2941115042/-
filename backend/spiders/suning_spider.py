"""
苏宁爬虫 — 与 project0124 最终版对齐（Selenium + Edge，search.do + li.item-wrap）。

来源参考：D:\\project0124\\backend\\app\\services\\suning_crawler.py
"""
from __future__ import annotations

import logging
import os
import random
import re
import sys
import time
from typing import Dict, List, Optional

from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.edge.options import Options as EdgeOptions
from selenium.webdriver.edge.service import Service as EdgeService
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv()

from models.database import db

logger = logging.getLogger(__name__)

# 默认无头；设置 SUNING_EDGE_VISIBLE=1 可显示浏览器窗口（调试用）
_SUNING_VISIBLE = os.getenv("SUNING_EDGE_VISIBLE", "").strip().lower() in ("1", "true", "yes")

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
]

SEARCH_URL = "https://search.suning.com/emall/search.do"


class SuningSpider:
    """苏宁爬虫（Edge，与 project0124 SuningCrawlerService 同策略）"""

    def __init__(self):
        self.platform = "suning"
        self.driver = None

    def _create_driver(self):
        options = EdgeOptions()
        if not _SUNING_VISIBLE:
            options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1920,1080")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)
        options.add_argument(f"--user-agent={random.choice(USER_AGENTS)}")

        # Selenium 4 内置驱动管理，自动下载匹配的 EdgeDriver
        driver = webdriver.Edge(options=options)
        driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            {
                "source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
            },
        )
        return driver

    def start(self):
        self.driver = self._create_driver()

    def close(self):
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None

    @staticmethod
    def _scroll_page(driver):
        total_height = driver.execute_script("return document.body.scrollHeight")
        viewport = driver.execute_script("return window.innerHeight")
        pos = 0
        while pos < total_height:
            pos += viewport // 2
            driver.execute_script(f"window.scrollTo(0, {pos});")
            time.sleep(random.uniform(0.5, 1.5))
        driver.execute_script("window.scrollTo(0, 0);")
        time.sleep(1)

    def _parse_item(self, el) -> Optional[Dict]:
        title = ""
        url = ""
        for selector in [
            "div.title-selling-point a",
            "div.product-title a",
            "a.sell-point",
        ]:
            try:
                title_el = el.find_element(By.CSS_SELECTOR, selector)
                title = title_el.text.strip()
                url = title_el.get_attribute("href") or ""
                if title:
                    break
            except Exception:
                continue

        if not title:
            return None

        if url.startswith("//"):
            url = "https:" + url

        external_id = ""
        try:
            price_span = el.find_element(By.CSS_SELECTOR, "span.def-price")
            datasku = price_span.get_attribute("datasku") or ""
            if datasku:
                parts = datasku.split("|")
                if parts[0].isdigit():
                    external_id = parts[0]
        except Exception:
            pass

        if not external_id:
            match = re.search(r"/(\d{6,})\.html", url)
            if match:
                external_id = match.group(1)

        if not external_id:
            return None

        price = 0.0
        try:
            price_el = el.find_element(By.CSS_SELECTOR, "div.price-box span.def-price")
            price_text = price_el.text.replace("\xa5", "").replace(",", "").strip()
            if price_text:
                nums = re.findall(r"[\d.]+", price_text)
                if nums:
                    price = float(nums[0])
        except Exception:
            pass

        image_url = ""
        for selector in ["div.res-img img", "div.product-img img", "img.lazy-img", "img"]:
            try:
                img_el = el.find_element(By.CSS_SELECTOR, selector)
                image_url = (
                    img_el.get_attribute("src")
                    or img_el.get_attribute("src2")
                    or img_el.get_attribute("data-lazy-img")
                    or ""
                )
                if image_url:
                    break
            except Exception:
                continue

        if image_url.startswith("//"):
            image_url = "https:" + image_url

        if not url:
            url = f"https://product.suning.com/{external_id}.html"

        # 评价数（如"300+评价"、"2.5万+评价"）
        sales_volume = ""
        try:
            review_el = el.find_element(By.CSS_SELECTOR, "a.count")
            review_text = review_el.text.strip()
            if review_text:
                sales_volume = review_text
        except Exception:
            pass

        # 店铺标识（如"苏宁自营"）
        shop_name = ""
        try:
            shop_el = el.find_element(By.CSS_SELECTOR, "span.store-type")
            shop_name = shop_el.text.strip()
        except Exception:
            pass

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

    def _parse_search_page(self) -> List[Dict]:
        products = []
        elements = self.driver.find_elements(By.CSS_SELECTOR, "li.item-wrap")
        for el in elements:
            try:
                p = self._parse_item(el)
                if p:
                    products.append(p)
            except Exception as exc:
                logger.debug("parse suning item: %s", exc)
        return products

    def search_products(self, keyword: str, max_pages: int = 3) -> List[Dict]:
        all_products: List[Dict] = []
        if not self.driver:
            self.start()

        try:
            for page in range(1, max_pages + 1):
                print(f"正在抓取苏宁第 {page} 页 (Edge / emall/search.do)...")
                url = f"{SEARCH_URL}?keyword={keyword}&currentPage={page}&st=0&ps=20&cp=0"
                self.driver.get(url)

                WebDriverWait(self.driver, 15).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "li.item-wrap"))
                )
                self._scroll_page(self.driver)
                time.sleep(3)

                products = self._parse_search_page()
                all_products.extend(products)
                try:
                    from services.crawl_runner import crawl_report_fetch_progress

                    crawl_report_fetch_progress(len(all_products), page)
                except Exception:
                    pass
                for product in products:
                    self._save_product(product)

                if not products:
                    print("苏宁本页无商品，停止翻页")
                    break
        except Exception as e:
            print(f"苏宁搜索失败: {e}")

        return all_products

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


if __name__ == "__main__":
    from application import create_app

    app = create_app()
    with app.app_context():
        spider = SuningSpider()
        try:
            spider.start()
            n = len(spider.search_products("iPhone 15", max_pages=2))
            print(f"共获取 {n} 个苏宁商品")
        finally:
            spider.close()

