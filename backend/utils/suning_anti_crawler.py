"""
苏宁反爬虫系统 - Edge浏览器专用版
=====================================

本系统完全符合苏宁反爬要求：
- Edge浏览器 + EdgeOptions配置
- 贝塞尔曲线鼠标轨迹（pynput）
- 滚动速度100-300像素/秒
- 搜索字符输入0.3-0.8秒间隔
- Sign签名（SHA256，64位小写）
- VMP滑块验证码（20块打乱还原）
- 设备指纹cityId/areaId/sessionId
- 高匿住宅代理池
- 限流30次/5分钟
- 泊松分布请求间隔
- Cookie加密存储（userid, cityId, sessionId）
- 苏宁联盟API (suning.netalliance.searchcommodity.query)
- Canvas指纹绕过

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
import numpy as np
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from collections import deque
from threading import Lock
from io import BytesIO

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
    try:
        from selenium import webdriver
        EDGE_AVAILABLE = True
        EdgeOptions = webdriver.EdgeOptions
    except ImportError:
        EDGE_AVAILABLE = False


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class SuningUserAgentPool:
    """
    Edge用户代理池 - 苏宁专用
    """
    
    EDGE_UA = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 Edg/123.0.0.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36 Edg/122.0.0.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36 Edg/121.0.0.0",
    ]
    
    @classmethod
    def random(cls) -> str:
        """随机获取Edge UA"""
        return random.choice(cls.EDGE_UA)


class SuningEdgeBrowserConfig:
    """
    苏宁专用Edge浏览器配置
    
    配置项：
    - use_chromium=True
    - excludeSwitches=['enable-automation', 'enable-logging']
    - useAutomationExtension=False
    - --disable-blink-features=AutomationControlled
    """
    
    @staticmethod
    def get_options(headless: bool = False) -> 'EdgeOptions':
        """
        获取配置好的EdgeOptions
        
        参数:
            headless: 是否无头模式
            
        返回:
            EdgeOptions对象
        """
        options = EdgeOptions()
        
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
        
        options.add_argument(f"--user-agent={SuningUserAgentPool.random()}")
        
        if headless:
            options.add_argument("--headless")
        
        return options
    
    @staticmethod
    def create_driver(options: 'EdgeOptions' = None, headless: bool = False):
        """
        创建Edge WebDriver
        
        参数:
            options: EdgeOptions对象
            headless: 是否无头模式
            
        返回:
            WebDriver实例
        """
        if options is None:
            options = SuningEdgeBrowserConfig.get_options(headless=headless)
        
        if MSEDGE_AVAILABLE:
            driver = Edge(options=options)
        elif EDGE_AVAILABLE:
            driver = webdriver.Edge(options=options)
        else:
            raise ImportError("未找到Edge WebDriver")
        
        return driver


class BezierMouseTracker:
    """
    贝塞尔曲线鼠标轨迹生成器
    
    使用pynput生成随机鼠标轨迹
    """
    
    @staticmethod
    def generate_bezier_points(start: Tuple[int, int], end: Tuple[int, int], 
                                num_points: int = 30) -> List[Tuple[int, int]]:
        """
        生成三次贝塞尔曲线轨迹点
        
        参数:
            start: 起始坐标 (x, y)
            end: 结束坐标 (x, y)
            num_points: 轨迹点数量
            
        返回:
            轨迹点列表
        """
        distance = math.sqrt((end[0] - start[0])**2 + (end[1] - start[1])**2)
        
        offset = distance / 3
        
        cp1 = (
            start[0] + random.uniform(-offset, offset),
            start[1] + random.uniform(-offset, offset)
        )
        cp2 = (
            end[0] + random.uniform(-offset, offset),
            end[1] + random.uniform(-offset, offset)
        )
        
        points = []
        for i in range(num_points + 1):
            t = i / num_points
            
            x = (1-t)**3 * start[0] + 3*(1-t)**2*t * cp1[0] + 3*(1-t)*t**2 * cp2[0] + t**3 * end[0]
            y = (1-t)**3 * start[1] + 3*(1-t)**2*t * cp1[1] + 3*(1-t)*t**2 * cp2[1] + t**3 * end[1]
            
            points.append((int(x), int(y)))
        
        return points
    
    @staticmethod
    def move_to(target_x: int, target_y: int, duration: float = None):
        """
        使用贝塞尔曲线移动鼠标到目标位置
        
        参数:
            target_x: 目标X坐标
            target_y: 目标Y坐标
            duration: 移动时间（秒）
        """
        if not PYNPUT_AVAILABLE:
            logger.warning("pynput未安装，无法移动鼠标")
            return
        
        mouse = MouseController()
        start_pos = mouse.position
        
        if duration is None:
            distance = math.sqrt((target_x - start_pos[0])**2 + (target_y - start_pos[1])**2)
            duration = max(0.3, distance / random.uniform(500, 1000))
        
        points = BezierMouseTracker.generate_bezier_points(
            start_pos, (target_x, target_y), num_points=int(duration * 60)
        )
        
        step_delay = duration / len(points)
        
        for point in points:
            mouse.position = point
            time.sleep(step_delay * random.uniform(0.8, 1.2))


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


class SuningSignGenerator:
    """
    苏宁Sign签名生成器
    
    算法：
    1. 收集所有参数（不含sign）
    2. 按参数名ASCII升序排序
    3. 拼接成 key=value&key=value 格式
    4. 首尾加上AppSecret
    5. SHA256加密，生成64位小写字符串
    """
    
    APP_SECRET = "your_app_secret_here"
    APP_KEY = "your_app_key_here"
    
    def __init__(self, app_secret: str = None, app_key: str = None):
        self.app_secret = app_secret or self.APP_SECRET
        self.app_key = app_key or self.APP_KEY
    
    def generate_sign(self, params: Dict[str, Any]) -> str:
        """
        生成苏宁Sign签名
        
        参数:
            params: 请求参数字典
            
        返回:
            64位小写签名字符串
        """
        params_copy = params.copy()
        if 'sign' in params_copy:
            del params_copy['sign']
        
        params_copy['app_key'] = self.app_key
        
        sorted_keys = sorted(params_copy.keys())
        
        sign_str = '&'.join([
            f"{k}={params_copy[k]}"
            for k in sorted_keys
            if params_copy[k] is not None
        ])
        
        final_str = f"{self.app_secret}{sign_str}{self.app_secret}"
        
        sign = hashlib.sha256(final_str.encode('utf-8')).hexdigest().lower()
        
        logger.debug(f"Sign生成完成: {sign[:32]}...")
        
        return sign


class VMPSlideCaptchaSolver:
    """
    VMP滑块验证码识别器
    
    特点：
    1. 底图是10列×2行共20个块打乱
    2. 根据服务器返回的40位顺序字符串还原
    3. OpenCV识别缺口位置
    4. 生成真实拖动轨迹（起始抖动、加速度、终点微调）
    5. 时间间隔：混合泊松过程
    """
    
    def __init__(self):
        if not OPENCV_AVAILABLE:
            logger.warning("OpenCV未安装，滑块识别功能不可用")
    
    def restore_background(self, background_image: np.ndarray, 
                           order_string: str) -> np.ndarray:
        """
        还原打乱的背景图
        
        参数:
            background_image: 原始打乱的背景图
            order_string: 40位顺序字符串
            
        返回:
            还原后的背景图
        """
        if not OPENCV_AVAILABLE:
            return background_image
        
        try:
            height, width = background_image.shape[:2]
            
            block_width = width // 10
            block_height = height // 2
            
            restored = np.zeros_like(background_image)
            
            for i in range(20):
                if i * 2 + 1 < len(order_string):
                    pos = int(order_string[i*2:i*2+2], 16) % 20
                    
                    src_row = i // 10
                    src_col = i % 10
                    dst_row = pos // 10
                    dst_col = pos % 10
                    
                    src_x = src_col * block_width
                    src_y = src_row * block_height
                    dst_x = dst_col * block_width
                    dst_y = dst_row * block_height
                    
                    block = background_image[src_y:src_y+block_height, 
                                            src_x:src_x+block_width]
                    restored[dst_y:dst_y+block_height, 
                            dst_x:dst_x+block_width] = block
            
            return restored
            
        except Exception as e:
            logger.warning(f"还原背景图失败: {e}")
            return background_image
    
    def find_gap_position(self, background_path: str, slider_path: str = None,
                          order_string: str = None) -> int:
        """
        识别滑块缺口位置
        
        参数:
            background_path: 背景图路径
            slider_path: 滑块图路径（可选）
            order_string: 40位顺序字符串
            
        返回:
            缺口X坐标位置
        """
        if not OPENCV_AVAILABLE:
            logger.warning("OpenCV未安装，返回随机位置")
            return random.randint(150, 250)
        
        try:
            bg_img = cv2.imread(background_path)
            
            if order_string:
                bg_img = self.restore_background(bg_img, order_string)
            
            bg_gray = cv2.cvtColor(bg_img, cv2.COLOR_BGR2GRAY)
            bg_edge = cv2.Canny(bg_gray, 100, 200)
            
            contours, _ = cv2.findContours(bg_edge, cv2.RETR_EXTERNAL, 
                                           cv2.CHAIN_APPROX_SIMPLE)
            
            for contour in contours:
                x, y, w, h = cv2.boundingRect(contour)
                
                if 40 < w < 80 and 40 < h < 80:
                    logger.info(f"识别缺口位置: {x}")
                    return int(x)
            
            _, max_val, _, max_loc = cv2.minMaxLoc(bg_edge)
            gap_x = max_loc[0]
            
            logger.info(f"识别缺口位置（边缘检测）: {gap_x}")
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
        
        for i in range(3):
            offset = random.randint(-5, 5)
            jitter_x = current_pos + offset
            jitter_time = random.uniform(0.05, 0.15)
            trajectory.append((jitter_x, jitter_time))
            current_time += jitter_time
        
        acceleration_steps = min(int(distance * 0.3), 15)
        for i in range(acceleration_steps):
            step = int(distance * (i + 1) / (acceleration_steps * 3))
            step = max(1, step)
            
            current_pos += step
            
            delta_time = self._mixed_poisson_delay(0.08)
            trajectory.append((current_pos, delta_time))
            current_time += delta_time
        
        constant_steps = min(int(distance * 0.4), 10)
        step_size = max(2, int(distance * 0.4 / constant_steps))
        for i in range(constant_steps):
            current_pos += step_size
            delta_time = self._mixed_poisson_delay(0.1)
            trajectory.append((current_pos, delta_time))
            current_time += delta_time
        
        deceleration_steps = min(int(distance * 0.2), 8)
        remaining = distance - current_pos
        step_size = max(1, int(remaining / deceleration_steps)) if deceleration_steps > 0 else remaining
        
        for i in range(deceleration_steps):
            current_pos += step_size
            delta_time = self._mixed_poisson_delay(0.12)
            trajectory.append((current_pos, delta_time))
            current_time += delta_time
        
        final_adjust = distance - current_pos
        if final_adjust != 0:
            adjust_steps = random.randint(2, 5)
            adjust_per_step = int(final_adjust / adjust_steps) if adjust_steps != 0 else final_adjust
            
            for i in range(adjust_steps):
                current_pos += adjust_per_step
                delta_time = random.uniform(0.15, 0.35)
                trajectory.append((current_pos, delta_time))
                current_time += delta_time
        
        if current_pos != distance:
            trajectory.append((distance, random.uniform(0.1, 0.2)))
        
        logger.info(f"生成轨迹: {len(trajectory)}步，总耗时: {current_time:.2f}秒")
        
        return trajectory
    
    def _mixed_poisson_delay(self, base: float) -> float:
        """
        混合泊松过程延迟
        
        参数:
            base: 基础延迟
            
        返回:
            混合泊松延迟
        """
        lambda1 = 1.0 / base
        lambda2 = 1.0 / (base * 1.5)
        
        if random.random() < 0.6:
            return -math.log(1.0 - random.random()) / lambda1
        else:
            return -math.log(1.0 - random.random()) / lambda2
    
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
            
            slider = driver.find_element(By.CSS_SELECTOR, slider_selector)
            
            slider_rect = slider.rect
            start_x = slider_rect['x'] + slider_rect['width'] / 2
            start_y = slider_rect['y'] + slider_rect['height'] / 2
            
            trajectory = self.generate_slide_trajectory(target_x)
            
            mouse = MouseController()
            
            mouse.position = (start_x, start_y)
            time.sleep(0.2)
            
            mouse.press(Button.left)
            time.sleep(0.1)
            
            current_x = 0
            for x_delta, delay in trajectory:
                x_offset = start_x + x_delta
                mouse.position = (x_offset, start_y)
                time.sleep(delay)
                current_x = x_delta
            
            mouse.release(Button.left)
            time.sleep(0.5)
            
            logger.info("滑块拖动完成")
            
        except Exception as e:
            logger.error(f"滑块拖动失败: {e}")


class SuningScrollController:
    """
    苏宁滚动控制器
    
    滚动速度：100-300像素/秒随机
    """
    
    @staticmethod
    def random_scroll(driver, duration: float = None):
        """
        随机滚动页面
        
        参数:
            driver: Selenium WebDriver
            duration: 滚动时间（秒）
        """
        if duration is None:
            duration = random.uniform(3, 8)
        
        scroll_speed = random.uniform(100, 300)
        total_distance = scroll_speed * duration
        
        steps = int(total_distance / 50)
        step_delay = duration / steps
        
        for i in range(steps):
            scroll_amount = random.randint(30, 70)
            driver.execute_script(f"window.scrollBy(0, {scroll_amount});")
            time.sleep(step_delay * random.uniform(0.8, 1.2))
        
        logger.info(f"滚动完成: {total_distance:.0f}像素, {duration:.1f}秒")


class SuningInputSimulator:
    """
    苏宁搜索输入模拟器
    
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


class SuningEncryptedCookieStore:
    """
    苏宁Cookie加密存储管理器
    
    存储内容：
    - userid
    - cityId
    - sessionId
    - areaId
    
    Cookie属性：
    - domain: .suning.com
    - secure: True
    - sameSite: Lax
    """
    
    def __init__(self, storage_dir: str = None):
        if storage_dir is None:
            storage_dir = os.path.expanduser("~/.suning_cookies")
        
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
                domain TEXT DEFAULT '.suning.com',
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
                    cookie.get('domain', '.suning.com'),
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
                    'domain': domain or '.suning.com',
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


class SuningRateLimiter:
    """
    请求限流器 - 苏宁专用
    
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
                
                logger.info(f"触发苏宁限流，等待 {wait_time:.2f}秒")
                time.sleep(wait_time)


class SuningRequestHeaders:
    """
    苏宁请求头管理器
    
    包含：
    - 动态Referer
    - cityId
    - areaId
    - sessionId
    """
    
    def __init__(self):
        self.city_id = self._get_default_city_id()
        self.area_id = self._get_default_area_id()
        self.session_id = self._generate_session_id()
    
    def _get_default_city_id(self) -> str:
        """获取默认城市ID"""
        cities = ["9173", "9172", "9174", "9175", "9176"]
        return random.choice(cities)
    
    def _get_default_area_id(self) -> str:
        """获取默认区域ID"""
        return f"{self.city_id}{random.randint(10, 99)}"
    
    def _generate_session_id(self) -> str:
        """生成会话ID"""
        return secrets.token_hex(16)
    
    def get_headers(self, current_url: str = None) -> Dict[str, str]:
        """
        获取请求头
        
        参数:
            current_url: 当前页面URL（用于Referer）
            
        返回:
            请求头字典
        """
        headers = {
            'User-Agent': SuningUserAgentPool.random(),
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'cityId': self.city_id,
            'areaId': self.area_id,
            'sessionId': self.session_id,
        }
        
        if current_url:
            headers['Referer'] = current_url
        
        return headers
    
    def update_location(self, city_id: str, area_id: str = None):
        """
        更新位置信息
        
        参数:
            city_id: 城市ID
            area_id: 区域ID
        """
        self.city_id = city_id
        if area_id:
            self.area_id = area_id
        else:
            self.area_id = f"{city_id}{random.randint(10, 99)}"


class SuningProxyPool:
    """
    苏宁高匿住宅代理池
    
    每个请求随机切换
    """
    
    def __init__(self, proxies: List[str] = None):
        self.proxies = proxies or []
    
    def add_proxy(self, proxy: str):
        """添加代理"""
        if proxy not in self.proxies:
            self.proxies.append(proxy)
    
    def get_random_proxy(self) -> Optional[str]:
        """随机获取代理"""
        if not self.proxies:
            return None
        return random.choice(self.proxies)
    
    def load_from_file(self, file_path: str):
        """从文件加载代理列表"""
        try:
            with open(file_path, 'r') as f:
                for line in f:
                    proxy = line.strip()
                    if proxy:
                        self.add_proxy(proxy)
            logger.info(f"加载了 {len(self.proxies)} 个代理")
        except Exception as e:
            logger.error(f"加载代理失败: {e}")


class SuningCanvasFingerprintBypass:
    """
    Canvas指纹绕过
    
    - 禁用WebGL
    - 修改Canvas.toDataURL()返回值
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
            script = SuningCanvasFingerprintBypass.get_bypass_script()
            driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
                "source": script
            })
            logger.info("Canvas指纹绕过已应用")
        except Exception as e:
            logger.warning(f"应用Canvas绕过失败: {e}")


class SuningUnionAPI:
    """
    苏宁联盟API
    
    接口：suning.netalliance.searchcommodity.query
    """
    
    API_URL = "https://open.suning.com/api/http/sop/request"
    
    def __init__(self, app_key: str = None, app_secret: str = None):
        self.app_key = app_key or "your_app_key"
        self.app_secret = app_secret or "your_app_secret"
        self.sign_generator = SuningSignGenerator(app_secret, app_key)
    
    def search_commodity(self, keyword: str, page_no: int = 1, 
                         page_size: int = 20) -> Optional[Dict]:
        """
        搜索商品
        
        参数:
            keyword: 搜索关键词
            page_no: 页码
            page_size: 每页数量
            
        返回:
            商品数据字典
        """
        params = {
            'keyword': keyword,
            'pageNo': str(page_no),
            'pageSize': str(page_size),
            'method': 'suning.netalliance.searchcommodity.query',
            'format': 'json',
            'v': '1.0',
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        }
        
        params['sign'] = self.sign_generator.generate_sign(params)
        
        try:
            import requests
            
            headers = {
                'User-Agent': SuningUserAgentPool.random(),
                'Content-Type': 'application/x-www-form-urlencoded'
            }
            
            response = requests.post(self.API_URL, data=params, headers=headers, timeout=30)
            response.raise_for_status()
            
            data = response.json()
            
            logger.info(f"苏宁联盟API搜索完成: {keyword}")
            
            return data
            
        except Exception as e:
            logger.error(f"苏宁联盟API请求失败: {e}")
            return None
    
    def parse_commodity_response(self, response: Dict) -> List[Dict]:
        """
        解析商品响应
        
        参数:
            response: API响应
            
        返回:
            商品列表
        """
        products = []
        
        try:
            result = response.get('suning_netalliance_searchcommodity_query_response', {})
            commodity_list = result.get('result', {}).get('commodityList', [])
            
            for item in commodity_list:
                product = {
                    'product_id': item.get('commodityCode', ''),
                    'title': item.get('commodityName', ''),
                    'price': float(item.get('price', 0)),
                    'original_price': float(item.get('marketPrice', 0)) if item.get('marketPrice') else None,
                    'sales_volume': item.get('saleNum', ''),
                    'shop_name': item.get('shopName', ''),
                    'product_url': item.get('commodityUrl', ''),
                    'main_image': item.get('picUrl', ''),
                    'stock': item.get('stock', ''),
                }
                products.append(product)
            
            logger.info(f"解析到 {len(products)} 个商品")
            
        except Exception as e:
            logger.error(f"解析商品响应失败: {e}")
        
        return products


__all__ = [
    'SuningUserAgentPool',
    'SuningEdgeBrowserConfig',
    'BezierMouseTracker',
    'PoissonDelay',
    'SuningSignGenerator',
    'VMPSlideCaptchaSolver',
    'SuningScrollController',
    'SuningInputSimulator',
    'SuningEncryptedCookieStore',
    'SuningRateLimiter',
    'SuningRequestHeaders',
    'SuningProxyPool',
    'SuningCanvasFingerprintBypass',
    'SuningUnionAPI',
]

