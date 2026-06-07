"""
京东爬虫 — Selenium Edge 增强版
=================================
策略：
  打开 re.m.jd.com 首页（带推广参数，模拟从搜索引擎进入）→ 搜索框输入关键词 → 回车提交 → 解析商品数据 → 翻页采集

关键发现（2026-05-03 实测确认）：
  - re.jd.com 在访客模式下会被重定向到 passport.jd.com 登录页（强制登录）
  - re.m.jd.com 首页在访客模式下正常访问，不会被拦截
  - 从 re.m.jd.com 首页搜索框提交搜索后，进入的是 PC 版商品列表页（三栏布局）
  - 直接访问 re.m.jd.com/search?keyword=xxx 会进入手机版单列布局（DOM 结构不同）
  - 商品数据在 a.item-link > img[data-item] 的 JSON 属性中
  - data-item JSON 包含：id, title, price, shopName, landUrl, imageUrl, cc, sales, gcp
  - 分页控件下方有"为你推荐"区域，需用 JS compareDocumentPosition 排除
  - 每页约 48 条搜索结果，支持翻页采集

依赖说明：
  - utils/jd_anti_crawler.py：若未安装 msedge.selenium_tools，会从 selenium.webdriver.edge.options 导入 EdgeOptions
  - spiders/__init__.py：TaobaoSpiderEdge 建议 try/except 包裹（可选）
"""
from __future__ import annotations

import json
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
from utils.jd_image_url import normalize_jd_cdn_image_url

logger = logging.getLogger(__name__)

_JD_VISIBLE = os.getenv("JD_EDGE_VISIBLE", "").lower() in ("1", "true", "yes")

try:
    from utils.jd_anti_crawler import (
        JDUserAgentPool,
        JDEdgeBrowserConfig,
        PoissonDelay,
        JDRateLimiter,
        JDCanvasFingerprintBypass,
    )
    _JD_ANTI_AVAILABLE = True
except ImportError:
    _JD_ANTI_AVAILABLE = False
    logger.warning("jd_anti_crawler 导入失败，使用基础 Edge 配置")

try:
    from utils.edge_anti_crawler import BezierMouseTracker, ScrollController
    _MOUSE_AVAILABLE = True
except ImportError:
    _MOUSE_AVAILABLE = False

SEARCH_URL = "https://search.jd.com/Search?keyword={keyword}&page={page}"
# re.m.jd.com 首页（带推广参数，模拟从搜索引擎进入，降低反爬检测）
RE_HOME_URL = "https://re.m.jd.com/page/homelike?ad_od=3&re_dcp=21Sm2D2ZOw&traffic_source=1004&bd_vid=07da1c3f3e83e5fa&cu=true&utm_source=haosou-search&utm_medium=cpc&utm_campaign=t_262767352_haosousearch&utm_term=72869223856_0_b14c4a6c69f8ec52b3177d6e0e4710aa"


class JingdongSpider:
    """京东爬虫 — Selenium Edge 增强版"""

    def __init__(self):
        self.platform = "jingdong"
        self.driver: Optional[webdriver.Edge] = None
        self.wait: Optional[WebDriverWait] = None
        self._rate_limiter = JDRateLimiter() if _JD_ANTI_AVAILABLE else None

    def _create_driver(self) -> webdriver.Edge:
        if _JD_ANTI_AVAILABLE:
            options = JDEdgeBrowserConfig.get_options(headless=not _JD_VISIBLE)
        else:
            options = EdgeOptions()
            if not _JD_VISIBLE:
                options.add_argument("--headless=new")
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")
            options.add_argument("--disable-gpu")
            options.add_argument("--window-size=1920,1080")
            options.add_argument("--disable-blink-features=AutomationControlled")
            options.add_experimental_option("excludeSwitches", ["enable-automation"])
            options.add_experimental_option("useAutomationExtension", False)
            options.add_argument("--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36 Edg/122.0.0.0")

        driver = webdriver.Edge(options=options)
        driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"},
        )
        if _JD_ANTI_AVAILABLE:
            try:
                bypass = JDCanvasFingerprintBypass.get_bypass_script()
                driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": bypass})
            except Exception:
                pass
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
        all_products: List[Dict] = []
        try:
            logger.info("京东搜索: %s（最多 %d 页）", keyword, max_pages)

            # ========== 主方案：打开 re.m.jd.com 首页 → 搜索框输入 → 回车提交 ==========
            logger.info("打开 re.m.jd.com 首页")
            self.driver.get(RE_HOME_URL)
            time.sleep(random.uniform(3, 5))

            # 检查是否被跳转到登录页
            current_url = self.driver.current_url
            if "passport.jd.com" in current_url:
                logger.warning("re.m.jd.com 首页被跳转到登录页，尝试回退到 jd.com 首页搜索")
                self._fallback_search(keyword, max_pages, all_products)
                return all_products

            # 在首页搜索框中输入关键词
            try:
                # re.m.jd.com 首页搜索框选择器（F12 实测确认：input.txt）
                search_box = WebDriverWait(self.driver, 10).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "input.txt, #q, #mq, input.search-input, input[placeholder*='搜索']"))
                )
                search_box.clear()
                # 模拟真人逐字输入
                for char in keyword:
                    search_box.send_keys(char)
                    time.sleep(random.uniform(0.05, 0.15))
                time.sleep(random.uniform(0.5, 1.0))
                # 回车提交搜索
                from selenium.webdriver.common.keys import Keys
                search_box.send_keys(Keys.ENTER)
                logger.info("已在 re.m.jd.com 搜索框输入关键词并回车")
            except Exception as e:
                logger.warning("re.m.jd.com 搜索框输入失败，尝试回退: %s", e)
                self._fallback_search(keyword, max_pages, all_products)
                return all_products

            # ★ 等待页面跳转，处理可能的新标签页
            time.sleep(random.uniform(2, 3))
            # 检查是否打开了新标签页
            handles = self.driver.window_handles
            if len(handles) > 1:
                # 搜索结果在新标签页打开了，切换到新标签页
                for handle in handles:
                    if handle != self.driver.current_window_handle:
                        self.driver.switch_to.window(handle)
                        logger.info("检测到新标签页，已切换（URL: %s）", self.driver.current_url)
                        break
                # 关闭旧标签页（首页）
                try:
                    old_handles = set(handles)
                    new_handles = set(self.driver.window_handles)
                    for h in old_handles - new_handles:
                        pass  # 已自动切换
                except Exception:
                    pass
            else:
                logger.info("未检测到新标签页，在当前页面继续（URL: %s）", self.driver.current_url)

            time.sleep(random.uniform(3, 5))

            # 再次检查是否被跳转到登录页
            current_url = self.driver.current_url
            logger.info("搜索后当前URL: %s", current_url)
            if "passport.jd.com" in current_url:
                logger.warning("搜索后被跳转到登录页，尝试回退到 jd.com 首页搜索")
                self._fallback_search(keyword, max_pages, all_products)
                return all_products

            # ★ 等待 Vue.js 异步渲染商品数据（最多等 15 秒）
            logger.info("等待商品列表加载...")
            try:
                WebDriverWait(self.driver, 15).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "a.item-link"))
                )
                logger.info("商品列表已加载")
            except Exception:
                logger.warning("等待商品列表超时，尝试继续解析")

            # 解析搜索结果
            page_success = False
            for page_num in range(1, max_pages + 1):
                logger.info("采集第 %d/%d 页（当前URL: %s）", page_num, max_pages, self.driver.current_url)

                logger.info("开始滚动页面...")
                self._quick_scroll()
                logger.info("页面滚动完成")
                time.sleep(random.uniform(2, 3))

                products = self._parse_re_search_page()
                if products:
                    page_success = True
                    all_products.extend(products)
                    try:
                        from services.crawl_runner import crawl_report_fetch_progress

                        crawl_report_fetch_progress(len(all_products), page_num)
                    except Exception:
                        pass
                    for product in products:
                        self._save_product(product)
                    logger.info("第%d页：获取 %d 条（累计 %d 条）", page_num, len(products), len(all_products))
                elif page_num == 1:
                    logger.warning("第1页未解析到商品，尝试回退到首页搜索")
                    break

                # 翻到下一页（F12 实测确认：div.pagination-btn.pagination-next）
                if page_num < max_pages:
                    try:
                        next_btn = self.driver.find_element(
                            By.CSS_SELECTOR,
                            "div.pagination-btn.pagination-next, a.pagination-next"
                        )
                        if next_btn.is_displayed() and next_btn.is_enabled():
                            self.driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", next_btn)
                            time.sleep(0.5)
                            next_btn.click()
                            time.sleep(random.uniform(2, 3))
                        else:
                            logger.info("已到最后一页，停止翻页")
                            break
                    except Exception as e:
                        logger.info("翻页结束或失败: %s", e)
                        break

            if page_success:
                logger.info("re.m.jd.com 搜索成功，共获取 %d 条商品", len(all_products))
            else:
                # 主方案失败，回退
                self._fallback_search(keyword, max_pages, all_products)

        except Exception as e:
            logger.error("京东搜索失败: %s", e)
        return all_products

    def _fallback_search(self, keyword: str, max_pages: int, all_products: List[Dict]):
        """回退方案：打开 jd.com 首页 → 搜索框输入 → 回车搜索"""
        logger.info("回退方案：打开京东首页搜索")
        self.driver.get("https://www.jd.com")
        time.sleep(random.uniform(2, 3))

        try:
            search_box = WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.ID, "key"))
            )
            search_box.clear()
            for char in keyword:
                search_box.send_keys(char)
                time.sleep(random.uniform(0.05, 0.15))
            time.sleep(random.uniform(0.3, 0.6))
            search_box.send_keys("\n")
            logger.info("已在搜索框输入关键词并回车")
        except Exception as e:
            logger.warning("搜索框输入失败，回退到直接访问搜索URL: %s", e)
            self.driver.get(SEARCH_URL.format(keyword=keyword, page=1))

        time.sleep(random.uniform(3, 5))

        current_url = self.driver.current_url
        if "passport.jd.com" in current_url or "cfe.m.jd.com" in current_url:
            logger.warning("京东跳转到风控/登录页，尝试解析页面残留内容")
            products = self._parse_search_page()
            if products:
                all_products.extend(products)
                try:
                    from services.crawl_runner import crawl_report_fetch_progress

                    crawl_report_fetch_progress(len(all_products), 1)
                except Exception:
                    pass
                for product in products:
                    self._save_product(product)
            return

        self._quick_scroll()
        products = self._parse_search_page()
        all_products.extend(products)
        try:
            from services.crawl_runner import crawl_report_fetch_progress

            crawl_report_fetch_progress(len(all_products), 1)
        except Exception:
            pass
        for product in products:
            self._save_product(product)
        logger.info("京东回退方案获取 %d 条商品", len(products))

    def _quick_scroll(self):
        """小步长多次滚动，确保懒加载商品全部渲染"""
        if self.driver:
            try:
                total = self.driver.execute_script("return document.body.scrollHeight")
                step = 300
                pos = 0
                while pos < total:
                    pos += step
                    self.driver.execute_script(f"window.scrollTo(0, {pos});")
                    time.sleep(random.uniform(0.8, 1.5))
                    new_total = self.driver.execute_script("return document.body.scrollHeight")
                    if new_total > total:
                        total = new_total
                # 滚到底部后多等一下，确保最后的懒加载完成
                time.sleep(2)
                self.driver.execute_script("window.scrollTo(0, 0);")
                time.sleep(1)
            except Exception:
                pass

    def _parse_re_search_page(self) -> List[Dict]:
        """解析京东热卖搜索结果（排除分页下方的"为你推荐"区域）"""
        products: List[Dict] = []
        try:
            # 用 JS 计算分页控件之前有多少个 a.item-link
            # 排除"为你推荐"区域（.jdpc-layer 容器，F12 实测确认）
            count_before_pager = self.driver.execute_script("""
                var rec = document.querySelector('.jdpc-layer');
                var all = document.querySelectorAll('a.item-link');
                if (!rec) return all.length;
                var count = 0;
                for (var i = 0; i < all.length; i++) {
                    if (!rec.contains(all[i])) count++;
                }
                return count;
            """)
            logger.info("分页前共有 %d 个搜索结果商品", count_before_pager)

            items = self.driver.find_elements(By.CSS_SELECTOR, "a.item-link")
            if not items:
                logger.warning("未找到 a.item-link 元素")
                return products

            # 只取分页前的商品，排除"为你推荐"
            limit = min(count_before_pager, len(items))
            logger.info("共找到 %d 个 a.item-link，取前 %d 个", len(items), limit)

            for item in items[:limit]:
                try:
                    product = self._parse_re_item(item)
                    if product and product.get("title"):
                        products.append(product)
                except Exception:
                    pass
        except Exception as e:
            logger.warning("解析京东热卖搜索页失败: %s", e)
        return products

    def _parse_re_item(self, item) -> Optional[Dict]:
        """解析京东热卖单个商品（data-item 在 img 标签上）"""
        product: Dict = {
            "platform": self.platform, "product_id": "", "title": "",
            "main_image": "", "price": 0, "original_price": None,
            "discount": None, "sales_volume": "", "good_rate": "",
            "shop_name": "", "product_url": "",
        }
        try:
            img = item.find_element(By.CSS_SELECTOR, "img[data-item]")
            data_item_str = img.get_attribute("data-item")
            if not data_item_str:
                return None
            data_item_str = data_item_str.replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
            data = json.loads(data_item_str)

            product["product_id"] = data.get("id", "")
            product["title"] = data.get("title", "")

            price_str = data.get("price", "0")
            try:
                product["price"] = float(price_str)
            except (ValueError, TypeError):
                product["price"] = 0

            land_url = data.get("landUrl", "")
            if land_url:
                product["product_url"] = land_url
            else:
                pid = product["product_id"]
                if pid:
                    product["product_url"] = f"https://item.jd.com/{pid}.html"

            img_url = data.get("imageUrl", "")
            if img_url:
                if img_url.startswith("//"):
                    img_url = "https:" + img_url
                elif not img_url.startswith("http"):
                    img_url = "https://img14.360buyimg.com/" + img_url
                product["main_image"] = normalize_jd_cdn_image_url(img_url)

            product["shop_name"] = data.get("shopName", "")

            cc = data.get("cc", "")
            sales = data.get("sales", "")
            month_sales = data.get("monthSales", "")
            product["sales_volume"] = sales or cc or month_sales or ""

            gcp = data.get("gcp")
            if gcp:
                product["good_rate"] = f"{gcp}%好评"

            return product
        except json.JSONDecodeError as e:
            logger.debug("解析 data-item JSON 失败: %s", e)
            return None
        except Exception:
            return None

    def _parse_search_page(self) -> List[Dict]:
        products: List[Dict] = []
        try:
            self.wait.until(EC.presence_of_element_located((By.XPATH, "//li[contains(@class, 'gl-item')]")))
            items = self.driver.find_elements(By.XPATH, "//li[contains(@class, 'gl-item')]")
            for item in items[:10]:
                try:
                    product = self._parse_item(item)
                    if product:
                        products.append(product)
                except Exception:
                    pass
        except Exception as e:
            logger.warning("解析京东搜索页失败: %s", e)
        return products

    def _parse_item(self, item) -> Optional[Dict]:
        product: Dict = {
            "platform": self.platform, "product_id": "", "title": "",
            "main_image": "", "price": 0, "original_price": None,
            "discount": None, "sales_volume": "", "good_rate": "",
            "shop_name": "", "product_url": "",
        }
        try:
            sku_id = item.get_attribute("data-sku")
            if not sku_id:
                return None
            product["product_id"] = sku_id
            product["product_url"] = f"https://item.jd.com/{sku_id}.html"
            try:
                el = item.find_element(By.XPATH, ".//div[contains(@class, 'p-name')]//em")
                product["title"] = el.text.strip()
            except Exception:
                pass
            try:
                el = item.find_element(By.XPATH, ".//div[contains(@class, 'p-img')]//img")
                src = el.get_attribute("src") or el.get_attribute("data-lazy-img")
                if src and src.startswith("//"):
                    src = "https:" + src
                product["main_image"] = normalize_jd_cdn_image_url(src or "")
            except Exception:
                pass
            try:
                el = item.find_element(By.XPATH, ".//div[contains(@class, 'p-price')]//i")
                m = re.search(r"[\d.]+", el.text.strip())
                if m:
                    product["price"] = float(m.group())
            except Exception:
                pass
            try:
                el = item.find_element(By.XPATH, ".//div[contains(@class, 'p-commit')]//a")
                product["sales_volume"] = el.text.strip()
            except Exception:
                pass
            try:
                el = item.find_element(By.XPATH, ".//div[contains(@class, 'p-shop')]//a")
                product["shop_name"] = el.text.strip()
            except Exception:
                pass
            return product
        except Exception:
            return None

    def _save_product(self, product: Dict):
        try:
            pid = db.insert_product({
                "product_id": product["product_id"], "platform": product["platform"],
                "title": product["title"], "main_image": product["main_image"],
                "shop_name": product["shop_name"], "product_url": product["product_url"],
            })
            if pid:
                db.insert_price_history(pid, {
                    "price": product["price"], "original_price": product.get("original_price"),
                    "discount": product.get("discount"),
                    "sales_volume": product.get("sales_volume", ""),
                    "good_rate": product.get("good_rate", ""),
                })
                logger.info("已保存京东商品: %s", product["title"][:40])
        except Exception as e:
            logger.error("保存京东商品失败: %s", e)


if __name__ == "__main__":
    from application import create_app
    app = create_app()
    with app.app_context():
        spider = JingdongSpider()
        try:
            spider.start()
            products = spider.search_products("iPhone 15", max_pages=2)
            print(f"共获取 {len(products)} 个京东商品")
        finally:
            spider.close()
