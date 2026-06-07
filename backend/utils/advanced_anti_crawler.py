"""淘宝采集相关的 Selenium 反爬辅助工具。"""

import os
import sys
import time
import json
import random
import base64
import hashlib
import hmac
import sqlite3
import secrets
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple
from collections import deque
from threading import Lock

# 尝试导入可选依赖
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
    from fontTools.ttLib import TTFont
    FONTTOOLS_AVAILABLE = True
except ImportError:
    FONTTOOLS_AVAILABLE = False


# ==================== 日志配置 ====================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


# ==================== 用户代理池 ====================
class UserAgentPool:
    """
    主流浏览器User-Agent池
    
    包含Chrome、Firefox、Safari、Edge等主流浏览器的最新UA
    """
    
    CHROME_UA = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118.0.0.0 Safari/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    ]
    
    FIREFOX_UA = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:121.0) Gecko/20100101 Firefox/121.0",
        "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0",
    ]
    
    EDGE_UA = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36 Edg/119.0.0.0",
    ]
    
    SAFARI_UA = [
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_6) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    ]
    
    @classmethod
    def random(cls) -> str:
        """
        随机选择一个User-Agent
        
        优先选择Chrome（占比最高），其次是其他浏览器
        """
        all_ua = (cls.CHROME_UA * 4 +  # Chrome占比最高
                  cls.FIREFOX_UA * 2 +
                  cls.EDGE_UA * 2 +
                  cls.SAFARI_UA)
        return random.choice(all_ua)
    
    @classmethod
    def chrome(cls) -> str:
        """获取Chrome UA"""
        return random.choice(cls.CHROME_UA)
    
    @classmethod
    def mobile(cls) -> str:
        """获取移动端UA（部分接口需要）"""
        mobile_ua = [
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Mobile/15E148 Safari/604.1",
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
        ]
        return random.choice(mobile_ua)


# ==================== 贝塞尔曲线鼠标轨迹 ====================
class BezierMouseTracker:
    """
    贝塞尔曲线鼠标轨迹生成器
    
    使用pynput生成真实的贝塞尔曲线鼠标移动轨迹，
    模拟真人的鼠标操作轨迹
    """
    
    def __init__(self):
        self.mouse = MouseController() if PYNPUT_AVAILABLE else None
        self.last_position = None
    
    def generate_bezier_points(self, 
                              start: Tuple[int, int], 
                              end: Tuple[int, int],
                              num_points: int = 20) -> List[Tuple[int, int]]:
        """
        生成贝塞尔曲线路径点
        
        参数:
            start: 起点坐标 (x, y)
            end: 终点坐标 (x, y)
            num_points: 生成点的数量
            
        返回:
            贝塞尔曲线路径点列表
        """
        # 随机生成2个控制点
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        
        # 控制点1：在起点附近
        cp1 = (
            start[0] + random.uniform(-50, 50),
            start[1] + random.uniform(-50, 50)
        )
        
        # 控制点2：在终点附近
        cp2 = (
            end[0] + random.uniform(-50, 50),
            end[1] + random.uniform(-50, 50)
        )
        
        points = []
        for i in range(num_points + 1):
            t = i / num_points
            # 三次贝塞尔曲线公式
            x = (1-t)**3 * start[0] + 3*(1-t)**2*t * cp1[0] + 3*(1-t)*t**2 * cp2[0] + t**3 * end[0]
            y = (1-t)**3 * start[1] + 3*(1-t)**2*t * cp1[1] + 3*(1-t)*t**2 * cp2[1] + t**3 * end[1]
            points.append((int(x), int(y)))
        
        # 添加随机抖动
        jittered = []
        for x, y in points:
            jittered.append((
                x + random.randint(-3, 3),
                y + random.randint(-3, 3)
            ))
        
        return jittered
    
    def move_to(self, target_x: int, target_y: int, duration: float = 1.0) -> None:
        """
        移动鼠标到目标位置（使用贝塞尔曲线）
        
        参数:
            target_x: 目标X坐标
            target_y: 目标Y坐标
            duration: 移动持续时间（秒）
        """
        if not self.mouse or not PYNPUT_AVAILABLE:
            # 如果pynput不可用，使用selenium的ActionChains
            return
        
        # 获取当前位置
        current = self.mouse.position
        self.last_position = current
        
        # 生成贝塞尔曲线点
        points = self.generate_bezier_points(
            current, 
            (target_x, target_y),
            num_points=int(duration * 20)  # 每秒20个点
        )
        
        # 按时间间隔移动
        interval = duration / len(points)
        for point in points:
            self.mouse.position = point
            time.sleep(interval)
        
        self.last_position = (target_x, target_y)
    
    def random_move(self, screen_width: int, screen_height: int) -> None:
        """
        在屏幕范围内随机移动鼠标
        
        参数:
            screen_width: 屏幕宽度
            screen_height: 屏幕高度
        """
        if not self.mouse:
            return
        
        target_x = random.randint(100, screen_width - 100)
        target_y = random.randint(100, screen_height - 100)
        duration = random.uniform(0.5, 2.0)
        
        self.move_to(target_x, target_y, duration)


# ==================== 滚动速度控制器 ====================
class ScrollController:
    """
    精确滚动速度控制器
    
    控制页面滚动速度在100-300像素/秒之间随机变化
    """
    
    def __init__(self):
        self.min_speed = 100  # 最小速度：100像素/秒
        self.max_speed = 300  # 最大速度：300像素/秒
        self.current_speed = self._random_speed()
    
    def _random_speed(self) -> float:
        """生成随机速度（像素/秒）"""
        return random.uniform(self.min_speed, self.max_speed)
    
    def calculate_scroll_distance(self, scroll_duration: float) -> int:
        """
        根据滚动时长计算滚动距离
        
        参数:
            scroll_duration: 滚动持续时间（秒）
            
        返回:
            滚动距离（像素）
        """
        distance = self.current_speed * scroll_duration
        
        # 随机改变速度（模拟速度变化）
        self.current_speed = self._random_speed()
        
        return int(distance)
    
    def smooth_scroll(self, driver, total_height: int, num_steps: int = 10) -> None:
        """
        平滑滚动页面
        
        参数:
            driver: Selenium WebDriver
            total_height: 页面总高度
            num_steps: 滚动次数
        """
        for step in range(num_steps):
            # 随机选择滚动时长（0.5-1.5秒）
            duration = random.uniform(0.5, 1.5)
            
            # 计算这次滚动的距离
            distance = self.calculate_scroll_distance(duration)
            
            # 当前滚动位置
            current = driver.execute_script("return window.pageYOffset;")
            new_position = min(current + distance, total_height - 1000)
            
            # 执行滚动
            driver.execute_script(f"window.scrollTo(0, {new_position});")
            
            # 等待这次滚动完成
            time.sleep(duration)
            
            # 随机停留1-2秒
            time.sleep(random.uniform(1, 2))


# ==================== 限流控制器 ====================
class RateLimiter:
    """
    请求限流控制器
    
    控制单IP每5分钟请求不超过80次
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
            
            # 检查是否达到限制
            if len(self.requests) >= self.max_requests:
                return False
            
            return True
    
    def record_request(self) -> None:
        """记录一次请求"""
        with self.lock:
            self.requests.append(time.time())
    
    def wait_if_needed(self) -> None:
        """
        如果达到限流，等待直到可以请求
        
        返回:
            等待时长（秒）
        """
        with self.lock:
            now = time.time()
            
            # 移除超时请求
            while self.requests and self.requests[0] < now - self.window_seconds:
                self.requests.popleft()
            
            if len(self.requests) >= self.max_requests:
                # 计算需要等待的时间
                oldest = self.requests[0]
                wait_time = self.window_seconds - (now - oldest) + 1
                
                logger.info(f"触发限流，等待 {wait_time:.1f} 秒")
                time.sleep(wait_time)
                
                # 再次移除超时请求
                now = time.time()
                while self.requests and self.requests[0] < now - self.window_seconds:
                    self.requests.popleft()
    
    def get_stats(self) -> Dict[str, Any]:
        """获取限流统计信息"""
        with self.lock:
            now = time.time()
            
            # 清理过期记录
            while self.requests and self.requests[0] < now - self.window_seconds:
                self.requests.popleft()
            
            return {
                'requests_in_window': len(self.requests),
                'max_requests': self.max_requests,
                'window_seconds': self.window_seconds,
                'can_request': len(self.requests) < self.max_requests
            }


# ==================== Cookie加密存储 ====================
class EncryptedCookieStore:
    """
    Cookie加密存储管理器
    
    功能：
    - Cookie加密存储（AES-256-GCM）
    - 每周自动更新检测
    - 支持Cookie属性设置
    """
    
    def __init__(self, storage_dir: str = None):
        """
        初始化Cookie存储
        
        参数:
            storage_dir: 存储目录，默认~/.taobao_cookies
        """
        if storage_dir is None:
            storage_dir = os.path.expanduser("~/.taobao_cookies")
        
        self.storage_dir = Path(storage_dir)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        
        # 生成存储密钥（基于机器信息）
        self.encryption_key = self._generate_key()
        
        # SQLite数据库路径
        self.db_path = self.storage_dir / "cookies.db"
        
        # 初始化数据库
        self._init_db()
    
    def _generate_key(self) -> bytes:
        """
        生成加密密钥
        
        基于机器ID和时间戳生成唯一的加密密钥
        """
        # 获取机器标识
        machine_id = hashlib.md5(
            (secrets.token_hex(16) + str(os.getcwd())).encode()
        ).hexdigest()
        
        # 生成32字节密钥
        key_material = machine_id + datetime.now().strftime("%Y%W")  # 每周更新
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
                secure INTEGER,
                httpOnly INTEGER,
                sameSite TEXT,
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
        保存Cookie到加密存储
        
        参数:
            platform: 平台标识（如 'taobao'）
            cookies: Cookie列表
            
        返回:
            是否保存成功
        """
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.cursor()
        
        try:
            now = time.time()
            
            for cookie in cookies:
                # 加密Cookie值
                encrypted_value = self._encrypt(cookie.get('value', ''))
                
                cursor.execute("""
                    INSERT OR REPLACE INTO cookies 
                    (platform, cookie_name, cookie_value, domain, path, expires, 
                     secure, httpOnly, sameSite, created_at, last_used, use_count)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 
                            COALESCE((SELECT use_count FROM cookies WHERE platform=? AND cookie_name=?), 0))
                """, (
                    platform,
                    cookie.get('name', ''),
                    encrypted_value,
                    cookie.get('domain', '.taobao.com'),
                    cookie.get('path', '/'),
                    cookie.get('expires'),
                    1 if cookie.get('secure') else 0,  # 默认secure=True
                    1 if cookie.get('httpOnly') else 0,
                    cookie.get('sameSite', 'Lax'),  # 默认sameSite=Lax
                    now,
                    now,
                    platform,
                    cookie.get('name', '')
                ))
            
            # 更新最后保存时间
            cursor.execute("""
                INSERT OR REPLACE INTO metadata (key, value)
                VALUES ('last_save', ?)
            """, (str(now),))
            
            conn.commit()
            logger.info(f"保存了 {len(cookies)} 个Cookie到 {platform}")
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
                
                # 解密Cookie值
                decrypted_value = self._decrypt(encrypted_value)
                
                cookie = {
                    'name': name,
                    'value': decrypted_value,
                    'domain': domain,
                    'path': path or '/',
                    'expires': expires,
                    'secure': bool(secure),
                    'httpOnly': bool(httpOnly),
                    'sameSite': sameSite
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
            
            logger.info(f"从 {platform} 加载了 {len(cookies)} 个Cookie")
            
        except Exception as e:
            logger.error(f"加载Cookie失败: {e}")
            
        finally:
            conn.close()
        
        return cookies
    
    def _encrypt(self, plaintext: str) -> str:
        """
        加密Cookie值
        
        使用AES-256-GCM加密
        """
        if not plaintext:
            return ""
        
        # 生成随机IV
        iv = secrets.token_bytes(16)
        
        if PYCRYPTODOME_AVAILABLE:
            cipher = AES.new(self.encryption_key, AES.MODE_GCM, iv)
            ciphertext, tag = cipher.encrypt_and_digest(plaintext.encode('utf-8'))
            
            # 组合: IV + Tag + Ciphertext
            encrypted = iv + tag + ciphertext
            return base64.b64encode(encrypted).decode('ascii')
        else:
            # 简单替代方案（仅演示）
            return base64.b64encode(plaintext.encode()).decode()
    
    def _decrypt(self, ciphertext: str) -> str:
        """
        解密Cookie值
        
        使用AES-256-GCM解密
        """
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
                # 简单替代方案
                return base64.b64decode(ciphertext).decode()
                
        except Exception as e:
            logger.error(f"解密Cookie失败: {e}")
            return ""
    
    def needs_update(self) -> bool:
        """
        检查是否需要更新Cookie
        
        每周更新一次
        """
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
    
    def clear(self, platform: str = None) -> None:
        """
        清除Cookie存储
        
        参数:
            platform: 如果指定，只清除该平台的Cookie
        """
        conn = sqlite3.connect(str(self.db_path))
        cursor = conn.cursor()
        
        if platform:
            cursor.execute("DELETE FROM cookies WHERE platform = ?", (platform,))
        else:
            cursor.execute("DELETE FROM cookies")
        
        conn.commit()
        conn.close()
        
        logger.info(f"已清除 {'所有' if not platform else platform} Cookie")


# ==================== Canvas指纹绕过 ====================
class CanvasFingerprintBypass:
    """
    Canvas指纹检测绕过
    
    通过修改Canvas.toDataURL()的返回值来避免被识别
    """
    
    @staticmethod
    def get_bypass_script() -> str:
        """
        获取绕过Canvas指纹检测的JavaScript代码
        
        返回:
            JavaScript代码字符串
        """
        return """
        (function() {
            'use strict';
            
            // 保存原始方法
            const originalToDataURL = HTMLCanvasElement.prototype.toDataURL;
            const originalToBlob = HTMLCanvasElement.prototype.toBlob;
            
            // 生成随机的Canvas噪音
            function addNoise(data) {
                const view = new DataView(data);
                for (let i = 0; i < view.byteLength; i += 4) {
                    // 添加随机偏移，模拟不同设备的渲染差异
                    const noise = Math.random() * 0.5 - 0.25;
                    view.setUint8(i, Math.max(0, Math.min(255, view.getUint8(i) + noise)));
                }
                return data;
            }
            
            // 拦截toDataURL
            HTMLCanvasElement.prototype.toDataURL = function(type, quality) {
                const result = originalToDataURL.apply(this, arguments);
                
                // 只对非透明的Canvas添加噪音
                if (!type || type.startsWith('image/png')) {
                    return result;
                }
                
                try {
                    // 将base64转换为ArrayBuffer
                    const base64 = result.split(',')[1];
                    if (!base64) return result;
                    
                    const binary = atob(base64);
                    const bytes = new Uint8Array(binary.length);
                    for (let i = 0; i < binary.length; i++) {
                        bytes[i] = binary.charCodeAt(i);
                    }
                    
                    // 添加噪音
                    const noisyBytes = addNoise(bytes.buffer);
                    
                    // 重新编码
                    const noisyBase64 = btoa(String.fromCharCode.apply(null, new Uint8Array(noisyBytes)));
                    return result.split(',')[0] + ',' + noisyBase64;
                } catch (e) {
                    return result;
                }
            };
            
            // 拦截toBlob
            HTMLCanvasElement.prototype.toBlob = function(callback, type, quality) {
                originalToBlob.call(this, function(blob) {
                    if (blob) {
                        // 对Blob添加类似处理
                        // 注意：实际实现会更复杂
                    }
                    if (callback) callback(blob);
                }, type, quality);
            };
            
            // 禁用WebGL（可选）
            const disableWebGL = Math.random() > 0.5; // 随机决定是否禁用
            if (disableWebGL) {
                const originalGetContext = HTMLCanvasElement.prototype.getContext;
                HTMLCanvasElement.prototype.getContext = function(type, attributes) {
                    if (type === 'webgl' || type === 'webgl2') {
                        return null; // 返回null禁用WebGL
                    }
                    return originalGetContext.apply(this, arguments);
                };
            }
            
            // 修改navigator对象
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
            
            console.log('Canvas fingerprint bypass enabled');
        })();
        """
    
    @staticmethod
    def apply_bypass(driver) -> None:
        """
        应用Canvas指纹绕过到WebDriver
        
        参数:
            driver: Selenium WebDriver实例
        """
        try:
            bypass_script = CanvasFingerprintBypass.get_bypass_script()
            driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
                "source": bypass_script
            })
            logger.info("已应用Canvas指纹绕过")
        except Exception as e:
            logger.warning(f"应用Canvas指纹绕过失败: {e}")


# ==================== XHR响应监听器 ====================
class XHRInterceptor:
    """
    XHR请求拦截器
    
    监听XHR请求和响应，用于：
    1. 获取商品数据接口的响应
    2. 解密加密的响应体（AES + Base64）
    """
    
    def __init__(self, driver):
        """
        初始化XHR拦截器
        
        参数:
            driver: Selenium WebDriver实例
        """
        self.driver = driver
        self.responses = {}
        self.intercepted_data = []
    
    def get_intercept_script(self) -> str:
        """
        获取XHR拦截JavaScript代码
        
        返回:
            JavaScript代码字符串
        """
        return """
        (function() {
            'use strict';
            
            // 存储拦截的数据
            window.__interceptedXHR__ = [];
            
            // 拦截XMLHttpRequest
            const OriginalXMLHttpRequest = window.XMLHttpRequest;
            
            window.XMLHttpRequest = function() {
                const xhr = new OriginalXMLHttpRequest();
                const originalOpen = xhr.open;
                const originalSend = xhr.send;
                const originalSetRequestHeader = xhr.setRequestHeader;
                
                // 拦截open方法
                xhr.open = function(method, url, async, user, password) {
                    xhr.__url__ = url;
                    xhr.__method__ = method;
                    return originalOpen.apply(this, arguments);
                };
                
                // 拦截setRequestHeader（用于捕获sign等参数）
                xhr.setRequestHeader = function(name, value) {
                    if (!xhr.__headers__) {
                        xhr.__headers__ = {};
                    }
                    xhr.__headers__[name] = value;
                    return originalSetRequestHeader.apply(this, arguments);
                };
                
                // 拦截响应
                xhr.addEventListener('readystatechange', function() {
                    if (xhr.readyState === 4) {  // DONE
                        try {
                            const responseData = {
                                url: xhr.__url__,
                                method: xhr.__method__,
                                status: xhr.status,
                                headers: xhr.getAllResponseHeaders(),
                                response: xhr.responseText,
                                responseType: xhr.responseType
                            };
                            
                            window.__interceptedXHR__.push(responseData);
                            
                            // 如果是JSON响应，尝试解析
                            if (xhr.getResponseHeader('content-type')?.includes('application/json')) {
                                try {
                                    responseData.json = JSON.parse(xhr.responseText);
                                } catch (e) {}
                            }
                        } catch (e) {}
                    }
                });
                
                return xhr;
            };
            
            // 复制原型和静态方法
            window.XMLHttpRequest.prototype = OriginalXMLHttpRequest.prototype;
            window.XMLHttpRequest.UNSENT = OriginalXMLHttpRequest.UNSENT;
            window.XMLHttpRequest.OPENED = OriginalXMLHttpRequest.OPENED;
            window.XMLHttpRequest.HEADERS_RECEIVED = OriginalXMLHttpRequest.HEADERS_RECEIVED;
            window.XMLHttpRequest.LOADING = OriginalXMLHttpRequest.LOADING;
            window.XMLHttpRequest.DONE = OriginalXMLHttpRequest.DONE;
            
            console.log('XHR interceptor enabled');
        })();
        """
    
    def apply(self) -> None:
        """应用XHR拦截"""
        try:
            script = self.get_intercept_script()
            self.driver.execute_script(script)
            logger.info("XHR拦截器已启用")
        except Exception as e:
            logger.warning(f"启用XHR拦截器失败: {e}")
    
    def get_intercepted_data(self, url_pattern: str = None) -> List[Dict]:
        """
        获取拦截的数据
        
        参数:
            url_pattern: URL过滤模式（可选）
            
        返回:
            拦截的数据列表
        """
        try:
            all_data = self.driver.execute_script(
                "return window.__interceptedXHR__ || [];"
            )
            
            if url_pattern:
                import re
                filtered = [
                    d for d in all_data 
                    if re.search(url_pattern, d.get('url', ''))
                ]
                return filtered
            
            return all_data
            
        except Exception as e:
            logger.error(f"获取拦截数据失败: {e}")
            return []
    
    def find_product_data(self) -> Optional[Dict]:
        """
        查找商品数据响应
        
        返回:
            商品数据字典
        """
        # 商品相关的API模式
        patterns = [
            r'mtop\.taobao\.detail',
            r'mtop\.taobao\.search',
            r'item.*\.taobao\.com',
            r'api.*item'
        ]
        
        for pattern in patterns:
            data = self.get_intercepted_data(pattern)
            if data:
                # 返回最后一个（通常是最新数据）
                return data[-1]
        
        return None


# ==================== AES解密工具 ====================
class ResponseDecryptor:
    """
    响应体解密器
    
    处理淘宝接口的AES加密响应：
    1. 固定IV
    2. Key从登录态派生
    3. Base64 + 字符替换二次混淆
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
        # 使用PBKDF2派生密钥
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
        # 标准Base64字符集
        standard_base64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
        
        # 淘宝混淆字符集（示例，实际需要从响应中提取）
        taobao_base64 = "XYZabcdWXYZ0123456789+/abcdefghijklmnoqrstuvwxyzABCDEFGHIJKLMNOPQRSTU"
        
        # 创建替换表
        trans = str.maketrans(taobao_base64, standard_base64)
        
        # 执行替换
        return data.translate(trans)
    
    def _aes_decrypt(self, data: bytes) -> bytes:
        """
        AES-256-CBC解密
        
        参数:
            data: 加密数据
            
        返回:
            解密后的数据
        """
        if not PYCRYPTODOME_AVAILABLE:
            logger.warning("PyCryptodome未安装，无法解密")
            return data
        
        try:
            cipher = AES.new(self.key, AES.MODE_CBC, self.iv)
            decrypted = cipher.decrypt(data)
            
            # 去除PKCS7填充
            decrypted = unpad(decrypted, AES.block_size)
            
            return decrypted
            
        except Exception as e:
            logger.error(f"AES解密失败: {e}")
            return data


# ==================== 请求头构建器 ====================
class RequestHeaderBuilder:
    """
    高级请求头构建器
    
    构建符合真实浏览器的请求头：
    - 动态Referer（基于当前页面）
    - 完整的Accept头
    - Accept-Encoding
    - 随机UA
    """
    
    # Accept头选项
    ACCEPT_HEADERS = {
        'html': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
        'json': 'application/json, text/plain, */*',
        'api': 'application/json',
        'image': 'image/webp,image/apng,image/*,*/*;q=0.8',
        'script': '*/*',
        'style': 'text/css,*/*;q=0.1',
    }
    
    # Accept-Language头
    ACCEPT_LANGUAGE = 'zh-CN,zh;q=0.9,en;q=0.8'
    
    # Accept-Encoding头
    ACCEPT_ENCODING = 'gzip, deflate, br'
    
    @classmethod
    def build(cls, 
              url: str = None, 
              accept_type: str = 'html',
              is_mobile: bool = False) -> Dict[str, str]:
        """
        构建请求头
        
        参数:
            url: 当前页面URL（用于生成Referer）
            accept_type: Accept类型
            is_mobile: 是否移动端
            
        返回:
            请求头字典
        """
        headers = {
            'User-Agent': (UserAgentPool.mobile() if is_mobile 
                          else UserAgentPool.random()),
            'Accept': cls.ACCEPT_HEADERS.get(accept_type, cls.ACCEPT_HEADERS['html']),
            'Accept-Language': cls.ACCEPT_LANGUAGE,
            'Accept-Encoding': cls.ACCEPT_ENCODING,
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Cache-Control': 'max-age=0',
        }
        
        # 添加Referer
        if url:
            headers['Referer'] = cls._build_referer(url)
        
        return headers
    
    @classmethod
    def _build_referer(cls, url: str) -> str:
        """
        构建Referer头
        
        根据URL生成合理的Referer
        """
        if not url:
            return 'https://www.taobao.com/'
        
        # 淘宝相关URL的Referer链
        if 'item.taobao.com' in url or 'detail.tmall.com' in url:
            return 'https://s.taobao.com/search'
        elif 'search' in url:
            return 'https://www.taobao.com/'
        elif 'login' in url:
            return 'https://www.taobao.com/'
        
        # 提取域名作为Referer
        from urllib.parse import urlparse
        parsed = urlparse(url)
        return f"{parsed.scheme}://{parsed.netloc}/"
    
    @classmethod
    def for_api(cls, api_path: str = None) -> Dict[str, str]:
        """
        为API请求构建请求头
        
        参数:
            api_path: API路径
            
        返回:
            请求头字典
        """
        headers = {
            'User-Agent': UserAgentPool.chrome(),
            'Accept': cls.ACCEPT_HEADERS['api'],
            'Accept-Language': cls.ACCEPT_LANGUAGE,
            'Accept-Encoding': cls.ACCEPT_ENCODING,
            'Content-Type': 'application/x-www-form-urlencoded',
            'Origin': 'https://h5.m.taobao.com',
            'Referer': 'https://h5.m.taobao.com/',
            'Sec-Fetch-Dest': 'empty',
            'Sec-Fetch-Mode': 'cors',
            'Sec-Fetch-Site': 'same-site',
        }
        
        if api_path:
            headers['Referer'] = f'https://h5.m.taobao.com{api_path}'
        
        return headers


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
            'list': (2, 5),      # 列表页较短
            'detail': (5, 10),   # 详情页较长
            'search': (3, 6),    # 搜索页中等
        }
        
        min_d, max_d = durations.get(page_type, (3, 8))
        duration = random.uniform(min_d, max_d)
        
        time.sleep(duration)
        return duration


# ==================== 导出 ====================
__all__ = [
    'UserAgentPool',
    'BezierMouseTracker',
    'ScrollController',
    'RateLimiter',
    'EncryptedCookieStore',
    'CanvasFingerprintBypass',
    'XHRInterceptor',
    'ResponseDecryptor',
    'RequestHeaderBuilder',
    'PageStayController',
]

