"""淘宝采集相关的 Edge 浏览器与反爬辅助工具。"""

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
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from collections import deque
from threading import Lock
from io import BytesIO
from urllib.parse import urljoin, urlparse

# 尝试导入可选依赖
try:
    from pynput.mouse import Controller as MouseController, Button
    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False

try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.backends import default_backend
    CRYPTO_AVAILABLE = True
except ImportError:
    CRYPTO_AVAILABLE = False

try:
    from fontTools.ttLib import TTFont
    FONTTOOLS_AVAILABLE = True
except ImportError:
    FONTTOOLS_AVAILABLE = False

try:
    from msedge.selenium_tools import Edge, EdgeOptions, EdgeService
    MSEDGE_AVAILABLE = True
except ImportError:
    MSEDGE_AVAILABLE = False
    try:
        from selenium.webdriver.edge.options import Options as EdgeOptions
        from selenium.webdriver.edge.service import Service as EdgeService
        from selenium.webdriver.edge import Edge
        EDGE_AVAILABLE = True
    except ImportError:
        EDGE_AVAILABLE = False


# ==================== 日志配置 ====================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ==================== Edge浏览器User-Agent池 ====================
class EdgeUserAgentPool:
    """
    Edge浏览器User-Agent池
    
    包含最新的Edge浏览器UA
    """
    
    EDGE_UA = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 Edg/123.0.0.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36 Edg/122.0.0.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36 Edg/121.0.0.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
    ]
    
    # 移动端Edge UA
    EDGE_MOBILE_UA = [
        "Mozilla/5.0 (Windows Phone 10.0; Android 10; Microsoft; Lumia 950) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36 Edg/124.0.0.0",
    ]
    
    @classmethod
    def random(cls) -> str:
        """随机获取Edge UA"""
        return random.choice(cls.EDGE_UA)
    
    @classmethod
    def mobile(cls) -> str:
        """获取移动端Edge UA"""
        return random.choice(cls.EDGE_MOBILE_UA)
    
    @classmethod
    def chrome_compatible(cls) -> str:
        """获取Chrome兼容模式的UA（部分接口可能需要）"""
        return random.choice(cls.EDGE_UA)


# ==================== Edge浏览器配置 ====================
class EdgeBrowserConfig:
    """
    Edge浏览器配置类
    
    配置EdgeOptions，包括：
    - use_chromium=True
    - excludeSwitches=['enable-automation', 'enable-logging']
    - useAutomationExtension=False
    - --disable-blink-features=AutomationControlled
    - User-Agent设置
    """
    
    @staticmethod
    def get_options(headless: bool = False) -> 'EdgeOptions':
        """
        获取配置好的EdgeOptions
        
        配置参数说明：
        1. use_chromium=True - 启用Chromium内核（新版Edge特性）
        2. excludeSwitches - 移除自动化相关开关
        3. useAutomationExtension - 禁用自动化扩展
        4. disable-blink-features - 禁用Blink自动化特性
        5. 各项浏览器优化参数
        
        参数:
            headless: 是否无头模式
            
        返回:
            配置好的EdgeOptions对象
        """
        options = EdgeOptions()

        # 1. Chromium内核（标准selenium 4.x 默认就是Chromium，无需设置use_chromium）
        
        # 2. 排除自动化开关
        # - enable-automation: 移除"Chrome正受自动测试软件控制"提示
        # - enable-logging: 禁用日志记录
        options.add_experimental_option("excludeSwitches", [
            "enable-automation", 
            "enable-logging"
        ])
        
        # 3. 禁用自动化扩展
        options.add_experimental_option("useAutomationExtension", False)
        
        # 4. 禁用Blink自动化特性
        options.add_argument("--disable-blink-features=AutomationControlled")
        
        # 5. 其他浏览器参数
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--disable-infobars")
        options.add_argument("--disable-extensions")
        options.add_argument("--disable-popup-blocking")
        
        # 6. 随机窗口大小
        width = random.randint(1280, 1920)
        height = random.randint(720, 1080)
        options.add_argument(f"--window-size={width},{height}")
        
        # 7. 随机User-Agent
        options.add_argument(f"--user-agent={EdgeUserAgentPool.random()}")
        
        # 8. 语言设置
        options.add_argument("--lang=zh-CN")
        
        # 9. 时区设置
        options.add_argument("--timezone=Asia/Shanghai")
        
        # 10. 无头模式（可选）
        if headless:
            options.add_argument("--headless")
        
        # 11. 禁用图片加载（可选，加速）
        # prefs = {"profile.managed_default_content_settings.images": 2}
        # options.add_experimental_option("prefs", prefs)
        
        return options
    
    @staticmethod
    def get_browser_args() -> List[str]:
        """
        获取浏览器参数列表
        
        返回:
            浏览器参数列表
        """
        return [
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--disable-infobars",
            "--disable-extensions",
            "--disable-popup-blocking",
            "--lang=zh-CN",
            "--timezone=Asia/Shanghai",
        ]


# ==================== 贝塞尔曲线鼠标轨迹 ====================
class BezierMouseTracker:
    """
    贝塞尔曲线鼠标轨迹生成器
    
    使用pynput库生成真实的三次贝塞尔曲线鼠标移动轨迹。
    三次贝塞尔曲线公式：
    P(t) = (1-t)³·P₀ + 3(1-t)²t·P₁ + 3(1-t)t²·P₂ + t³·P₃
    
    其中P₀、P₁、P₂、P₃是控制点，t∈[0,1]
    """
    
    def __init__(self):
        """初始化鼠标控制器"""
        self.mouse = MouseController() if PYNPUT_AVAILABLE else None
        self.last_position = None
    
    def generate_bezier_points(
        self, 
        start: Tuple[int, int], 
        end: Tuple[int, int],
        num_points: int = 30
    ) -> List[Tuple[int, int]]:
        """
        生成三次贝塞尔曲线路径点
        
        参数:
            start: 起点坐标 (x, y)
            end: 终点坐标 (x, y)
            num_points: 采样点数量（越多曲线越平滑）
            
        返回:
            贝塞尔曲线路径点列表
        """
        # 在起点附近随机生成控制点P₁
        cp1 = (
            start[0] + random.uniform(-80, 80),
            start[1] + random.uniform(-80, 80)
        )
        
        # 在终点附近随机生成控制点P₂
        cp2 = (
            end[0] + random.uniform(-80, 80),
            end[1] + random.uniform(-80, 80)
        )
        
        points = []
        for i in range(num_points + 1):
            t = i / num_points
            
            # 三次贝塞尔曲线公式
            # B(t) = (1-t)³·P₀ + 3(1-t)²t·P₁ + 3(1-t)t²·P₂ + t³·P₃
            one_minus_t = 1 - t
            one_minus_t_sq = one_minus_t ** 2
            t_sq = t ** 2
            
            x = (one_minus_t ** 3) * start[0] + \
                3 * one_minus_t_sq * t * cp1[0] + \
                3 * one_minus_t * t_sq * cp2[0] + \
                (t ** 3) * end[0]
            
            y = (one_minus_t ** 3) * start[1] + \
                3 * one_minus_t_sq * t * cp1[1] + \
                3 * one_minus_t * t_sq * cp2[1] + \
                (t ** 3) * end[1]
            
            points.append((int(x), int(y)))
        
        # 添加微小的随机抖动，模拟人手自然抖动
        jittered = []
        for x, y in points:
            jittered.append((
                x + random.randint(-2, 2),
                y + random.randint(-2, 2)
            ))
        
        return jittered
    
    def move_along_bezier(
        self, 
        target_x: int, 
        target_y: int, 
        duration: float = 1.0
    ) -> None:
        """
        沿贝塞尔曲线移动鼠标到目标位置
        
        参数:
            target_x: 目标X坐标
            target_y: 目标Y坐标
            duration: 移动持续时间（秒）
        """
        if not self.mouse or not PYNPUT_AVAILABLE:
            logger.warning("pynput不可用，无法使用贝塞尔曲线移动")
            return
        
        # 获取当前鼠标位置作为起点
        if self.last_position is None:
            self.last_position = self.mouse.position
        
        start = self.last_position
        
        # 生成贝塞尔曲线点
        points = self.generate_bezier_points(start, (target_x, target_y))
        
        # 计算每个点之间的间隔时间
        interval = duration / len(points)
        
        # 沿曲线移动鼠标
        for point in points:
            self.mouse.position = point
            time.sleep(interval)
        
        self.last_position = (target_x, target_y)
    
    def random_bezier_move(self, screen_width: int = 1920, screen_height: int = 1080) -> None:
        """
        在屏幕范围内随机贝塞尔曲线移动
        
        参数:
            screen_width: 屏幕宽度
            screen_height: 屏幕高度
        """
        if not self.mouse:
            return
        
        # 随机目标位置
        margin = 100  # 边距
        target_x = random.randint(margin, screen_width - margin)
        target_y = random.randint(margin, screen_height - margin)
        
        # 随机持续时间（0.5-2秒）
        duration = random.uniform(0.5, 2.0)
        
        # 沿贝塞尔曲线移动
        self.move_along_bezier(target_x, target_y, duration)
    
    def move_to_element(self, element, duration: float = 1.0) -> None:
        """
        移动鼠标到元素中心
        
        参数:
            element: Selenium WebElement
            duration: 移动持续时间
        """
        if not self.mouse:
            return
        
        try:
            # 获取元素位置
            location = element.location
            size = element.size
            
            # 计算元素中心
            center_x = location['x'] + size['width'] // 2
            center_y = location['y'] + size['height'] // 2
            
            self.move_along_bezier(center_x, center_y, duration)
        except Exception as e:
            logger.warning(f"移动到元素失败: {e}")


# ==================== 滚动速度控制器 ====================
class ScrollController:
    """
    精确滚动速度控制器
    
    控制页面滚动速度在100-300像素/秒之间随机变化
    """
    
    def __init__(self):
        """初始化滚动控制器"""
        self.min_speed = 100  # 最小速度：100像素/秒
        self.max_speed = 300  # 最大速度：300像素/秒
        self.current_speed = self._random_speed()
    
    def _random_speed(self) -> float:
        """
        生成随机速度（像素/秒）
        
        速度分布：均匀分布，100-300像素/秒之间
        """
        return random.uniform(self.min_speed, self.max_speed)
    
    def calculate_scroll_distance(self, duration: float) -> int:
        """
        根据滚动持续时间计算滚动距离
        
        参数:
            duration: 滚动持续时间（秒）
            
        返回:
            滚动距离（像素）
        """
        distance = self.current_speed * duration
        
        # 滚动后随机改变速度（模拟真人操作的不均匀性）
        self.current_speed = self._random_speed()
        
        return int(distance)
    
    def smooth_scroll(
        self, 
        driver, 
        total_height: int,
        num_steps: int = 10
    ) -> None:
        """
        平滑滚动页面
        
        将页面分成多次滚动，每次滚动之间有短暂停顿
        
        参数:
            driver: Selenium WebDriver
            total_height: 页面总高度
            num_steps: 滚动次数
        """
        current_position = 0
        
        for step in range(num_steps):
            # 随机滚动持续时间（0.5-1.5秒）
            duration = random.uniform(0.5, 1.5)
            
            # 计算这次滚动的距离
            distance = self.calculate_scroll_distance(duration)
            
            # 计算新的滚动位置（不超过页面底部）
            new_position = min(current_position + distance, total_height - 800)
            
            # 执行滚动
            driver.execute_script(f"window.scrollTo(0, {new_position});")
            
            # 等待滚动完成
            time.sleep(duration)
            
            # 滚动后随机停留1-2秒（模拟阅读）
            time.sleep(random.uniform(1, 2))
            
            current_position = new_position


# ==================== 页面停留控制器 ====================
class PageStayController:
    """
    页面停留控制器
    
    控制页面停留时间在3-8秒之间随机
    """
    
    MIN_STAY = 3  # 最小停留时间（秒）
    MAX_STAY = 8  # 最大停留时间（秒）
    
    @classmethod
    def stay(cls) -> float:
        """
        执行随机停留
        
        停留时间在3-8秒之间均匀分布
        
        返回:
            实际停留时间（秒）
        """
        duration = random.uniform(cls.MIN_STAY, cls.MAX_STAY)
        time.sleep(duration)
        return duration
    
    @classmethod
    def smart_stay(cls, page_type: str = 'list') -> float:
        """
        智能停留时间
        
        根据页面类型调整停留时间
        
        参数:
            page_type: 页面类型 ('list', 'detail', 'search')
            
        返回:
            实际停留时间（秒）
        """
        durations = {
            'list': (2, 5),      # 列表页：2-5秒
            'detail': (5, 10),   # 详情页：5-10秒
            'search': (3, 6),    # 搜索页：3-6秒
        }
        
        min_d, max_d = durations.get(page_type, (cls.MIN_STAY, cls.MAX_STAY))
        duration = random.uniform(min_d, max_d)
        
        time.sleep(duration)
        return duration


# ==================== 请求限流器 ====================
class RateLimiter:
    """
    请求限流控制器
    
    使用滑动窗口算法控制单IP每5分钟请求不超过80次
    """
    
    def __init__(self, max_requests: int = 80, window_seconds: int = 300):
        """
        初始化限流器
        
        参数:
            max_requests: 时间窗口内最大请求数
            window_seconds: 时间窗口大小（秒）
        """
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.requests = deque()
        self.lock = Lock()
    
    def can_request(self) -> bool:
        """
        检查是否可以发起请求
        
        返回:
            True表示可以请求，False表示已达限流
        """
        with self.lock:
            now = time.time()
            
            # 移除超出时间窗口的请求记录
            while self.requests and self.requests[0] < now - self.window_seconds:
                self.requests.popleft()
            
            return len(self.requests) < self.max_requests
    
    def record_request(self) -> None:
        """记录一次请求"""
        with self.lock:
            self.requests.append(time.time())
    
    def wait_if_needed(self) -> float:
        """
        如果达到限流，等待直到可以请求
        
        返回:
            等待时长（秒）
        """
        with self.lock:
            now = time.time()
            
            # 清理超时记录
            while self.requests and self.requests[0] < now - self.window_seconds:
                self.requests.popleft()
            
            if len(self.requests) >= self.max_requests:
                oldest = self.requests[0]
                wait_time = self.window_seconds - (now - oldest) + 0.5
                
                logger.info(f"触发限流，等待 {wait_time:.1f} 秒")
                time.sleep(wait_time)
                
                return wait_time
            
            return 0.0
    
    def random_delay(self, min_delay: float = 1.0, max_delay: float = 8.0) -> float:
        """
        随机延迟
        
        请求间隔1-8秒随机
        
        参数:
            min_delay: 最小延迟（秒）
            max_delay: 最大延迟（秒）
            
        返回:
            实际延迟时间（秒）
        """
        delay = random.uniform(min_delay, max_delay)
        time.sleep(delay)
        return delay


# ==================== Cookie加密存储 ====================
class EncryptedCookieStore:
    """
    Cookie加密存储管理器
    
    功能：
    - AES-256-GCM加密存储
    - 每周自动更新检测
    - Cookie属性设置（domain、secure、sameSite）
    - 直接加载，不重复登录
    """
    
    def __init__(self, storage_dir: str = None):
        """
        初始化Cookie存储
        
        参数:
            storage_dir: 存储目录，默认~/.taobao_cookies_edge
        """
        if storage_dir is None:
            storage_dir = os.path.expanduser("~/.taobao_cookies_edge")
        
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        
        # 生成存储密钥
        self.encryption_key = self._generate_key()
        
        # SQLite数据库路径
        self.db_path = self.storage_dir / "cookies.db"
        
        # 初始化数据库
        self._init_db()
    
    def _generate_key(self) -> bytes:
        """
        生成加密密钥

        使用固定种子生成密钥，确保每次启动都能解密已存储的Cookie
        基于机器信息和周数生成32字节密钥，每周自动更新
        """
        machine_id = hashlib.md5(
            ("taobao_edge_spider_key_v1" + str(os.getcwd())).encode()
        ).hexdigest()

        # 添加周数（每年第几周），每周更新密钥
        key_material = machine_id + datetime.now().strftime("%Y%W")
        return hashlib.sha256(key_material.encode()).digest()[:32]
    
    def _init_db(self) -> None:
        """初始化SQLite数据库"""
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS cookies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform TEXT NOT NULL,
                cookie_name TEXT NOT NULL,
                cookie_value TEXT NOT NULL,
                domain TEXT,
                path TEXT,
                expires REAL,
                secure INTEGER DEFAULT 1,
                httpOnly INTEGER,
                sameSite TEXT DEFAULT 'Lax',
                created_at REAL NOT NULL,
                last_used REAL,
                use_count INTEGER DEFAULT 0,
                UNIQUE(platform, cookie_name)
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        
        conn.commit()
        conn.close()
    
    def save_cookies(self, platform: str, cookies: List[Dict]) -> bool:
        """
        保存Cookie
        
        参数:
            platform: 平台标识（如'taobao'）
            cookies: Cookie列表
            
        Cookie属性设置：
        - domain: .taobao.com（通配符域名）
        - secure: True（HTTPS only）
        - sameSite: Lax（默认Lax）
        """
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.cursor()
        
        try:
            now = time.time()
            
            for cookie in cookies:
                encrypted_value = self._encrypt(cookie.get('value', ''))
                
                cursor.execute("""
                    INSERT OR REPLACE INTO cookies 
                    (platform, cookie_name, cookie_value, domain, path, expires, 
                     secure, httpOnly, sameSite, created_at, last_used, use_count)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 
                            COALESCE((SELECT use_count FROM cookies 
                                      WHERE platform=? AND cookie_name=?), 0))
                """, (
                    platform,
                    cookie.get('name', ''),
                    encrypted_value,
                    cookie.get('domain', '.taobao.com'),
                    cookie.get('path', '/'),
                    cookie.get('expires'),
                    1,  # secure=True
                    1 if cookie.get('httpOnly') else 0,
                    'Lax',  # sameSite=Lax
                    now,
                    now,
                    platform,
                    cookie.get('name', '')
                ))
            
            # 更新保存时间
            cursor.execute("""
                INSERT OR REPLACE INTO metadata (key, value)
                VALUES ('last_save', ?)
            """, (str(now),))
            
            conn.commit()
            logger.info(f"保存了 {len(cookies)} 个Cookie")
            return True
            
        except Exception as e:
            logger.error(f"保存Cookie失败: {e}")
            conn.rollback()
            return False
        finally:
            conn.close()
    
    def load_cookies(self, platform: str) -> List[Dict]:
        """
        加载Cookie
        
        直接返回Cookie列表，设置正确的属性
        不执行登录操作
        
        参数:
            platform: 平台标识
            
        返回:
            Cookie列表
        """
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.cursor()
        
        cookies = []
        
        try:
            cursor.execute("""
                SELECT cookie_name, cookie_value, domain, path, expires, 
                       secure, httpOnly, sameSite
                FROM cookies
                WHERE platform = ?
                ORDER BY use_count DESC
            """, (platform,))
            
            rows = cursor.fetchall()
            
            for row in rows:
                name, encrypted_value, domain, path, expires, secure, httpOnly, sameSite = row
                decrypted_value = self._decrypt(encrypted_value)
                
                cookie = {
                    'name': name,
                    'value': decrypted_value,
                    'domain': domain or '.taobao.com',
                    'path': path or '/',
                    'expires': expires,
                    'secure': bool(secure),
                    'httpOnly': bool(httpOnly),
                    'sameSite': sameSite or 'Lax'
                }
                cookies.append(cookie)
            
            # 更新使用记录
            if cookies:
                now = time.time()
                cursor.execute("""
                    UPDATE cookies 
                    SET last_used = ?, use_count = use_count + 1
                    WHERE platform = ?
                """, (now, platform))
                conn.commit()
            
            logger.info(f"加载了 {len(cookies)} 个Cookie")
            
        except Exception as e:
            logger.error(f"加载Cookie失败: {e}")
        finally:
            conn.close()
        
        return cookies
    
    def _encrypt(self, plaintext: str) -> str:
        """AES-GCM加密Cookie值（使用cryptography库）"""
        if not plaintext:
            return ""

        if CRYPTO_AVAILABLE:
            iv = secrets.token_bytes(16)
            cipher = Cipher(algorithms.AES(self.encryption_key), modes.GCM(iv), backend=default_backend())
            encryptor = cipher.encryptor()
            ciphertext = encryptor.update(plaintext.encode('utf-8')) + encryptor.finalize()
            encrypted = iv + encryptor.tag + ciphertext
            return base64.b64encode(encrypted).decode('ascii')
        else:
            return base64.b64encode(plaintext.encode()).decode()

    def _decrypt(self, ciphertext: str) -> str:
        """AES-GCM解密Cookie值（使用cryptography库）"""
        if not ciphertext:
            return ""

        try:
            encrypted = base64.b64decode(ciphertext.encode('ascii'))

            if CRYPTO_AVAILABLE and len(encrypted) > 32:
                iv = encrypted[:16]
                tag = encrypted[16:32]
                ciphertext_data = encrypted[32:]

                cipher = Cipher(algorithms.AES(self.encryption_key), modes.GCM(iv, tag), backend=default_backend())
                decryptor = cipher.decryptor()
                plaintext = decryptor.update(ciphertext_data) + decryptor.finalize()
                return plaintext.decode('utf-8')
            else:
                return base64.b64decode(ciphertext).decode()
        except Exception as e:
            logger.error(f"解密失败: {e}")
            return ""
    
    def needs_update(self) -> bool:
        """检查是否需要更新Cookie（每周更新）"""
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.cursor()
        
        try:
            cursor.execute("SELECT value FROM metadata WHERE key = 'last_save'")
            row = cursor.fetchone()
            
            if not row:
                return True
            
            last_save = float(row[0])
            one_week_ago = time.time() - 7 * 24 * 60 * 60
            
            return last_save < one_week_ago
        finally:
            conn.close()


# ==================== Sign签名生成器 ====================
class TaobaoSignGenerator:
    """
    淘宝Sign签名生成器
    
    签名公式：
    sign = MD5(token + "&" + t + "&" + appKey + "&" + data)[:16]
    
    取MD5结果的前16位
    """
    
    APP_KEY = "12574478"
    
    def __init__(self, token: str = None):
        self.token = token
    
    def set_token_from_cookie(self, cookie_string: str) -> bool:
        """
        从Cookie字符串中提取token
        
        Cookie格式: _m_h5_tk=token_timestamp; ...
        """
        match = re.search(r'_m_h5_tk=([^;]+)', cookie_string)
        if match:
            m_h5_tk = match.group(1)
            parts = m_h5_tk.split('_')
            if len(parts) >= 1:
                self.token = parts[0]
                return True
        return False
    
    def generate_sign(self, data: Dict[str, Any], t: str = None) -> Tuple[str, str]:
        """
        生成签名
        
        参数:
            data: 请求参数字典
            t: 时间戳，如果为None则自动生成
            
        返回:
            (sign, timestamp) 签名前16位和时间戳
        """
        if not self.token:
            raise ValueError("Token未设置")
        
        # 毫秒级时间戳
        timestamp = t if t else str(int(time.time() * 1000))
        
        # 将参数按key排序并拼接
        sorted_params = sorted(data.items(), key=lambda x: x[0])
        data_str = '&'.join([f'{k}={v}' for k, v in sorted_params if v is not None])
        
        # 拼接签名字符串
        # 格式: token + "&" + t + "&" + appKey + "&" + data
        sign_str = f"{self.token}&{timestamp}&{self.APP_KEY}&{data_str}"
        
        # MD5加密
        sign = hashlib.md5(sign_str.encode('utf-8')).hexdigest()
        
        # 取前16位
        sign = sign[:16]
        
        return sign, timestamp


# ==================== WOFF字体解析器 ====================
class WOFFParser:
    """
    WOFF字体文件解析器
    
    解析淘宝动态加载的woff字体文件，建立Unicode码点到数字的映射
    """
    
    def __init__(self):
        self.font = None
        self.cmap = {}
        self.mapping = {}  # Unicode -> 数字
        self.reverse_mapping = {}  # 数字 -> Unicode
    
    def parse_from_url(self, font_url: str) -> bool:
        """
        从URL下载并解析字体文件
        
        参数:
            font_url: 字体文件URL
            
        返回:
            是否解析成功
        """
        if not FONTTOOLS_AVAILABLE:
            logger.error("fonttools未安装")
            return False
        
        try:
            import requests
            response = requests.get(font_url, timeout=10)
            if response.status_code != 200:
                return False
            
            self.font = TTFont(BytesIO(response.content))
            self.cmap = self.font.getBestCmap()
            
            # 建立映射
            self._build_mapping()
            
            return True
        except Exception as e:
            logger.error(f"解析字体失败: {e}")
            return False
    
    def parse_from_base64(self, base64_data: str) -> bool:
        """
        从base64编码解析字体
        """
        if not FONTTOOLS_AVAILABLE:
            return False
        
        try:
            if 'base64,' in base64_data:
                base64_data = base64_data.split('base64,')[1]
            
            font_data = base64.b64decode(base64_data)
            self.font = TTFont(BytesIO(font_data))
            self.cmap = self.font.getBestCmap()
            
            self._build_mapping()
            
            return True
        except Exception as e:
            logger.error(f"解析base64字体失败: {e}")
            return False
    
    def _build_mapping(self):
        """
        建立Unicode码点到数字的映射
        
        注意：
        - 字形名可能含数字，如uniE001, uniE002等
        - 需要解析字形名中的数字信息
        """
        if not self.cmap:
            return
        
        for unicode_val, glyph_name in self.cmap.items():
            if glyph_name is None:
                continue
            
            char = chr(unicode_val)
            
            # 方法1：解析字形名中的数字
            # 字形名格式：uniE001, uniE002等
            if glyph_name.startswith('uni') and len(glyph_name) == 7:
                try:
                    # 提取十六进制部分
                    hex_part = glyph_name[3:]  # 如 "E001"
                    
                    # 转换为十进制
                    hex_value = int(hex_part, 16)
                    
                    # 淘宝字体映射：将十六进制值映射到数字
                    # 这里需要根据实际映射规则调整
                    digit = str(hex_value % 10)
                    
                    self.mapping[char] = digit
                    self.reverse_mapping[digit] = char
                    
                except ValueError:
                    pass
            
            # 方法2：渲染字形进行OCR比对
            # （需要PIL支持，见下文）
    
    def decode_text(self, text: str) -> str:
        """
        解码被字体混淆的文本
        
        参数:
            text: 混淆后的文本
            
        返回:
            解码后的文本
        """
        if not self.mapping:
            return text
        
        result = []
        for char in text:
            decoded = self.mapping.get(char, char)
            result.append(decoded)
        
        return ''.join(result)
    
    def decode_price(self, price_text: str) -> Optional[float]:
        """
        解码价格文本
        
        参数:
            price_text: 混淆的价格文本
            
        返回:
            解码后的价格
        """
        decoded = self.decode_text(price_text)
        
        # 移除货币符号
        decoded = re.sub(r'[¥￥$€£]', '', decoded)
        
        # 提取数字
        try:
            numbers = re.findall(r'[\d.]+', decoded)
            if numbers:
                return float(numbers[0])
        except ValueError:
            pass
        
        return None


# ==================== Canvas指纹绕过 ====================
class CanvasFingerprintBypass:
    """
    Canvas指纹检测绕过
    
    通过JavaScript注入绕过Canvas指纹检测
    """
    
    @staticmethod
    def get_bypass_script() -> str:
        """
        获取绕过Canvas指纹的JavaScript代码
        
        功能：
        1. 修改Canvas.toDataURL()添加随机噪声
        2. 禁用WebGL
        3. 修改navigator.webdriver
        """
        return """
        (function() {
            'use strict';
            
            // 保存原始方法
            const originalToDataURL = HTMLCanvasElement.prototype.toDataURL;
            const originalGetContext = HTMLCanvasElement.prototype.getContext;
            
            // 添加随机噪声
            function addNoise(data) {
                const view = new DataView(data);
                for (let i = 0; i < view.byteLength; i += 4) {
                    const noise = Math.random() * 0.5 - 0.25;
                    view.setUint8(i, Math.max(0, Math.min(255, view.getUint8(i) + noise)));
                }
                return data;
            }
            
            // 拦截toDataURL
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
                        }
                        
                        const noisyBytes = addNoise(bytes.buffer);
                        const noisyBase64 = btoa(String.fromCharCode.apply(null, new Uint8Array(noisyBytes)));
                        
                        return result.split(',')[0] + ',' + noisyBase64;
                    } catch (e) {
                        return result;
                    }
                }
                return result;
            };
            
            // 禁用WebGL（随机决定）
            if (Math.random() > 0.5) {
                HTMLCanvasElement.prototype.getContext = function(type, attrs) {
                    if (type === 'webgl' || type === 'webgl2') {
                        return null;
                    }
                    return originalGetContext.apply(this, arguments);
                };
            }
            
            // 修改navigator.webdriver
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
            
            console.log('Canvas fingerprint bypass enabled');
        })();
        """
    
    @staticmethod
    def apply(driver):
        """应用到WebDriver"""
        try:
            script = CanvasFingerprintBypass.get_bypass_script()
            driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
                "source": script
            })
            logger.info("已应用Canvas指纹绕过")
        except Exception as e:
            logger.warning(f"应用Canvas指纹绕过失败: {e}")


# ==================== XHR拦截器 ====================
class XHRInterceptor:
    """
    XHR请求拦截器
    
    监听XHR请求，获取商品数据接口响应
    """
    
    @staticmethod
    def get_intercept_script() -> str:
        """
        获取XHR拦截JavaScript代码
        """
        return """
        (function() {
            'use strict';
            
            window.__interceptedXHR__ = [];
            
            const OriginalXMLHttpRequest = window.XMLHttpRequest;
            
            window.XMLHttpRequest = function() {
                const xhr = new OriginalXMLHttpRequest();
                
                xhr.addEventListener('readystatechange', function() {
                    if (xhr.readyState === 4) {
                        try {
                            window.__interceptedXHR__.push({
                                url: xhr.responseURL || xhr.__url__,
                                status: xhr.status,
                                response: xhr.responseText,
                                responseType: xhr.responseType
                            });
                        } catch (e) {}
                    }
                });
                
                return xhr;
            };
            
            window.XMLHttpRequest.prototype = OriginalXMLHttpRequest.prototype;
            
            console.log('XHR interceptor enabled');
        })();
        """
    
    @staticmethod
    def apply(driver):
        """应用到WebDriver"""
        try:
            script = XHRInterceptor.get_intercept_script()
            driver.execute_script(script)
            logger.info("已启用XHR拦截器")
        except Exception as e:
            logger.warning(f"启用XHR拦截器失败: {e}")


# ==================== AES响应解密器 ====================
class ResponseDecryptor:
    """
    响应体解密器
    
    解密淘宝API的AES加密响应
    """
    
    def __init__(self, login_key: str = None):
        """
        初始化解密器
        
        参数:
            login_key: 登录态派生的密钥
        """
        self.login_key = login_key or self._generate_default_key()
        self.iv = b'0102030405060708'  # 固定IV
        self.key = self._derive_key(self.login_key)
    
    def _generate_default_key(self) -> str:
        """生成默认密钥"""
        return hashlib.md5(b'taobao_default_key').hexdigest()
    
    def _derive_key(self, key_material: str) -> bytes:
        """
        从登录态派生密钥
        
        参数:
            key_material: 密钥原材料
            
        返回:
            32字节AES密钥
        """
        return hashlib.pbkdf2_hmac(
            'sha256',
            key_material.encode(),
            b'taobao_salt',
            100000,
            dklen=32
        )
    
    def decrypt(self, encrypted_data: str) -> Optional[Dict]:
        """
        解密响应数据
        
        流程：
        1. 字符替换反混淆
        2. Base64解码
        3. AES解密
        
        参数:
            encrypted_data: 加密的数据字符串
            
        返回:
            解密后的字典
        """
        if not encrypted_data:
            return None
        
        try:
            # Step 1: 字符替换反混淆
            deobfuscated = self._deobfuscate(encrypted_data)
            
            # Step 2: Base64解码
            decoded = base64.b64decode(deobfuscated)
            
            # Step 3: AES解密
            decrypted = self._aes_decrypt(decoded)
            
            # Step 4: JSON解析
            return json.loads(decrypted)
            
        except Exception as e:
            logger.error(f"解密失败: {e}")
            return None
    
    def _deobfuscate(self, data: str) -> str:
        """
        字符替换反混淆
        
        淘宝使用自定义字符集替换Base64字符
        """
        standard_base64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
        taobao_base64 = "XYZabcdWXYZ0123456789+/abcdefghijklmnoqrstuvwxyzABCDEFGHIJKLMNOPQRSTU"
        
        trans = str.maketrans(taobao_base64, standard_base64)
        return data.translate(trans)
    
    def _aes_decrypt(self, data: bytes) -> bytes:
        """
        AES-256-CBC解密（使用cryptography库）

        参数:
            data: 加密数据

        返回:
            解密后的数据
        """
        if not CRYPTO_AVAILABLE:
            logger.warning("cryptography未安装")
            return data

        try:
            cipher = Cipher(algorithms.AES(self.key), modes.CBC(self.iv), backend=default_backend())
            decryptor = cipher.decryptor()
            decrypted = decryptor.update(data) + decryptor.finalize()
            # PKCS7 unpad
            pad_len = decrypted[-1]
            if 1 <= pad_len <= 16:
                decrypted = decrypted[:-pad_len]
            return decrypted
        except Exception as e:
            logger.error(f"AES解密失败: {e}")
            return data


# ==================== fontload事件监听器 ====================
class FontLoadListener:
    """
    fontload事件监听器
    
    监听动态加载的woff字体文件
    """
    
    @staticmethod
    def get_listener_script() -> str:
        """
        获取字体加载监听JavaScript代码
        """
        return """
        (function() {
            'use strict';
            
            window.__loadedFonts__ = [];
            
            // 监听新增的style元素（可能包含@font-face）
            const observer = new MutationObserver(function(mutations) {
                mutations.forEach(function(mutation) {
                    mutation.addedNodes.forEach(function(node) {
                        if (node.nodeName === 'STYLE' && node.textContent) {
                            // 检查是否包含@font-face
                            if (node.textContent.includes('@font-face')) {
                                // 提取字体URL
                                const urlMatch = node.textContent.match(/url\\(['"]?([^'"\\)]+)['"]?\\)/);
                                if (urlMatch) {
                                    window.__loadedFonts__.push({
                                        url: urlMatch[1],
                                        timestamp: Date.now()
                                    });
                                }
                            }
                        }
                    });
                });
            });
            
            // 开始监听
            observer.observe(document.documentElement, {
                childList: true,
                subtree: true
            });
            
            // 拦截FontFace API
            if ('FontFace' in window) {
                const OriginalFontFace = window.FontFace;
                window.FontFace = function(family, source, descriptors) {
                    const fontFace = new OriginalFontFace(family, source, descriptors);
                    fontFace.loaded.then(function() {
                        window.__loadedFonts__.push({
                            family: family,
                            url: source,
                            timestamp: Date.now()
                        });
                    });
                    return fontFace;
                };
            }
            
            console.log('Font load listener enabled');
        })();
        """
    
    @staticmethod
    def apply(driver):
        """应用到WebDriver"""
        try:
            script = FontLoadListener.get_listener_script()
            driver.execute_script(script)
            logger.info("已启用字体加载监听器")
        except Exception as e:
            logger.warning(f"启用字体加载监听器失败: {e}")
    
    @staticmethod
    def get_loaded_fonts(driver) -> List[Dict]:
        """
        获取已加载的字体列表
        
        参数:
            driver: Selenium WebDriver
            
        返回:
            字体信息列表
        """
        try:
            fonts = driver.execute_script("return window.__loadedFonts__ || [];")
            return fonts
        except Exception as e:
            logger.error(f"获取加载字体失败: {e}")
            return []


# ==================== 导出 ====================
__all__ = [
    'EdgeUserAgentPool',
    'EdgeBrowserConfig',
    'BezierMouseTracker',
    'ScrollController',
    'PageStayController',
    'RateLimiter',
    'EncryptedCookieStore',
    'TaobaoSignGenerator',
    'WOFFParser',
    'CanvasFingerprintBypass',
    'XHRInterceptor',
    'ResponseDecryptor',
    'FontLoadListener',
]

