"""京东采集相关的 Edge 浏览器与反爬辅助工具。"""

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
import numpy as np
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from collections import deque
from threading import Lock
from io import BytesIO

# 尝试导入依赖
try:
    from pynput.mouse import Controller as MouseController, Button
    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False

try:
    from Cryptodome.Cipher import AES
    from Cryptodome.Util.Padding import unpad
    PYCRYPTODOME_AVAILABLE = True
except ImportError:
    PYCRYPTODOME_AVAILABLE = False

try:
    import cv2
    OPENCV_AVAILABLE = True
except ImportError:
    OPENCV_AVAILABLE = False

try:
    from msedge.selenium_tools import Edge, EdgeOptions
    MSEDGE_AVAILABLE = True
except ImportError:
    MSEDGE_AVAILABLE = False
    try:
        from selenium import webdriver
        from selenium.webdriver.edge.options import Options as EdgeOptions
        EDGE_AVAILABLE = True
    except ImportError:
        EDGE_AVAILABLE = False
        options = EdgeOptions()
        if hasattr(options, "use_chromium"):
            options.use_chromium = True

# 日志配置
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ==================== Edge用户代理池 ====================
class JDUserAgentPool:
    """
    Edge用户代理池 - 京东专用
    """
    
    EDGE_UA = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 Edg/123.0.0.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36 Edg/122.0.0.0",
    ]
    
    @classmethod
    def random(cls) -> str:
        """随机获取Edge UA"""
        return random.choice(cls.EDGE_UA)


# ==================== Edge浏览器配置 ====================
class JDEdgeBrowserConfig:
    """
    京东专用Edge浏览器配置
    """
    
    @staticmethod
    def get_options(headless: bool = False) -> 'EdgeOptions':
        """
        获取配置好的EdgeOptions
        
        包含所有反爬配置
        """
        options = EdgeOptions()
        if hasattr(options, "use_chromium"):
            options.use_chromium = True
        
        options.add_experimental_option("excludeSwitches", [
            "enable-automation",
            "enable-logging"
        ])
        
        options.add_experimental_option("useAutomationExtension", False)
        
        options.add_argument("--disable-blink-features=AutomationControlled")
        
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        
        width = random.randint(1280, 1920)
        height = random.randint(720, 1080)
        options.add_argument(f"--window-size={width},{height}")
        
        options.add_argument("--lang=zh-CN")
        
        options.add_argument(f"--user-agent={JDUserAgentPool.random()}")
        
        if headless:
            options.add_argument("--headless")
        
        return options


# ==================== 泊松分布请求间隔 ====================
class PoissonDelay:
    """
    泊松分布请求间隔
    
    平均2秒的泊松间隔
    """
    
    @staticmethod
    def next_delay(lmbda: float = 2.0) -> float:
        """
        生成下一个延迟时间
        
        参数:
            lmbda: 平均延迟（秒）
            
        返回:
            延迟时间
        """
        return -math.log(1.0 - random.random()) / (1.0 / lmbda)
    
    @staticmethod
    def next_interval() -> float:
        """
        生成下一个请求间隔
        
        返回:
            延迟时间（秒）
        """
        delay = PoissonDelay.next_delay(2.0)
        return max(0.5, min(10.0, delay))


# ==================== 京东Sign签名生成 ====================
class JDSignGenerator:
    """
    京东Sign签名生成器
    
    算法：
    1. 收集所有参数（不含sign）
    2. 按参数名ASCII升序排序
    3. 拼接成 key=value&key=value 格式
    4. 首尾加上appSecret
    5. MD5加密，转大写
    """
    
    # 京东appSecret（需从京东联盟开放平台获取）
    APP_SECRET = "your_app_secret_here"
    APP_KEY = "your_app_key_here"
    
    def __init__(self, app_secret: str = None, app_key: str = None):
        self.app_secret = app_secret or self.APP_SECRET
        self.app_key = app_key or self.APP_KEY
    
    def generate_sign(self, params: Dict[str, Any]) -> str:
        """
        生成京东Sign签名
        
        参数:
            params: 请求参数字典
            
        返回:
            签名字符串
        """
        # 复制参数，排除sign
        params_copy = params.copy()
        if 'sign' in params_copy:
            del params_copy['sign']
        
        # 添加app_key
        params_copy['app_key'] = self.app_key
        
        # 1. 按参数名ASCII升序排序
        sorted_keys = sorted(params_copy.keys())
        
        # 2. 拼接成 key=value&key=value 格式
        sign_str = '&'.join([
            f"{k}={params_copy[k]}"
            for k in sorted_keys
            if params_copy[k] is not None
        ])
        
        # 3. 首尾加上appSecret
        final_str = f"{self.app_secret}{sign_str}{self.app_secret}"
        
        # 4. MD5加密，转大写
        sign = hashlib.md5(final_str.encode('utf-8')).hexdigest().upper()
        
        logger.debug(f"Sign生成完成: {sign[:16]}...")
        
        return sign


# ==================== h5st参数生成器 ====================
class H5stGenerator:
    """
    h5st参数生成器
    
    模拟浏览器环境，生成京东h5st参数
    """
    
    def __init__(self):
        """初始化h5st生成器"""
        self.fp = self._generate_fp()
        self.eid = self._generate_eid()
    
    def _generate_fp(self) -> str:
        """
        生成设备指纹fp
        
        返回:
            fp字符串
        """
        # 基于系统信息生成设备指纹
        fp_data = [
            str(os.name),
            str(sys.platform),
            str(random.randint(100000, 999999)),
            str(int(time.time())),
            secrets.token_hex(8)
        ]
        return hashlib.md5(''.join(fp_data).encode()).hexdigest()
    
    def _generate_eid(self) -> str:
        """
        生成设备标识eid
        
        返回:
            eid字符串
        """
        eid_data = [
            str(random.randint(1000000, 9999999)),
            ''.join(random.choices('ABCDEFGHIJKLMNOPQRSTUVWXYZ', k=5)),
            str(random.randint(1000, 9999))
        ]
        return hashlib.md5(''.join(eid_data).encode()).hexdigest()
    
    def get_browser_env(self) -> Dict[str, Any]:
        """
        获取模拟的浏览器环境
        
        返回:
            浏览器环境字典
        """
        return {
            'window': {
                'screen': {
                    'width': random.randint(1280, 1920),
                    'height': random.randint(720, 1080),
                    'colorDepth': 24,
                    'pixelDepth': 24
                },
                'navigator': {
                    'userAgent': JDUserAgentPool.random(),
                    'language': 'zh-CN',
                    'platform': 'Win32'
                }
            }
        }
    
    def get_salt(self, driver) -> Optional[str]:
        """
        从京东JS获取实时盐值
        
        参数:
            driver: Selenium WebDriver
            
        返回:
            盐值字符串
        """
        try:
            # 尝试从页面中获取盐值
            salt = driver.execute_script("""
                if (window.__JDSALT) return window.__JDSALT;
                var scripts = document.querySelectorAll('script');
                for (var i = 0; i < scripts.length; i++) {
                    var text = scripts[i].text;
                    if (text.indexOf('salt') !== -1) {
                        var match = text.match(/['"]([^'"]*salt[^'"]*)['"]/);
                        if (match) return match[1];
                    }
                }
                return null;
            """)
            
            if salt:
                logger.info(f"获取到盐值: {salt[:20]}...")
                return str(salt)
            
            return None
            
        except Exception as e:
            logger.warning(f"获取盐值失败: {e}")
            return None
    
    def generate_h5st(self, driver, app_id: str = None, timestamp: str = None) -> str:
        """
        生成h5st参数
        
        格式: 分号拼接的多段字符串
        
        参数:
            driver: Selenium WebDriver
            app_id: appId
            timestamp: 时间戳
            
        返回:
            h5st参数字符串
        """
        if timestamp is None:
            timestamp = str(int(time.time() * 1000))
        
        if app_id is None:
            app_id = "c8e1c39328a43a93"
        
        # 获取盐值
        salt = self.get_salt(driver) or "default_salt"
        
        # 生成各段
        segments = [
            "1.0",                # 版本
            app_id,               # appId
            timestamp,            # 时间戳
            self.fp,              # 设备指纹fp
            "chrome",             # 浏览器类型
            "124.0.0.0",         # 浏览器版本
            "Windows",           # 操作系统
            salt,                # 盐值
            self.eid             # eid
        ]
        
        h5st = ';'.join(segments)
        
        logger.info(f"生成h5st: {h5st[:50]}...")
        
        return h5st


# ==================== OpenCV滑块识别器 ====================
class SlideCaptchaSolver:
    """
    滑块验证码识别与拖动
    
    功能：
    1. OpenCV识别缺口位置
    2. 生成真实拖动轨迹（起始抖动、加速度、终点微调）
    3. 时间间隔：混合泊松过程
    """
    
    def __init__(self):
        if not OPENCV_AVAILABLE:
            logger.warning("OpenCV未安装，滑块识别功能不可用")
    
    def find_gap_position(self, background_path: str, slider_path: str) -> int:
        """
        使用OpenCV识别滑块缺口位置
        
        参数:
            background_path: 背景图路径
            slider_path: 滑块图路径
            
        返回:
            缺口X坐标位置
        """
        if not OPENCV_AVAILABLE:
            logger.warning("OpenCV未安装，返回随机位置")
            return random.randint(150, 250)
        
        try:
            # 读取图片
            bg_img = cv2.imread(background_path)
            slider_img = cv2.imread(slider_path)
            
            # 转换为灰度图
            bg_gray = cv2.cvtColor(bg_img, cv2.COLOR_BGR2GRAY)
            slider_gray = cv2.cvtColor(slider_img, cv2.COLOR_BGR2GRAY)
            
            # 边缘检测
            bg_edge = cv2.Canny(bg_gray, 100, 200)
            slider_edge = cv2.Canny(slider_gray, 100, 200)
            
            # 模板匹配
            result = cv2.matchTemplate(bg_edge, slider_edge, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(result)
            
            # 获取缺口位置
            gap_x = max_loc[0]
            
            logger.info(f"识别缺口位置: {gap_x}")
            
            return int(gap_x)
            
        except Exception as e:
            logger.warning(f"缺口识别失败: {e}，使用随机位置")
            return random.randint(150, 250)
    
    def generate_slide_trajectory(self, distance: int) -> List[Tuple[int, float]]:
        """
        生成滑块拖动轨迹
        
        特性：
        1. 起始抖动
        2. 加速度变化
        3. 终点微调
        4. 时间间隔：混合泊松过程
        
        参数:
            distance: 拖动距离（像素）
            
        返回:
            轨迹列表 [(x, time), ...]
        """
        trajectory = []
        
        current_pos = 0
        current_time = 0.0
        
        # 1. 起始抖动（前5步）
        for i in range(3):
            offset = random.randint(-5, 5)
            jitter_x = current_pos + offset
            jitter_time = random.uniform(0.05, 0.15)
            trajectory.append((jitter_x, jitter_time))
            current_time += jitter_time
        
        # 2. 加速阶段
        acceleration_steps = min(int(distance * 0.3), 15)
        for i in range(acceleration_steps):
            # 加速度递增
            step = int(distance * (i + 1) / (acceleration_steps * 3))
            step = max(1, step)
            
            current_pos += step
            
            # 泊松过程时间间隔
            delta_time = PoissonDelay.next_delay(0.08)
            trajectory.append((current_pos, delta_time))
            current_time += delta_time
        
        # 3. 匀速阶段
        constant_steps = min(int(distance * 0.4), 10)
        step_size = max(2, int(distance * 0.4 / constant_steps))
        for i in range(constant_steps):
            current_pos += step_size
            delta_time = PoissonDelay.next_delay(0.1)
            trajectory.append((current_pos, delta_time))
            current_time += delta_time
        
        # 4. 减速阶段
        deceleration_steps = min(int(distance * 0.2), 8)
        remaining = distance - current_pos
        step_size = max(1, int(remaining / deceleration_steps)) if deceleration_steps > 0 else remaining
        
        for i in range(deceleration_steps):
            current_pos += step_size
            delta_time = PoissonDelay.next_delay(0.12)
            trajectory.append((current_pos, delta_time))
            current_time += delta_time
        
        # 5. 终点微调
        final_adjust = distance - current_pos
        if final_adjust != 0:
            # 模拟犹豫和校准
            adjust_steps = random.randint(2, 5)
            adjust_per_step = int(final_adjust / adjust_steps) if adjust_steps != 0 else final_adjust
            
            for i in range(adjust_steps):
                current_pos += adjust_per_step
                # 犹豫时间
                delta_time = random.uniform(0.15, 0.35)
                trajectory.append((current_pos, delta_time))
                current_time += delta_time
        
        # 确保到达目标位置
        if current_pos != distance:
            trajectory.append((distance, random.uniform(0.1, 0.2)))
        
        logger.info(f"生成轨迹: {len(trajectory)}步，总耗时: {current_time:.2f}秒")
        
        return trajectory
    
    def slide_to_position(self, driver, slider_selector: str, target_x: int):
        """
        拖动滑块到指定位置
        
        参数:
            driver: Selenium WebDriver
            slider_selector: 滑块选择器
            target_x: 目标X坐标
        """
        if not PYNPUT_AVAILABLE:
            logger.warning("pynput未安装，无法拖动滑块")
            return
        
        try:
            from selenium.webdriver import ActionChains
            from selenium.webdriver.common.by import By
            
            # 找到滑块元素
            slider = driver.find_element(By.CSS_SELECTOR, slider_selector)
            
            # 获取滑块起始位置
            slider_rect = slider.rect
            start_x = slider_rect['x'] + slider_rect['width'] / 2
            start_y = slider_rect['y'] + slider_rect['height'] / 2
            
            # 生成轨迹
            trajectory = self.generate_slide_trajectory(target_x)
            
            # 实例化鼠标控制器
            mouse = MouseController()
            
            # 移动到滑块位置
            mouse.position = (start_x, start_y)
            time.sleep(0.2)
            
            # 按下鼠标
            mouse.press(Button.left)
            time.sleep(0.1)
            
            # 按轨迹拖动
            current_x = 0
            for x_delta, delay in trajectory:
                x_offset = start_x + x_delta
                mouse.position = (x_offset, start_y)
                time.sleep(delay)
                current_x = x_delta
            
            # 松开鼠标
            mouse.release(Button.left)
            time.sleep(0.5)
            
            logger.info("滑块拖动完成")
            
        except Exception as e:
            logger.error(f"滑块拖动失败: {e}")


# ==================== 京东Cookie加密存储 ====================
class JDEncryptedCookieStore:
    """
    京东Cookie加密存储管理器
    
    存储内容：
    - pt_key
    - pt_pin
    - eid
    - fp
    
    Cookie属性：
    - domain: .jd.com
    - secure: True
    - sameSite: Lax
    """
    
    def __init__(self, storage_dir: str = None):
        if storage_dir is None:
            storage_dir = os.path.expanduser("~/.jd_cookies")
        
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        
        self.encryption_key = self._generate_key()
        
        self.db_path = self.storage_dir / "cookies.db"
        self._init_db()
    
    def _generate_key(self) -> bytes:
        """生成加密密钥"""
        machine_id = hashlib.md5(
            (secrets.token_hex(16) + str(os.getcwd())).encode()
        ).hexdigest()
        
        key_material = machine_id + datetime.now().strftime("%Y%W")
        return hashlib.sha256(key_material.encode()).digest()[:32]
    
    def _init_db(self):
        """初始化数据库"""
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.cursor()
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS cookies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cookie_name TEXT NOT NULL,
                cookie_value TEXT NOT NULL,
                domain TEXT DEFAULT '.jd.com',
                path TEXT DEFAULT '/',
                expires REAL,
                secure INTEGER DEFAULT 1,
                httpOnly INTEGER,
                sameSite TEXT DEFAULT 'Lax',
                created_at REAL NOT NULL,
                last_used REAL,
                use_count INTEGER DEFAULT 0,
                UNIQUE(cookie_name)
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
    
    def save_cookies(self, cookies: List[Dict]) -> bool:
        """保存Cookie"""
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.cursor()
        
        try:
            now = time.time()
            
            for cookie in cookies:
                encrypted_value = self._encrypt(cookie.get('value', ''))
                
                cursor.execute("""
                    INSERT OR REPLACE INTO cookies 
                    (cookie_name, cookie_value, domain, path, expires, 
                     secure, httpOnly, sameSite, created_at, last_used, use_count)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 
                     COALESCE((SELECT use_count FROM cookies WHERE cookie_name=?), 0))
                """, (
                    cookie.get('name', ''),
                    encrypted_value,
                    cookie.get('domain', '.jd.com'),
                    cookie.get('path', '/'),
                    cookie.get('expires'),
                    1 if cookie.get('secure', True) else 1,
                    1 if cookie.get('httpOnly') else 0,
                    cookie.get('sameSite', 'Lax'),
                    now,
                    now,
                    cookie.get('name', '')
                ))
            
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
    
    def load_cookies(self) -> List[Dict]:
        """加载Cookie"""
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.cursor()
        
        cookies = []
        
        try:
            cursor.execute("""
                SELECT cookie_name, cookie_value, domain, path, expires, 
                       secure, httpOnly, sameSite
                FROM cookies
                ORDER BY use_count DESC
            """)
            
            rows = cursor.fetchall()
            
            for row in rows:
                name, encrypted_value, domain, path, expires, secure, httpOnly, sameSite = row
                decrypted_value = self._decrypt(encrypted_value)
                
                cookie = {
                    'name': name,
                    'value': decrypted_value,
                    'domain': domain or '.jd.com',
                    'path': path or '/',
                    'expires': expires,
                    'secure': bool(secure),
                    'httpOnly': bool(httpOnly),
                    'sameSite': sameSite or 'Lax'
                }
                cookies.append(cookie)
            
            if cookies:
                now = time.time()
                cursor.execute("""
                    UPDATE cookies 
                    SET last_used = ?, use_count = use_count + 1
                """, (now,))
                conn.commit()
            
            logger.info(f"加载了 {len(cookies)} 个Cookie")
            
        except Exception as e:
            logger.error(f"加载Cookie失败: {e}")
        finally:
            conn.close()
        
        return cookies
    
    def _encrypt(self, plaintext: str) -> str:
        """加密Cookie值"""
        if not plaintext:
            return ""
        
        if PYCRYPTODOME_AVAILABLE:
            iv = secrets.token_bytes(16)
            cipher = AES.new(self.encryption_key, AES.MODE_GCM, iv)
            ciphertext, tag = cipher.encrypt_and_digest(plaintext.encode('utf-8'))
            encrypted = iv + tag + ciphertext
            return base64.b64encode(encrypted).decode('ascii')
        else:
            return base64.b64encode(plaintext.encode()).decode()
    
    def _decrypt(self, ciphertext: str) -> str:
        """解密Cookie值"""
        if not ciphertext:
            return ""
        
        try:
            encrypted = base64.b64decode(ciphertext.encode('ascii'))
            
            if PYCRYPTODOME_AVAILABLE and len(encrypted) > 32:
                iv = encrypted[:16]
                tag = encrypted[16:32]
                ciphertext_data = encrypted[32:]
                
                cipher = AES.new(self.encryption_key, AES.MODE_GCM, iv)
                plaintext = cipher.decrypt_and_verify(ciphertext_data, tag)
                return plaintext.decode('utf-8')
            else:
                return base64.b64decode(ciphertext).decode()
                
        except Exception as e:
            logger.error(f"解密失败: {e}")
            return ""
    
    def needs_update(self) -> bool:
        """检查是否需要更新Cookie（每周）"""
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


# ==================== 京东限流器 ====================
class JDRateLimiter:
    """
    请求限流器 - 京东专用
    
    单IP每5分钟不超过30次
    """
    
    def __init__(self, max_requests: int = 30, window_seconds: int = 300):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.requests = deque()
        self.lock = Lock()
    
    def can_request(self) -> bool:
        """检查是否可以请求"""
        with self.lock:
            now = time.time()
            
            while self.requests and self.requests[0] < now - self.window_seconds:
                self.requests.popleft()
            
            return len(self.requests) < self.max_requests
    
    def record_request(self):
        """记录请求"""
        with self.lock:
            self.requests.append(time.time())
    
    def wait_if_needed(self):
        """等待直到可以请求"""
        with self.lock:
            now = time.time()
            
            while self.requests and self.requests[0] < now - self.window_seconds:
                self.requests.popleft()
            
            if len(self.requests) >= self.max_requests:
                oldest = self.requests[0]
                wait_time = self.window_seconds - (now - oldest) + 0.5
                
                logger.info(f"触发京东限流，等待 {wait_time:.2f}秒")
                time.sleep(wait_time)


# ==================== 京东搜索输入模拟 ====================
class JDInputSimulator:
    """
    京东搜索输入模拟器
    
    每个字符间隔0.3-0.8秒
    """
    
    @staticmethod
    def type_with_delay(driver, selector: str, text: str):
        """
        带延迟输入文字
        
        参数:
            driver: Selenium WebDriver
            selector: 输入框选择器
            text: 输入文字
        """
        try:
            from selenium.webdriver.common.by import By
            from selenium.webdriver.common.keys import Keys
            
            input_box = driver.find_element(By.CSS_SELECTOR, selector)
            input_box.click()
            time.sleep(0.3)
            
            for char in text:
                input_box.send_keys(char)
                delay = random.uniform(0.3, 0.8)
                time.sleep(delay)
            
            time.sleep(0.5)
            input_box.send_keys(Keys.ENTER)
            
            logger.info(f"搜索输入完成: {text}")
            
        except Exception as e:
            logger.error(f"输入模拟失败: {e}")


# ==================== Canvas指纹绕过 ====================
class JDCanvasFingerprintBypass:
    """
    Canvas指纹绕过
    """
    
    @staticmethod
    def get_bypass_script() -> str:
        """获取绕过脚本"""
        return """
        (function() {
            'use strict';
            
            const originalToDataURL = HTMLCanvasElement.prototype.toDataURL;
            const originalGetContext = HTMLCanvasElement.prototype.getContext;
            
            function addNoise(data) {
                const view = new DataView(data);
                for (let i = 0; i < view.byteLength; i += 4) {
                    const noise = Math.random() * 0.5 - 0.25;
                    view.setUint8(i, Math.max(0, Math.min(255, view.getUint8(i) + noise)));
                }
                return data;
            }
            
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
            
            if (Math.random() > 0.5) {
                HTMLCanvasElement.prototype.getContext = function(type, attrs) {
                    if (type === 'webgl' || type === 'webgl2') {
                        return null;
                    }
                    return originalGetContext.apply(this, arguments);
                };
            }
            
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
        })();
        """
    
    @staticmethod
    def apply(driver):
        """应用绕过"""
        try:
            script = JDCanvasFingerprintBypass.get_bypass_script()
            driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
                "source": script
            })
            logger.info("Canvas指纹绕过已应用")
        except Exception as e:
            logger.warning(f"应用Canvas绕过失败: {e}")


# ==================== 导出 ====================
__all__ = [
    'JDUserAgentPool',
    'JDEdgeBrowserConfig',
    'PoissonDelay',
    'JDSignGenerator',
    'H5stGenerator',
    'SlideCaptchaSolver',
    'JDEncryptedCookieStore',
    'JDRateLimiter',
    'JDInputSimulator',
    'JDCanvasFingerprintBypass'
]

