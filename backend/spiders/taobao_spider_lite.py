"""
淘宝爬虫 — 轻量版（类似京东方案C）
=====================================
策略：打开 www.taobao.com → 关闭首页登录弹窗 → 输入关键词搜索 → 关闭搜索后登录弹窗 → 解析商品数据 → 翻页采集

关键发现（2026-05-03 实测确认）：
  - 搜索入口：www.taobao.com 首页搜索框 #q，回车键提交（.btn-search 不可用）
  - 搜索结果页商品卡片容器：[class*="contentWrapAdapt"]
  - 商品列表容器：[class*="contentWrapper"]（leftContent 的子元素）
  - 标题：[class*="title"]，title 属性包含完整标题
  - 价格：[class*="innerPriceWrapper"] 或 [class*="priceInt"]
  - 图片：img[class*="mainImg"]，src 以 //img.alicdn.com 开头
  - 店铺：[class*="shopName"]
  - 商品链接：a[href*="click.simba.taobao.com"]（广告跳转链接）
  - 下一页：button.next-pagination-item.next-next
  - 分页信息：span.next-pagination-display → "1/100"
  - 价格+销量+地区 在同一个 priceWrapper 中，需正则拆分

登录弹窗（两种形态）：
  形态A — J_MIDDLEWARE_FRAME_WIDGET 容器（搜索结果页）
    关闭按钮：<img> 标签（cursor:pointer）
  形态B — iframe 登录弹窗（首页/搜索页，login.taobao.com）
    关闭方式：JS 移除 iframe 的父容器
  ⚠ 弹窗内容在 iframe 中，Selenium snapshot 无法捕获，必须用 JS 操作外层容器

注意事项：
  - 淘宝使用 CSS Modules，类名带动态哈希（如 title--ASST27UY），只能用 [class*="xxx"] 匹配
  - 首页和搜索后都可能弹出登录框，需要两次关闭
  - 每页约 48 个商品（6列×8行），共约 100 页
  - 价格在 priceWrapper 中与销量、地区混在一起，需正则提取
"""
from __future__ import annotations

import logging
import os
import random
import re
import sys
import time
from typing import Dict, List, Optional
from urllib.parse import quote

from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.edge.options import Options as EdgeOptions
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv()

from models.database import db

logger = logging.getLogger(__name__)

_VISIBLE = os.getenv("TAOBAO_LITE_VISIBLE", "").lower() in ("1", "true", "yes")
# 连接到已打开的浏览器（方法1：远程调试端口）
_DEBUG_PORT = os.getenv("TAOBAO_LITE_DEBUG_PORT", "")

# 首页入口（阿里妈妈推广链接，模拟从搜索引擎进入，降低反爬检测）
HOME_URL = "https://www.taobao.com/wow/z/tbhome/pcsem/alimama?refpid=mm_2898300158_3078300397_115665800437&keyword=%E6%B7%98%E5%AE%9D&bc_fl_src=tbsite_T9W2LtnM&channelSrp=bingSomama&msclkid=64a7d08d71b81e01e950b97b83242658&clk1=05572ef07ec896c270aaae96fa678ff7&upsId=05572ef07ec896c270aaae96fa678ff7"

# 简单 UA 池
_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36 Edg/129.0.0.0",
]


class TaobaoSpiderLite:
    """淘宝爬虫 — 轻量版（关闭登录弹窗后直接解析）"""

    def __init__(self):
        self.platform = "taobao"
        self.driver: Optional[webdriver.Edge] = None
        self.wait: Optional[WebDriverWait] = None

    # ------------------------------------------------------------------
    #  浏览器管理
    # ------------------------------------------------------------------

    def _create_driver(self) -> webdriver.Edge:
        # ★ 方法1：连接到已打开的真实浏览器（通过远程调试端口）
        # 设置环境变量 TAOBAO_LITE_DEBUG_PORT=9222 后生效
        if _DEBUG_PORT:
            logger.info("连接到已打开的浏览器（调试端口: %s）", _DEBUG_PORT)
            options = EdgeOptions()
            options.add_experimental_option("debuggerAddress", f"127.0.0.1:{_DEBUG_PORT}")
            driver = webdriver.Edge(options=options)
            logger.info("已连接到真实浏览器")
            return driver

        # 默认：启动新的浏览器实例
        options = EdgeOptions()
        # 基础反检测
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)
        # 真实窗口大小（避免 headless 小窗口特征）
        options.add_argument("--window-size=1920,1080")
        # 禁用图片加载加速（减少特征）
        options.add_argument("--disable-features=IsolateOrigins,site-per-process")
        # 真实 UA
        options.add_argument(f"user-agent={random.choice(_USER_AGENTS)}")
        if not _VISIBLE:
            options.add_argument("--headless=new")

        driver = webdriver.Edge(options=options)

        # ★ 关键：在每个新页面加载前注入反检测脚本（比 execute_script 更早）
        stealth_js = """
        // 1. 隐藏 webdriver 标志
        Object.defineProperty(navigator, 'webdriver', {
            get: () => undefined,
            configurable: true
        });

        // 2. 伪装 Chrome 对象
        window.chrome = {
            app: {
                isInstalled: false,
                InstallState: {DISABLED: 'disabled', INSTALLED: 'installed'},
                RunningState: {CANNOT_RUN: 'cannot_run', READY_TO_RUN: 'ready_to_run', RUNNING: 'running'}
            },
            runtime: {
                OnInstalledReason: {CHROME_UPDATE: 'chrome_update', INSTALL: 'install', SHARED_MODULE_UPDATE: 'shared_module_update', UPDATE: 'update'},
                OnRestartRequiredReason: {APP_UPDATE: 'app_update', OS_UPDATE: 'os_update', PERIODIC: 'periodic'}
            },
            csi: function() {},
            loadTimes: function() {}
        };

        // 3. 伪装插件和 MIME 类型
        Object.defineProperty(navigator, 'plugins', {
            get: () => [1, 2, 3, 4, 5],
            configurable: true
        });
        Object.defineProperty(navigator, 'mimeTypes', {
            get: () => [1, 2, 3, 4, 5],
            configurable: true
        });

        // 4. 伪装语言
        Object.defineProperty(navigator, 'languages', {
            get: () => ['zh-CN', 'zh', 'en'],
            configurable: true
        });

        // 5. 伪装 permissions
        const originalQuery = window.navigator.permissions.query;
        window.navigator.permissions.query = (parameters) =>
            parameters.name === 'notifications'
                ? Promise.resolve({state: Notification.permission})
                : originalQuery(parameters);

        // 6. 伪装 WebGL 渲染器
        const getParameter = WebGLRenderingContext.prototype.getParameter;
        WebGLRenderingContext.prototype.getParameter = function(parameter) {
            if (parameter === 37445) return 'Intel Inc.';
            if (parameter === 37446) return 'Intel Iris OpenGL Engine';
            return getParameter.call(this, parameter);
        };
        """
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": stealth_js})

        # 额外：设置 webdriver 为 undefined（兜底）
        driver.execute_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )

        return driver

    def start(self):
        if self.driver is None:
            self.driver = self._create_driver()
            self.wait = WebDriverWait(self.driver, 15)
            logger.info("淘宝轻量版爬虫启动成功")

    def close(self):
        if self.driver:
            self.driver.quit()
            self.driver = None
            self.wait = None
            logger.info("淘宝轻量版爬虫已关闭")

    # ------------------------------------------------------------------
    #  搜索入口
    # ------------------------------------------------------------------

    def search_products(self, keyword: str, max_pages: int = 2) -> List[Dict]:
        all_products: List[Dict] = []
        try:
            self.start()

            # 1. 先打开淘宝首页（www.taobao.com，带合法 referrer 降低反爬检测）
            logger.info("打开淘宝首页: %s", HOME_URL)
            self.driver.get(HOME_URL)
            time.sleep(random.uniform(2, 3))

            # 1.5 ★ 首页也可能弹出登录框（iframe 登录弹窗），先尝试关闭
            self._close_login_popup()
            time.sleep(random.uniform(0.5, 1))

            # 2. 在首页做些浏览行为，模拟真人
            self._browse_homepage()
            time.sleep(random.uniform(1, 2))

            # 3. 在搜索框中输入关键词
            self._input_search(keyword)
            time.sleep(random.uniform(1, 2))

            # 4. 点击搜索按钮（优先回车键提交，更可靠）
            self._click_search_button()
            time.sleep(random.uniform(2, 4))

            # 5. 搜索后可能再次弹出登录弹窗，再次关闭
            self._close_login_popup()
            time.sleep(1)

            # 6. 等待商品列表加载
            self._wait_for_products()
            time.sleep(1)

            # 6. 逐页采集
            for page_num in range(1, max_pages + 1):
                logger.info("正在采集淘宝第 %d 页...", page_num)
                products = self._parse_search_page()
                if products:
                    all_products.extend(products)
                    try:
                        from services.crawl_runner import crawl_report_fetch_progress

                        crawl_report_fetch_progress(len(all_products), page_num)
                    except Exception:
                        pass
                    for product in products:
                        self._save_product(product)
                    logger.info(
                        "淘宝第 %d 页：获取 %d 条（累计 %d 条）",
                        page_num, len(products), len(all_products),
                    )
                else:
                    logger.warning("淘宝第 %d 页未获取到商品数据", page_num)

                # 翻页（关闭登录弹窗后翻页无反爬影响）
                if page_num < max_pages:
                    if not self._go_next_page():
                        logger.info("没有下一页，停止翻页")
                        break
                    time.sleep(random.uniform(2, 4))

            logger.info("淘宝轻量版共获取 %d 条商品", len(all_products))

        except Exception as e:
            logger.error("淘宝搜索失败: %s", e, exc_info=True)
        finally:
            self.close()

        return all_products

    # ------------------------------------------------------------------
    #  搜索框操作
    # ------------------------------------------------------------------

    def _input_search(self, keyword: str):
        """在搜索框中输入关键词"""
        try:
            # 淘宝搜索框选择器：#q 是经典选择器，同时尝试其他
            search_input = WebDriverWait(self.driver, 10).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "#q, #mq, [class*='searchInput']"))
            )
            search_input.clear()
            # 逐字符输入，模拟真人
            for char in keyword:
                search_input.send_keys(char)
                time.sleep(random.uniform(0.05, 0.15))
            logger.info("已输入搜索关键词: %s", keyword)
        except Exception as e:
            logger.error("输入搜索关键词失败: %s", e)

    def _click_search_button(self):
        """点击搜索按钮（优先回车键提交，更可靠）"""
        try:
            from selenium.webdriver.common.keys import Keys
            # ★ 优先用回车键提交搜索（兼容 www.taobao.com 和 s.taobao.com）
            search_input = self.driver.find_element(By.CSS_SELECTOR, "#q, #mq")
            search_input.send_keys(Keys.ENTER)
            logger.info("已通过回车键提交搜索")
        except Exception as e:
            logger.warning("回车键搜索失败，尝试点击按钮: %s", e)
            # 备选：尝试点击搜索按钮
            try:
                search_btn = self.driver.find_element(
                    By.CSS_SELECTOR,
                    ".btn-search, button[class*='search'], [class*='searchButton'], input.btn-search"
                )
                search_btn.click()
                logger.info("已点击搜索按钮")
            except Exception as e2:
                logger.error("点击搜索按钮也失败: %s", e2)

    # ------------------------------------------------------------------
    #  首页浏览行为（模拟真人）
    # ------------------------------------------------------------------

    def _browse_homepage(self):
        """在首页做些浏览行为，建立真实用户特征"""
        try:
            # 随机滚动一下首页
            scroll_y = random.randint(200, 600)
            self.driver.execute_script(f"window.scrollTo(0, {scroll_y});")
            time.sleep(random.uniform(0.5, 1.0))
            # 滚回顶部
            self.driver.execute_script("window.scrollTo(0, 0);")
            time.sleep(random.uniform(0.3, 0.6))
            logger.info("已模拟首页浏览行为")
        except Exception:
            pass

    # ------------------------------------------------------------------
    #  登录弹窗处理
    # ------------------------------------------------------------------

    def _close_login_popup(self):
        """关闭淘宝登录弹窗。

        淘宝登录弹窗有两种形态（2026-05-03 实测确认）：
          形态A — 搜索结果页弹窗：
            - 容器：div.J_MIDDLEWARE_FRAME_WIDGET（position:fixed，全屏遮罩）
            - 关闭按钮：<img> 标签（cursor:pointer），位于弹窗右上角
            - 登录表单：<iframe> 来自 login.taobao.com
          形态B — 首页/搜索页 iframe 登录弹窗：
            - 容器：div 包裹的 iframe（login.taobao.com）
            - 关闭方式：移除整个弹窗容器或其父遮罩层

        注意：弹窗内容在 iframe 中，Selenium snapshot/accessibility tree 无法捕获，
        必须用 JS 操作 iframe 外层的容器元素。
        """
        # 等待弹窗出现（最多等5秒）
        for attempt in range(5):
            time.sleep(1)
            try:
                # ★ 策略1：JS 精准移除弹窗（最可靠，不依赖 CSS 选择器匹配）
                result = self.driver.execute_script("""
                    // 方法A：查找 J_MIDDLEWARE_FRAME_WIDGET 容器
                    var popup = document.querySelector('.J_MIDDLEWARE_FRAME_WIDGET');
                    if (popup && popup.offsetParent !== null) {
                        var imgs = popup.querySelectorAll('img');
                        for (var i = 0; i < imgs.length; i++) {
                            var style = imgs[i].getAttribute('style') || '';
                            if (style.indexOf('cursor') !== -1) {
                                imgs[i].click();
                                return 'clicked_middleware_img';
                            }
                        }
                        popup.remove();
                        document.body.style.overflow = 'auto';
                        return 'removed_middleware_popup';
                    }

                    // 方法B：查找包含 login.taobao.com iframe 的弹窗容器
                    var iframes = document.querySelectorAll('iframe');
                    for (var i = 0; i < iframes.length; i++) {
                        var src = iframes[i].getAttribute('src') || '';
                        if (src.indexOf('login.taobao.com') !== -1) {
                            // 找到登录 iframe，向上查找可移除的弹窗容器
                            var container = iframes[i].parentElement;
                            for (var j = 0; j < 5; j++) {
                                if (!container) break;
                                var tag = container.tagName.toLowerCase();
                                var cls = container.getAttribute('class') || '';
                                var style = container.getAttribute('style') || '';
                                // 找到有遮罩特征的容器（fixed定位或半透明背景）
                                if (style.indexOf('fixed') !== -1 ||
                                    style.indexOf('overlay') !== -1 ||
                                    cls.indexOf('modal') !== -1 ||
                                    cls.indexOf('dialog') !== -1 ||
                                    cls.indexOf('popup') !== -1 ||
                                    cls.indexOf('MIDDLEWARE') !== -1) {
                                    container.remove();
                                    document.body.style.overflow = 'auto';
                                    return 'removed_login_iframe_container';
                                }
                                container = container.parentElement;
                            }
                            // 找不到合适的容器，直接移除 iframe 的父级
                            if (iframes[i].parentElement) {
                                iframes[i].parentElement.remove();
                                document.body.style.overflow = 'auto';
                                return 'removed_login_iframe_parent';
                            }
                        }
                    }

                    // 方法C：查找任何 position:fixed 的遮罩层（通用兜底）
                    var allFixed = document.querySelectorAll('*');
                    for (var k = 0; k < allFixed.length; k++) {
                        var elStyle = window.getComputedStyle(allFixed[k]);
                        if (elStyle.position === 'fixed' &&
                            allFixed[k].tagName !== 'BODY' &&
                            allFixed[k].tagName !== 'HTML') {
                            var zIndex = parseInt(elStyle.zIndex) || 0;
                            if (zIndex > 100) {
                                // 高 z-index 的 fixed 元素可能是弹窗遮罩
                                var children = allFixed[k].querySelectorAll('iframe');
                                if (children.length > 0) {
                                    allFixed[k].remove();
                                    document.body.style.overflow = 'auto';
                                    return 'removed_high_zindex_overlay';
                                }
                            }
                        }
                    }

                    return null;
                """)
                if result:
                    logger.info("已关闭登录弹窗: %s", result)
                    time.sleep(0.5)
                    return True
            except Exception as e:
                logger.debug("关闭弹窗尝试 %d 失败: %s", attempt + 1, e)

        # 策略2：Selenium 点击（兜底）
        try:
            popup = self.driver.find_element(
                By.CSS_SELECTOR, ".J_MIDDLEWARE_FRAME_WIDGET"
            )
            if popup.is_displayed():
                imgs = popup.find_elements(By.TAG_NAME, "img")
                for img in imgs:
                    style = img.get_attribute("style") or ""
                    if "cursor" in style:
                        img.click()
                        logger.info("已通过 Selenium 点击弹窗关闭图片")
                        time.sleep(0.5)
                        return True
        except Exception:
            pass

        logger.debug("未发现登录弹窗或已自动消失")
        return False

    # ------------------------------------------------------------------
    #  等待商品加载
    # ------------------------------------------------------------------

    def _wait_for_products(self):
        """等待商品列表加载完成"""
        try:
            self.wait.until(
                EC.presence_of_element_located(
                    (By.CSS_SELECTOR, '[class*="contentWrapAdapt"]')
                )
            )
            logger.info("商品列表已加载")
        except Exception:
            logger.warning("等待商品列表超时，尝试继续...")

    # ------------------------------------------------------------------
    #  页面解析
    # ------------------------------------------------------------------

    def _parse_search_page(self) -> List[Dict]:
        """解析当前页面的商品列表"""
        products: List[Dict] = []
        try:
            # 查找所有商品卡片
            cards = self.driver.find_elements(
                By.CSS_SELECTOR, '[class*="contentWrapAdapt"]'
            )
            logger.info("找到 %d 个商品卡片", len(cards))

            for card in cards:
                product = self._parse_card(card)
                if product:
                    products.append(product)

        except Exception as e:
            logger.error("解析搜索页失败: %s", e)
        return products

    def _parse_card(self, card) -> Optional[Dict]:
        """解析单个商品卡片"""
        product: Dict = {
            "platform": self.platform,
            "product_id": "",
            "title": "",
            "main_image": "",
            "price": 0,
            "original_price": None,
            "discount": None,
            "sales_volume": "",
            "good_rate": "",
            "shop_name": "",
            "product_url": "",
        }
        try:
            # --- 标题 ---
            title_el = card.find_element(
                By.CSS_SELECTOR, '[class*="title"]'
            )
            # 优先使用 title 属性（完整标题），否则用文本
            title_text = title_el.get_attribute("title") or title_el.text.strip()
            if not title_text:
                return None
            product["title"] = title_text

            # --- 价格 ---
            price = self._extract_price(card)
            product["price"] = price

            # --- 商品链接 ---
            link_el = card.find_element(
                By.CSS_SELECTOR,
                'a[href*="click.simba.taobao.com"], a[href*="s.click.taobao.com"], a[href*="item.taobao.com"], a[href*="detail.tmall.com"]',
            )
            product["product_url"] = link_el.get_attribute("href") or ""

            # --- 从链接中提取商品ID ---
            product["product_id"] = self._extract_product_id(product["product_url"])

            # --- 图片 ---
            try:
                img = card.find_element(
                    By.CSS_SELECTOR, 'img[class*="mainImg"]'
                )
                img_url = img.get_attribute("src") or ""
                if img_url.startswith("//"):
                    img_url = "https:" + img_url
                product["main_image"] = img_url
            except Exception:
                pass

            # --- 店铺 ---
            try:
                shop_el = card.find_element(
                    By.CSS_SELECTOR, '[class*="shopName"]'
                )
                product["shop_name"] = shop_el.text.strip()
            except Exception:
                pass

            # --- 销量 ---
            product["sales_volume"] = self._extract_sales(card)

            return product

        except Exception as e:
            logger.debug("解析商品卡片失败: %s", e)
            return None

    def _extract_price(self, card) -> float:
        """从 priceWrapper 中提取价格数字"""
        try:
            price_el = card.find_element(
                By.CSS_SELECTOR, '[class*="innerPriceWrapper"]'
            )
            price_text = price_el.text.strip()
            # 提取数字（含小数点）
            match = re.search(r"[\d]+\.?\d*", price_text)
            if match:
                return float(match.group())
        except Exception:
            pass
        # 备选：priceInt
        try:
            price_int = card.find_element(
                By.CSS_SELECTOR, '[class*="priceInt"]'
            )
            text = price_int.text.strip()
            if text:
                return float(text)
        except Exception:
            pass
        return 0

    def _extract_product_id(self, url: str) -> str:
        """从URL中提取商品ID"""
        if not url:
            return ""
        # click.simba.taobao.com 链接中可能包含 itemId
        match = re.search(r'(?:itemId|id)=(\d+)', url)
        if match:
            return match.group(1)
        # item.taobao.com/item.htm?id=xxx
        match = re.search(r'id=(\d+)', url)
        if match:
            return match.group(1)
        # detail.tmall.com/item.htm?id=xxx
        match = re.search(r'/item\.htm\?.*id=(\d+)', url)
        if match:
            return match.group(1)
        return ""

    def _extract_sales(self, card) -> str:
        """从 priceWrapper 中提取销量信息"""
        try:
            price_wrapper = card.find_element(
                By.CSS_SELECTOR, '[class*="priceWrapper"]'
            )
            text = price_wrapper.text.strip()
            # 匹配 "xxx人付款" 或 "xxx+人付款" 或 "1万+人付款"
            match = re.search(r'(\d[\d,.]*\+?万?人付款)', text)
            if match:
                return match.group(1)
        except Exception:
            pass
        return ""

    # ------------------------------------------------------------------
    #  翻页
    # ------------------------------------------------------------------

    def _go_next_page(self) -> bool:
        """点击下一页按钮"""
        try:
            next_btn = self.driver.find_element(
                By.CSS_SELECTOR, 'button.next-pagination-item.next-next'
            )
            if next_btn.is_enabled():
                next_btn.click()
                logger.info("已点击下一页")
                # 等待页面更新
                time.sleep(random.uniform(1.5, 3))
                return True
            else:
                logger.info("下一页按钮已禁用")
                return False
        except Exception as e:
            logger.warning("点击下一页失败: %s", e)
            return False

    # ------------------------------------------------------------------
    #  滚动加载
    # ------------------------------------------------------------------

    def _quick_scroll(self):
        """快速滚动页面以触发懒加载"""
        total_height = self.driver.execute_script("return document.body.scrollHeight")
        current = 0
        step = 400
        while current < total_height:
            self.driver.execute_script(f"window.scrollTo(0, {current});")
            current += step
            time.sleep(random.uniform(0.3, 0.6))
            new_height = self.driver.execute_script("return document.body.scrollHeight")
            if new_height > total_height:
                total_height = new_height

    # ------------------------------------------------------------------
    #  数据保存
    # ------------------------------------------------------------------

    def _save_product(self, product: Dict):
        try:
            pid = db.insert_product({
                "product_id": product["product_id"],
                "platform": product["platform"],
                "title": product["title"],
                "main_image": product["main_image"],
                "shop_name": product["shop_name"],
                "product_url": product["product_url"],
            })
            if pid:
                db.insert_price_history(pid, {
                    "price": product["price"],
                    "original_price": product.get("original_price"),
                    "discount": product.get("discount"),
                    "sales_volume": product.get("sales_volume", ""),
                    "good_rate": product.get("good_rate", ""),
                })
                logger.info("已保存淘宝商品: %s", product["title"][:40])
        except Exception as e:
            logger.error("保存淘宝商品失败: %s", e)


if __name__ == "__main__":
    from application import create_app

    app = create_app()
    with app.app_context():
        spider = TaobaoSpiderLite()
        try:
            products = spider.search_products("电脑", max_pages=2)
            print(f"共获取 {len(products)} 个淘宝商品")
            for p in products[:5]:
                print(f"  [{p['price']}] {p['title'][:50]}")
        finally:
            spider.close()
