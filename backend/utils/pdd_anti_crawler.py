"""
拼多多反爬虫系统 - Playwright版
=====================================

使用Playwright+Chromium+playwright_stealth的完整反爬方案

仅用于毕业设计，非商业用途
"""

import os
import sys
import time
import json
import base64
import hashlib
import hmac
import sqlite3
import secrets
import logging
import random
import re
import math
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from collections import deque
from threading import Lock
from io import BytesIO

# Playwright导入
try:
    from playwright.async_api import async_playwright, Browser, Page, BrowserContext
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False

try:
    from playwright_stealth import stealth_async
    STEALTH_AVAILABLE = True
except ImportError:
    STEALTH_AVAILABLE = False


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class PDDUserAgentPool:
    """
    iOS Safari UA池 - 拼多多专用
    """
    
    UA_LIST = [
        "Mozilla/5.0 (iPhone14,6; U; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1",
        "Mozilla/5.0 (iPhone14,5; U; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1",
        "Mozilla/5.0 (iPhone14,3; U; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1",
    ]
    
    @classmethod
    def random(cls) -> str:
        """随机获取iOS Safari UA"""
        return random.choice(cls.UA_LIST)


class PDDBezierMouse:
    """
    贝塞尔曲线鼠标轨迹生成器
    """
    
    @staticmethod
    def generate_bezier_points(start: Tuple[int, int], end: Tuple[int, int], num_points: int = 30) -> List[Tuple[int, int]]:
        """生成三次贝塞尔曲线点"""
        distance = math.sqrt((end[0] - start[0])**2 + (end[1] - start[1])**2)
        
        cp1 = (
            start[0] + random.uniform(-distance/3, distance/3),
            start[1] + random.uniform(-distance/3, distance/3)
        )
        cp2 = (
            end[0] + random.uniform(-distance/3, distance/3),
            end[1] + random.uniform(-distance/3, distance/3)
        )
        
        points = []
        for i in range(num_points + 1):
            t = i / num_points
            x = (1-t)**3 * start[0] + 3*(1-t)**2*t * cp1[0] + 3*(1-t)*t**2 * cp2[0] + t**3 * end[0]
            y = (1-t)**3 * start[1] + 3*(1-t)**2*t * cp1[1] + 3*(1-t)*t**2 * cp2[1] + t**3 * end[1]
            points.append((int(x), int(y)))
        
        return points
    
    @staticmethod
    async def move_with_bezier(page: Page, target_x: int, target_y: int):
        """使用贝塞尔曲线移动鼠标"""
        try:
            start_pos = await page.mouse.position()
            points = PDDBezierMouse.generate_bezier_points(
                (int(start_pos['x']), int(start_pos['y'])),
                (target_x, target_y)
            )
            
            for point in points:
                await page.mouse.move(point[0], point[1])
                await page.wait_for_timeout(random.randint(1, 5))
                
        except Exception as e:
            logger.warning(f"贝塞尔曲线移动失败: {e}")


class PDDProxyPool:
    """
    阿布云高匿住宅代理池
    """
    
    def __init__(self):
        self.proxies = []
        self.current_index = 0
    
    def add_proxy(self, proxy: str):
        """添加代理"""
        if proxy not in self.proxies:
            self.proxies.append(proxy)
    
    def add_abuyun_proxy(self, proxy_host: str, proxy_port: str, proxy_user: str, proxy_pass: str):
        """添加阿布云代理"""
        proxy = f"http://{proxy_user}:{proxy_pass}@{proxy_host}:{proxy_port}"
        self.add_proxy(proxy)
    
    def get_random_proxy(self) -> Optional[str]:
        """随机获取代理"""
        if not self.proxies:
            return None
        return random.choice(self.proxies)


class PDDQuotaManager:
    """
    配额管理器 - 单IP每小时≤20次请求
    """
    
    def __init__(self, db_path: str = None):
        if db_path is None:
            db_path = os.path.expanduser('~/.pdd_playwright_quota.db')
        
        self.db_path = Path(db_path)
        self._init_db()
        self.lock = Lock()
    
    def _init_db(self):
        """初始化数据库"""
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ip TEXT NOT NULL,
                timestamp REAL NOT NULL
            )
        """)
        
        conn.commit()
        conn.close()
    
    def can_request(self, ip: str, max_per_hour: int = 20) -> bool:
        """检查是否可以请求"""
        with self.lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            one_hour_ago = time.time() - 3600
            cursor.execute("""
                SELECT COUNT(*) FROM requests WHERE ip = ? AND timestamp > ?
            """, (ip, one_hour_ago))
            
            count = cursor.fetchone()[0]
            conn.close()
            
            return count < max_per_hour
    
    def record_request(self, ip: str):
        """记录请求"""
        with self.lock:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT INTO requests (ip, timestamp) VALUES (?, ?)
            """, (ip, time.time()))
            
            conn.commit()
            conn.close()


class PDDCSSSelector:
    """
    CSS选择器匹配器
    """
    
    @staticmethod
    def get_price_selector() -> str:
        """价格选择器"""
        return ".price"
    
    @staticmethod
    def get_discount_selector() -> str:
        """优惠选择器"""
        return ".discount, .coupon, .promotion"


class PDDDiscountMatcher:
    """
    优惠信息正则匹配器
    """
    
    @staticmethod
    def extract_discount(text: str) -> Optional[str]:
        """提取优惠信息"""
        pattern = r"(立减|券后|直降)\d+元"
        matches = re.findall(pattern, text)
        if matches:
            return matches[0]
        return None


class PDDRandomDelay:
    """
    随机延迟器 - 5-12秒随机时长
    """
    
    @staticmethod
    async def wait():
        """等待随机时间"""
        delay = random.uniform(5, 12)
        logger.info(f"等待 {delay:.2f} 秒")
        await asyncio.sleep(delay)
    
    @staticmethod
    async def wait_before_search():
        """搜索前等待3-7秒"""
        delay = random.randint(3000, 7000)
        logger.info(f"搜索前等待 {delay/1000:.2f} 秒")
        await asyncio.sleep(delay / 1000)


class PDDPlaywrightBrowser:
    """
    Playwright浏览器管理器
    """
    
    def __init__(self):
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
    
    async def launch(self, proxy: Optional[str] = None):
        """启动浏览器"""
        if not PLAYWRIGHT_AVAILABLE:
            raise ImportError("playwright未安装，请执行: pip install playwright && playwright install chromium")
        
        self.playwright = await async_playwright().start()
        
        launch_options = {
            "headless": False,
            "args": [
                "--disable-blink-features=AutomationControlled",
                "--disable-features=IsolateOrigins,site-per-process",
                "--disable-webgl",
            ]
        }
        
        if proxy:
            launch_options["proxy"] = {"server": proxy}
        
        self.browser = await self.playwright.chromium.launch(**launch_options)
        
        # 创建无痕模式上下文
        self.context = await self.browser.new_context(
            viewport={"width": 390, "height": 844},
            user_agent=PDDUserAgentPool.random(),
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            java_script_enabled=True,
            is_mobile=True,
            has_touch=True,
            device_scale_factor=3
        )
        
        self.page = await self.context.new_page()
        
        # 应用playwright_stealth
        if STEALTH_AVAILABLE:
            await stealth_async(self.page)
        
        # 额外隐藏自动化特征
        await self._hide_automation_features()
        
        logger.info("Playwright浏览器启动成功")
    
    async def _hide_automation_features(self, page: Page = None):
        """隐藏自动化特征"""
        target_page = page or self.page
        
        await target_page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
            
            Object.defineProperty(navigator, 'plugins', {
                get: () => [1, 2, 3, 4, 5]
            });
            
            Object.defineProperty(navigator, 'languages', {
                get: () => ['zh-CN', 'zh', 'en']
            });
            
            window.chrome = {
                runtime: {}
            };
            
            const originalGetContext = HTMLCanvasElement.prototype.getContext;
            HTMLCanvasElement.prototype.getContext = function(type) {
                if (type === 'webgl' || type === 'webgl2') {
                    return null;
                }
                return originalGetContext.apply(this, arguments);
            };
            
            const originalToDataURL = HTMLCanvasElement.prototype.toDataURL;
            HTMLCanvasElement.prototype.toDataURL = function(type, quality) {
                const result = originalToDataURL.apply(this, arguments);
                if (!type || !type.startsWith('image/png')) {
                    try {
                        const base64 = result.split(',')[1];
                        if (!base64) return result;
                        
                        const binary = atob(base64);
                        const bytes = new Uint8Array(binary.length);
                        for (let i = 0; i < binary.length; i++) {
                            bytes[i] = binary.charCodeAt(i);
                            if (i % 4 === 0) {
                                bytes[i] = (bytes[i] + Math.random() * 2 - 1) & 0xFF;
                            }
                        }
                        
                        const noisyBase64 = btoa(String.fromCharCode.apply(null, new Uint8Array(bytes.buffer)));
                        return result.split(',')[0] + ',' + noisyBase64;
                    } catch (e) {
                        return result;
                    }
                }
                return result;
            };
        """)
    
    async def close(self):
        """关闭浏览器"""
        if self.page:
            await self.page.close()
        if self.context:
            await self.context.close()
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()
        
        logger.info("Playwright浏览器已关闭")


class PDDProductExtractor:
    """
    商品信息提取器
    """
    
    @staticmethod
    async def extract_prices(page: Page) -> List[Dict[str, Any]]:
        """提取价格信息"""
        products = []
        
        try:
            price_elements = await page.query_selector_all(".price")
            
            for element in price_elements:
                price_text = await element.inner_text()
                
                product = {
                    "price": price_text.strip(),
                    "discount": None
                }
                
                # 提取优惠信息
                parent_element = await element.evaluate_handle("el => el.parentElement")
                if parent_element:
                    parent_text = await parent_element.inner_text()
                    discount = PDDDiscountMatcher.extract_discount(parent_text)
                    if discount:
                        product["discount"] = discount
                
                products.append(product)
            
            logger.info(f"提取到 {len(products)} 个价格信息")
            
        except Exception as e:
            logger.error(f"提取价格失败: {e}")
        
        return products


class PDDVisitorFlow:
    """
    游客模式访问流程
    """
    
    def __init__(self, browser: PDDPlaywrightBrowser, proxy_pool: PDDProxyPool, quota_manager: PDDQuotaManager):
        self.browser = browser
        self.proxy_pool = proxy_pool
        self.quota_manager = quota_manager
        self.current_ip = "127.0.0.1"
    
    async def run_search(self, keyword: str):
        """执行搜索流程"""
        if not self.browser.page:
            raise Exception("浏览器未启动")
        
        page = self.browser.page
        
        # 1. 搜索前等待
        await PDDRandomDelay.wait_before_search()
        
        # 2. 访问搜索页面
        search_url = f"https://mobile.yangkeduo.com/search_result.html?search_key={keyword}"
        await page.goto(search_url, wait_until="domcontentloaded")
        await page.wait_for_timeout(2000)
        
        # 3. 随机贝塞尔轨迹移动
        target_x = random.randint(100, 290)
        target_y = random.randint(300, 700)
        await PDDBezierMouse.move_with_bezier(page, target_x, target_y)
        
        # 4. 提取商品
        products = await PDDProductExtractor.extract_prices(page)
        
        # 5. 随机进入1-2个详情页
        for i in range(random.randint(1, 2)):
            await self._visit_random_detail(page)
        
        return products
    
    async def _visit_random_detail(self, page: Page):
        """访问随机详情页"""
        try:
            # 点击随机商品
            product_links = await page.query_selector_all("a[href*='/goods/']")
            if not product_links:
                return
            
            link = random.choice(product_links)
            await link.click()
            await page.wait_for_timeout(random.randint(2000, 4000))
            
            # 随机滚动1-3次
            for _ in range(random.randint(1, 3)):
                delta_y = random.randint(500, 2000)
                await page.mouse.wheel(0, delta_y)
                await page.wait_for_timeout(random.randint(500, 1500))
            
            # 返回
            await page.go_back(wait_until="domcontentloaded")
            await page.wait_for_timeout(1000)
            
        except Exception as e:
            logger.warning(f"访问详情页失败: {e}")


__all__ = [
    'PDDUserAgentPool',
    'PDDBezierMouse',
    'PDDProxyPool',
    'PDDQuotaManager',
    'PDDCSSSelector',
    'PDDDiscountMatcher',
    'PDDRandomDelay',
    'PDDPlaywrightBrowser',
    'PDDProductExtractor',
    'PDDVisitorFlow'
]

