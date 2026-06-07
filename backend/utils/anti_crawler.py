import random
import time
import os
import json
from fake_useragent import UserAgent
from typing import Optional, Dict, List
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from webdriver_manager.chrome import ChromeDriverManager
from dotenv import load_dotenv

# 加载环境变量
load_dotenv()

class AntiCrawler:
    """反爬虫策略类：包含所有反爬相关的工具方法"""
    
    def __init__(self):
        """初始化反爬虫配置"""
        self.ua = UserAgent()
        self.request_delay_min = int(os.getenv('REQUEST_DELAY_MIN', 1))
        self.request_delay_max = int(os.getenv('REQUEST_DELAY_MAX', 8))
        self.proxy_pool = []
        self.cookie_pool = []
    
    def random_delay(self) -> None:
        """
        随机延迟：在请求之间添加1~8秒的随机等待时间
        模拟真人操作的思考时间
        """
        delay = random.uniform(self.request_delay_min, self.request_delay_max)
        time.sleep(delay)
    
    def get_random_user_agent(self) -> str:
        """
        获取随机User-Agent
        避免被识别为爬虫
        """
        return self.ua.random
    
    def get_random_headers(self) -> Dict[str, str]:
        """
        获取随机请求头
        包含User-Agent、Accept等常见浏览器头
        """
        return {
            'User-Agent': self.get_random_user_agent(),
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Cache-Control': 'max-age=0'
        }
    
    def get_random_proxy(self) -> Optional[Dict[str, str]]:
        """
        从代理池获取随机代理
        返回格式: {'http': 'http://ip:port', 'https': 'https://ip:port'}
        """
        if not self.proxy_pool:
            return None
        
        proxy = random.choice(self.proxy_pool)
        return {
            'http': f'{proxy["protocol"]}://{proxy["ip"]}:{proxy["port"]}',
            'https': f'{proxy["protocol"]}://{proxy["ip"]}:{proxy["port"]}'
        }
    
    def add_proxy(self, ip: str, port: int, protocol: str = 'http') -> None:
        """
        添加代理到代理池
        """
        self.proxy_pool.append({
            'ip': ip,
            'port': port,
            'protocol': protocol
        })
    
    def get_random_cookie(self, platform: str) -> Optional[str]:
        """
        从Cookie池获取随机Cookie
        """
        platform_cookies = [c for c in self.cookie_pool if c['platform'] == platform]
        if not platform_cookies:
            return None
        return random.choice(platform_cookies)['cookie_text']
    
    def add_cookie(self, platform: str, cookie_text: str) -> None:
        """
        添加Cookie到Cookie池
        """
        self.cookie_pool.append({
            'platform': platform,
            'cookie_text': cookie_text
        })
    
    def random_mouse_movement(self, driver: webdriver.Chrome) -> None:
        """
        随机鼠标轨迹：模拟真人的鼠标移动
        生成随机偏移的鼠标移动路径
        
        参数:
            driver: Selenium WebDriver实例
        """
        actions = ActionChains(driver)
        try:
            # 获取窗口大小
            window_size = driver.get_window_size()
            width = window_size['width']
            height = window_size['height']
            
            # 生成随机起点
            start_x = random.randint(100, width - 100)
            start_y = random.randint(100, height - 100)
            
            # 移动鼠标到起点
            actions.move_by_offset(start_x, start_y).pause(random.uniform(0.1, 0.3))
            
            # 生成随机路径（5-10个点）
            num_points = random.randint(5, 10)
            current_x, current_y = start_x, start_y
            
            for _ in range(num_points):
                # 随机偏移
                offset_x = random.randint(-200, 200)
                offset_y = random.randint(-200, 200)
                
                # 确保不超出边界
                new_x = max(50, min(width - 50, current_x + offset_x))
                new_y = max(50, min(height - 50, current_y + offset_y))
                
                # 移动到新位置，加入随机暂停
                actions.move_by_offset(new_x - current_x, new_y - current_y).pause(random.uniform(0.1, 0.5))
                current_x, current_y = new_x, new_y
            
            # 执行操作
            actions.perform()
        except Exception as e:
            print(f"鼠标移动失败: {e}")
    
    def random_scroll(self, driver: webdriver.Chrome) -> None:
        """
        随机滚动页面：模拟真人的页面浏览行为
        
        参数:
            driver: Selenium WebDriver实例
        """
        try:
            # 获取页面总高度
            total_height = driver.execute_script("return document.body.scrollHeight")
            
            # 分多次滚动，每次滚动随机距离
            num_scrolls = random.randint(3, 6)
            current_position = 0
            
            for _ in range(num_scrolls):
                # 随机滚动距离
                scroll_distance = random.randint(100, 500)
                new_position = min(current_position + scroll_distance, total_height - 200)
                
                # 执行滚动
                driver.execute_script(f"window.scrollTo(0, {new_position});")
                current_position = new_position
                
                # 随机等待
                time.sleep(random.uniform(0.5, 2))
            
            # 最后滚动回顶部一部分
            driver.execute_script(f"window.scrollTo(0, {random.randint(0, 200)});")
            time.sleep(random.uniform(0.3, 1))
        except Exception as e:
            print(f"滚动页面失败: {e}")
    
    def get_chrome_driver(self, headless: Optional[bool] = None, proxy: Optional[Dict] = None) -> webdriver.Chrome:
        """
        获取配置好的Chrome WebDriver
        包含反爬虫配置
        
        参数:
            headless: 是否无头模式，默认从环境变量读取
            proxy: 代理配置，格式 {'http': '...', 'https': '...'}
        
        返回:
            配置好的Chrome WebDriver实例
        """
        if headless is None:
            headless = os.getenv('HEADLESS', 'false').lower() == 'true'
        
        chrome_options = Options()
        
        # 基础反爬配置
        chrome_options.add_argument('--disable-blink-features=AutomationControlled')  # 隐藏自动化特征
        chrome_options.add_argument(f'user-agent={self.get_random_user_agent()}')
        chrome_options.add_argument('--no-sandbox')
        chrome_options.add_argument('--disable-dev-shm-usage')
        chrome_options.add_argument('--disable-gpu')
        chrome_options.add_argument('--window-size=1920,1080')
        
        # 无头模式
        if headless:
            chrome_options.add_argument('--headless')
        
        # 代理配置
        if proxy:
            proxy_url = proxy['http'].replace('http://', '').replace('https://', '')
            chrome_options.add_argument(f'--proxy-server={proxy_url}')
        
        # 排除自动化开关集合
        chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
        chrome_options.add_experimental_option('useAutomationExtension', False)
        
        # 初始化driver
        service = Service(ChromeDriverManager().install())
        driver = webdriver.Chrome(service=service, options=chrome_options)
        
        # 移除 navigator.webdriver 标记
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
            "source": """
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined
                })
            """
        })
        
        return driver


# 淘宝sign加密函数模拟（示例，实际需要根据淘宝最新算法调整）
class TaobaoSign:
    """淘宝sign加密工具类"""
    
    def __init__(self, app_key: str = '12574478'):
        """
        初始化淘宝sign加密
        
        参数:
            app_key: 淘宝应用key，固定值通常为 '12574478'
        """
        self.app_key = app_key
    
    def generate_sign(self, token: str, data: str, t: str) -> str:
        """
        生成淘宝sign值
        注意：这是示例实现，实际需要逆向淘宝的JavaScript加密函数
        
        参数:
            token: m_h5_tk值
            data: 请求数据的JSON字符串
            t: 时间戳
        
        返回:
            sign加密字符串
        """
        # 这里仅为示例结构，实际加密算法需要逆向淘宝JS
        # 通常淘宝使用HMAC-MD5等算法，结合token、data、t和固定的app_secret
        
        # 示例逻辑（非真实算法）
        sign_str = f"{token}&{t}&{self.app_key}&{data}"
        
        # 实际项目中需要使用与淘宝一致的加密算法
        # 这里返回一个假的sign作为占位符
        import hashlib
        sign = hashlib.md5(sign_str.encode('utf-8')).hexdigest()
        return sign


# 字体反爬处理工具
class FontAntiCrawler:
    """字体反爬处理工具类"""
    
    def __init__(self):
        """初始化字体反爬处理器"""
        self.font_maps = {}  # 存储各平台的字体映射关系
    
    def load_font_map(self, platform: str, font_file: str) -> None:
        """
        加载字体映射文件
        
        参数:
            platform: 平台名称
            font_file: 字体映射JSON文件路径
        """
        try:
            with open(font_file, 'r', encoding='utf-8') as f:
                self.font_maps[platform] = json.load(f)
        except Exception as e:
            print(f"加载字体映射失败: {e}")
    
    def decode_text(self, platform: str, encoded_text: str) -> str:
        """
        解码被字体反爬混淆的文本
        
        参数:
            platform: 平台名称
            encoded_text: 编码后的文本
        
        返回:
            解码后的文本
        """
        if platform not in self.font_maps:
            return encoded_text
        
        font_map = self.font_maps[platform]
        decoded = []
        for char in encoded_text:
            decoded.append(font_map.get(char, char))
        
        return ''.join(decoded)
    
    def extract_price_from_element(self, platform: str, element) -> Optional[float]:
        """
        从DOM元素中提取并解码价格
        
        参数:
            platform: 平台名称
            element: Selenium或BeautifulSoup元素
        
        返回:
            解析后的价格
        """
        try:
            # 获取元素文本
            text = element.text.strip()
            # 解码
            decoded = self.decode_text(platform, text)
            # 提取数字
            price_str = ''.join([c for c in decoded if c.isdigit() or c == '.'])
            return float(price_str) if price_str else None
        except Exception as e:
            print(f"提取价格失败: {e}")
            return None


# 全局实例
anti_crawler = AntiCrawler()
taobao_sign = TaobaoSign()
font_anti_crawler = FontAntiCrawler()

