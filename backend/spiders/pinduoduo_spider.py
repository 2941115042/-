"""
拼多多爬虫 — Edge 浏览器版
=================================
从 Chrome 改为 Edge，使用 Selenium 4 内置驱动管理。
"""
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import time
import re
import random
import logging
from typing import List, Dict, Optional
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.edge.options import Options as EdgeOptions
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from models.database import db

logger = logging.getLogger(__name__)


class PinduoduoSpider:
    """拼多多爬虫类 — Edge 版"""

    def __init__(self):
        self.platform = 'pinduoduo'
        self.driver = None
        self.wait = None

    def _create_driver(self):
        options = EdgeOptions()
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--window-size=1920,1080")
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)
        options.add_argument(
            "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36 Edg/122.0.0.0"
        )
        # Selenium 4 内置驱动管理
        driver = webdriver.Edge(options=options)
        driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"},
        )
        return driver

    def start(self):
        self.driver = self._create_driver()
        self.wait = WebDriverWait(self.driver, 20)

    def close(self):
        if self.driver:
            try:
                self.driver.quit()
            except Exception:
                pass
            self.driver = None

    def search_products(self, keyword: str, max_pages: int = 3) -> List[Dict]:
        all_products = []

        try:
            search_url = f"https://search.pinduoduo.com/search?keyword={keyword}"
            logger.info("拼多多搜索: %s", keyword)
            self.driver.get(search_url)
            time.sleep(5)

            # 模拟真人操作
            self._simulate_human()

            for page in range(1, max_pages + 1):
                logger.info("拼多多第 %d/%d 页", page, max_pages)
                products = self._parse_search_page()
                all_products.extend(products)

                try:
                    from services.crawl_runner import crawl_report_fetch_progress

                    crawl_report_fetch_progress(len(all_products), page)
                except Exception:
                    pass

                for product in products:
                    self._save_product(product)

                if page < max_pages:
                    if not self._next_page():
                        break
                    time.sleep(random.uniform(2, 4))

        except Exception as e:
            logger.error("拼多多搜索失败: %s", e)

        return all_products

    def _simulate_human(self):
        """模拟真人浏览行为"""
        if self.driver:
            try:
                total = self.driver.execute_script("return document.body.scrollHeight")
                viewport = self.driver.execute_script("return window.innerHeight")
                pos = 0
                while pos < total:
                    pos += viewport // 2
                    self.driver.execute_script(f"window.scrollTo(0, {pos});")
                    time.sleep(random.uniform(0.5, 1.5))
            except Exception:
                pass

    def _parse_search_page(self) -> List[Dict]:
        products = []
        try:
            self.wait.until(
                EC.presence_of_element_located(
                    (By.XPATH, "//div[contains(@class, 'item') or contains(@class, 'goods')]")
                )
            )
            items = self.driver.find_elements(
                By.XPATH,
                "//div[contains(@class, 'item') or contains(@class, 'goods-item') or @data-goods-id]"
            )
            for item in items[:10]:
                try:
                    product = self._parse_item(item)
                    if product:
                        products.append(product)
                except Exception as e:
                    logger.debug("解析拼多多商品失败: %s", e)
        except Exception as e:
            logger.warning("解析拼多多搜索页失败: %s", e)
        return products

    def _parse_item(self, item) -> Optional[Dict]:
        product = {
            'platform': self.platform, 'product_id': '', 'title': '',
            'main_image': '', 'price': 0, 'original_price': None,
            'discount': None, 'sales_volume': '', 'good_rate': '',
            'shop_name': '', 'product_url': ''
        }
        try:
            goods_id = item.get_attribute('data-goods-id')
            if not goods_id:
                try:
                    link_element = item.find_element(By.XPATH, ".//a")
                    href = link_element.get_attribute('href')
                    id_match = re.search(r'goods_id=(\d+)', href)
                    if id_match:
                        goods_id = id_match.group(1)
                        product['product_url'] = href
                except Exception:
                    pass

            if not goods_id:
                return None

            product['product_id'] = goods_id
            if not product['product_url']:
                product['product_url'] = f"https://mobile.yangkeduo.com/goods.html?goods_id={goods_id}"

            # 标题
            for selector in [".//*[contains(@class, 'title')]", ".//*[contains(@class, 'name')]", ".//p[@class='goods-name']"]:
                try:
                    el = item.find_element(By.XPATH, selector)
                    product['title'] = el.text.strip()
                    if product['title']:
                        break
                except Exception:
                    continue

            # 主图
            try:
                img_el = item.find_element(By.XPATH, ".//img")
                src = img_el.get_attribute('src') or img_el.get_attribute('data-src')
                if src:
                    if src.startswith('//'):
                        src = 'https:' + src
                    product['main_image'] = src
            except Exception:
                pass

            # 价格
            try:
                price_el = item.find_element(By.XPATH, ".//*[contains(@class, 'price')]")
                m = re.search(r'[\d.]+', price_el.text.strip())
                if m:
                    product['price'] = float(m.group())
            except Exception:
                pass

            return product

        except Exception as e:
            logger.debug("解析拼多多商品元素失败: %s", e)
            return None

    def _next_page(self) -> bool:
        try:
            for selector in ["//*[contains(@class, 'next')]", "//button[contains(text(), '下一页')]", "//a[contains(text(), '下一页')]"]:
                try:
                    btn = self.driver.find_element(By.XPATH, selector)
                    if btn:
                        btn.click()
                        time.sleep(5)
                        return True
                except Exception:
                    continue
            # 无下一页按钮，尝试滚动加载
            self._simulate_human()
            time.sleep(3)
            return True
        except Exception as e:
            logger.error("拼多多翻页失败: %s", e)
            return False

    def _save_product(self, product: Dict):
        try:
            pid = db.insert_product({
                'product_id': product['product_id'], 'platform': product['platform'],
                'title': product['title'], 'main_image': product['main_image'],
                'shop_name': product['shop_name'], 'product_url': product['product_url']
            })
            if pid:
                db.insert_price_history(pid, {
                    'price': product['price'], 'original_price': product.get('original_price'),
                    'discount': product.get('discount'),
                    'sales_volume': product.get('sales_volume', ''),
                    'good_rate': product.get('good_rate', '')
                })
                logger.info("已保存拼多多商品: %s", product['title'][:30])
        except Exception as e:
            logger.error("保存拼多多商品失败: %s", e)


if __name__ == "__main__":
    from application import create_app
    app = create_app()
    with app.app_context():
        spider = PinduoduoSpider()
        try:
            spider.start()
            products = spider.search_products("iPhone 15", max_pages=2)
            print(f"共获取 {len(products)} 个拼多多商品")
        finally:
            spider.close()
