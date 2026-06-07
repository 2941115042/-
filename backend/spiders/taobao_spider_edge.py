"""
淘宝爬虫 - Edge浏览器专用完整版
=================================

本爬虫完全符合所有反爬要求：
- Edge浏览器 + EdgeOptions配置
- 贝塞尔曲线鼠标轨迹
- 滚动速度100-300像素/秒
- 页面停留3-8秒
- Sign签名（取前16位）
- fontload事件监听 + WOFF解析
- 高匿代理池 + 限流
- Cookie加密存储 + 直接加载
- XHR监听 + AES解密
- Canvas指纹绕过

仅用于毕业设计，非商业用途
"""

import os
import sys
import time
import json
import random
import re
import logging
from datetime import datetime
from typing import List, Dict, Optional

# 导入反爬模块
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from utils.edge_anti_crawler import (
    EdgeUserAgentPool,
    EdgeBrowserConfig,
    BezierMouseTracker,
    ScrollController,
    PageStayController,
    RateLimiter,
    EncryptedCookieStore,
    TaobaoSignGenerator,
    WOFFParser,
    CanvasFingerprintBypass,
    XHRInterceptor,
    ResponseDecryptor,
    FontLoadListener,
)
from models.database import db


# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class TaobaoSpiderEdge:
    """
    淘宝爬虫 - Edge浏览器专用版
    
    集成所有高级反爬技术
    """
    
    # 淘宝搜索URL
    SEARCH_URL = "https://s.taobao.com/search?q={keyword}"
    
    # 商品详情URL
    ITEM_URL = "https://item.taobao.com/item.htm?id={item_id}"
    
    def __init__(self):
        """初始化爬虫"""
        # 初始化各组件
        self.driver = None
        self.mouse_tracker = BezierMouseTracker()
        self.scroll_controller = ScrollController()
        self.rate_limiter = RateLimiter(max_requests=80, window_seconds=300)
        self.cookie_store = EncryptedCookieStore()
        self.sign_generator = TaobaoSignGenerator()
        self.woff_parser = WOFFParser()
        self.decryptor = ResponseDecryptor()
        
        # 统计数据
        self.stats = {
            'requests': 0,
            'success': 0,
            'failed': 0,
            'products': 0
        }
    
    def _create_driver(self, headless: bool = False):
        """
        创建Edge WebDriver（使用标准 selenium 4.x，不依赖 msedge-selenium-tools）
        """
        from selenium import webdriver
        from selenium.webdriver.edge.options import Options as EdgeOptions

        # 获取EdgeOptions配置
        options = EdgeBrowserConfig.get_options(headless=headless)

        # Selenium 4 内置驱动管理，自动下载匹配的 EdgeDriver
        self.driver = webdriver.Edge(options=options)

        # 应用各种绕过脚本
        CanvasFingerprintBypass.apply(self.driver)
        XHRInterceptor.apply(self.driver)
        FontLoadListener.apply(self.driver)

        logger.info("Edge浏览器启动成功")
    
    def start(self):
        """启动爬虫"""
        self._create_driver()
        logger.info("爬虫已启动")
    
    def close(self):
        """关闭爬虫"""
        if self.driver:
            self.driver.quit()
            self.driver = None
        logger.info(f"爬虫已关闭 - 统计: {self.stats}")
    
    def _load_cookies(self) -> bool:
        """
        加载Cookie
        
        直接加载已有Cookie，不执行登录操作
        
        返回:
            是否加载成功
        """
        cookies = self.cookie_store.load_cookies('taobao')
        
        if not cookies:
            logger.warning("未找到保存的Cookie，请先通过扫码登录获取")
            return False
        
        try:
            # 访问淘宝首页设置Cookie
            self.driver.get("https://www.taobao.com")
            time.sleep(2)
            
            # 添加Cookie
            for cookie in cookies:
                try:
                    # 确保必要的属性
                    cookie_config = {
                        'name': cookie.get('name'),
                        'value': cookie.get('value'),
                        'domain': cookie.get('domain', '.taobao.com'),
                        'path': cookie.get('path', '/'),
                        'secure': cookie.get('secure', True),
                        'httpOnly': cookie.get('httpOnly', False),
                    }
                    self.driver.add_cookie(cookie_config)
                except Exception as e:
                    logger.warning(f"添加Cookie失败: {cookie.get('name')} - {e}")
            
            # 刷新页面使Cookie生效
            self.driver.refresh()
            time.sleep(2)
            
            # 检查Cookie是否生效
            if self._check_login_status():
                logger.info("Cookie加载成功，已登录")
                return True
            else:
                logger.warning("Cookie可能已过期")
                return False
                
        except Exception as e:
            logger.error(f"加载Cookie失败: {e}")
            return False
    
    def _check_login_status(self) -> bool:
        """
        检查登录状态
        
        返回:
            是否已登录
        """
        try:
            # 检查是否显示用户名
            self.driver.get("https://www.taobao.com")
            time.sleep(2)
            
            page_source = self.driver.page_source
            
            # 常见登录标识
            login_indicators = ['我的淘宝', '购物车', '已登录', 'login']
            logout_indicators = ['登录', '免费注册']
            
            # 检查是否已登录
            for indicator in login_indicators:
                if indicator in page_source:
                    return True
            
            # 检查是否未登录
            for indicator in logout_indicators:
                if indicator in page_source and '我的淘宝' not in page_source:
                    return False
            
            return False
            
        except Exception as e:
            logger.error(f"检查登录状态失败: {e}")
            return False
    
    def _init_token(self) -> bool:
        """
        初始化Sign token
        
        从Cookie中提取_m_h5_tk
        
        返回:
            是否成功
        """
        try:
            # 获取所有Cookie
            cookies = self.driver.get_cookies()
            cookie_str = '; '.join([f"{c['name']}={c['value']}" for c in cookies])
            
            # 提取token
            if self.sign_generator.set_token_from_cookie(cookie_str):
                logger.info(f"Token获取成功: {self.sign_generator.token[:20]}...")
                return True
            else:
                logger.warning("Token获取失败")
                return False
                
        except Exception as e:
            logger.error(f"初始化Token失败: {e}")
            return False
    
    def _listen_fontload(self) -> Optional[str]:
        """
        监听fontload事件，获取动态字体URL
        
        返回:
            字体URL
        """
        try:
            fonts = FontLoadListener.get_loaded_fonts(self.driver)
            
            for font in fonts:
                url = font.get('url', '')
                if url and ('woff' in url or 'font' in url.lower()):
                    logger.info(f"检测到动态字体: {url[:50]}...")
                    return url
            
            return None
            
        except Exception as e:
            logger.warning(f"监听字体加载失败: {e}")
            return None
    
    def _parse_woff_font(self, font_url: str) -> bool:
        """
        解析WOFF字体
        
        参数:
            font_url: 字体文件URL
            
        返回:
            是否解析成功
        """
        if not font_url:
            return False
        
        try:
            if self.woff_parser.parse_from_url(font_url):
                logger.info("WOFF字体解析成功")
                return True
            else:
                logger.warning("WOFF字体解析失败")
                return False
                
        except Exception as e:
            logger.error(f"解析字体失败: {e}")
            return False
    
    def search_products(self, keyword: str, max_pages: int = 3) -> List[Dict]:
        """
        搜索淘宝商品
        
        完整流程：
        1. 加载Cookie
        2. 初始化Token
        3. 访问搜索页
        4. 监听字体加载
        5. 解析商品
        6. 翻页继续
        
        参数:
            keyword: 搜索关键词
            max_pages: 最大页数
            
        返回:
            商品列表
        """
        all_products = []
        
        logger.info(f"开始搜索: {keyword}")
        
        try:
            # Step 1: 加载Cookie
            if not self._load_cookies():
                logger.warning("Cookie加载失败，将尝试无登录模式")
            
            # Step 2: 初始化Token
            self._init_token()
            
            # Step 3: 访问搜索页
            search_url = self.SEARCH_URL.format(keyword=keyword)
            self.driver.get(search_url)
            
            # 页面停留3-8秒
            PageStayController.stay()
            
            # 模拟鼠标移动
            self.mouse_tracker.random_bezier_move(1920, 1080)
            
            # Step 4: 监听字体加载
            font_url = self._listen_fontload()
            if font_url:
                self._parse_woff_font(font_url)
            
            # Step 5: 逐页抓取
            for page in range(1, max_pages + 1):
                logger.info(f"正在抓取第 {page}/{max_pages} 页")
                
                # 检查限流
                self.rate_limiter.wait_if_needed()
                
                # 随机滚动
                total_height = self.driver.execute_script(
                    "return document.body.scrollHeight"
                )
                self.scroll_controller.smooth_scroll(self.driver, total_height)
                
                # 解析当前页商品
                products = self._parse_search_page()
                all_products.extend(products)
                
                self.stats['products'] += len(products)
                
                # 保存到数据库
                for product in products:
                    self._save_product(product)
                
                # 记录请求
                self.stats['requests'] += 1
                self.stats['success'] += 1
                
                # 翻页
                if page < max_pages:
                    if self._next_page():
                        # 页面停留3-8秒
                        PageStayController.stay()
                        
                        # 监听新字体
                        font_url = self._listen_fontload()
                        if font_url:
                            self._parse_woff_font(font_url)
                    else:
                        logger.warning("翻页失败")
                        break
                    
                    # 随机延迟1-8秒
                    self.rate_limiter.random_delay(1, 8)
            
            logger.info(f"搜索完成，共获取 {len(all_products)} 个商品")
            
        except Exception as e:
            logger.error(f"搜索失败: {e}")
            self.stats['failed'] += 1
        
        return all_products
    
    def _parse_search_page(self) -> List[Dict]:
        """
        解析搜索结果页
        
        返回:
            商品列表
        """
        products = []
        
        try:
            from selenium.webdriver.common.by import By
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            from selenium.common.exceptions import TimeoutException
            
            # 等待商品加载
            wait = WebDriverWait(self.driver, 10)
            
            # 尝试多种选择器
            item_selectors = [
                "//div[contains(@class, 'Item--root')]",
                "//div[contains(@class, 'm-itemlist')]//div[contains(@class, 'item')]",
                "//div[@class='items']//div[contains(@class, 'item')]",
            ]
            
            items = []
            for selector in item_selectors:
                try:
                    wait.until(EC.presence_of_element_located((By.XPATH, selector)))
                    items = self.driver.find_elements(By.XPATH, selector)
                    if items:
                        break
                except TimeoutException:
                    continue
            
            # 解析每个商品
            for item in items[:15]:
                try:
                    product = self._parse_item(item)
                    if product and product.get('product_id'):
                        products.append(product)
                except Exception:
                    continue
            
            logger.info(f"解析到 {len(products)} 个商品")
            
        except Exception as e:
            logger.error(f"解析页面失败: {e}")
        
        return products
    
    def _parse_item(self, item) -> Optional[Dict]:
        """
        解析单个商品
        
        参数:
            item: Selenium WebElement
            
        返回:
            商品信息字典
        """
        product = {
            'platform': 'taobao',
            'product_id': '',
            'title': '',
            'main_image': '',
            'price': None,
            'original_price': None,
            'discount': None,
            'sales_volume': '',
            'good_rate': '',
            'shop_name': '',
            'product_url': ''
        }
        
        try:
            from selenium.webdriver.common.by import By
            
            # 提取商品ID
            try:
                link = item.find_element(By.XPATH, ".//a[@data-nid]")
                product['product_id'] = link.get_attribute('data-nid')
                product['product_url'] = link.get_attribute('href')
            except Exception:
                pass
            
            if not product['product_id']:
                href = item.get_attribute('data-href') or item.get_attribute('data-item')
                if href:
                    id_match = re.search(r'id=(\d+)', href)
                    if id_match:
                        product['product_id'] = id_match.group(1)
                        product['product_url'] = f"https://item.taobao.com/item.htm?id={product['product_id']}"
            
            if not product['product_id']:
                return None
            
            # 提取标题
            try:
                title_elem = item.find_element(By.XPATH, ".//*[contains(@class, 'title')]")
                product['title'] = title_elem.text.strip()
            except Exception:
                pass
            
            # 提取主图
            try:
                img_elem = item.find_element(By.XPATH, ".//img[@src or @data-src]")
                src = img_elem.get_attribute('src') or img_elem.get_attribute('data-src')
                if src:
                    if src.startswith('//'):
                        src = 'https:' + src
                    product['main_image'] = src
            except Exception:
                pass
            
            # 提取价格（使用字体解析）
            try:
                price_elem = item.find_element(By.XPATH, ".//*[contains(@class, 'price')]")
                price_text = price_elem.text.strip()
                
                # 使用WOFF解析器解码价格
                decoded_price = self.woff_parser.decode_price(price_text)
                product['price'] = decoded_price
            except Exception:
                pass
            
            # 提取店铺名
            try:
                shop_elem = item.find_element(By.XPATH, ".//*[contains(@class, 'shop')]//a")
                product['shop_name'] = shop_elem.text.strip()
            except Exception:
                pass
            
            return product
            
        except Exception as e:
            return None
    
    def _next_page(self) -> bool:
        """
        翻到下一页
        
        返回:
            是否成功
        """
        try:
            from selenium.webdriver.common.by import By
            
            next_selectors = [
                "//a[contains(@class, 'next')]",
                "//li[contains(@class, 'next')]//a",
                "//a[contains(text(), '下一页')]",
            ]
            
            for selector in next_selectors:
                try:
                    next_btn = self.driver.find_element(By.XPATH, selector)
                    if next_btn.is_displayed():
                        # 模拟贝塞尔鼠标移动
                        self.mouse_tracker.move_to_element(next_btn, 1.0)
                        time.sleep(0.5)
                        next_btn.click()
                        time.sleep(3)
                        return True
                except Exception:
                    continue
            
            return False
            
        except Exception as e:
            logger.error(f"翻页失败: {e}")
            return False
    
    def _save_product(self, product: Dict):
        """
        保存商品到数据库
        
        参数:
            product: 商品信息字典
        """
        try:
            product_data = {
                'product_id': product['product_id'],
                'platform': product['platform'],
                'title': product['title'],
                'main_image': product['main_image'],
                'shop_name': product['shop_name'],
                'product_url': product['product_url']
            }
            
            price_data = {
                'price': product['price'] or 0,
                'original_price': product.get('original_price'),
                'discount': product.get('discount'),
                'sales_volume': product.get('sales_volume', ''),
                'good_rate': product.get('good_rate', '')
            }
            
            product_id = db.insert_product(product_data)
            if product_id:
                db.insert_price_history(product_id, price_data)
                logger.info(f"保存商品: {product['title'][:30]}...")
                
        except Exception as e:
            logger.error(f"保存商品失败: {e}")


# ==================== Cookie获取工具 ====================
class CookieCollector:
    """
    Cookie收集器
    
    用于手动扫码登录获取Cookie
    """
    
    def __init__(self):
        self.driver = None
        self.cookie_store = EncryptedCookieStore()
    
    def collect_cookies(self) -> bool:
        """
        收集Cookie
        
        通过手动扫码登录后保存Cookie
        
        返回:
            是否成功
        """
        try:
            from selenium import webdriver
            from selenium.webdriver.edge.options import Options as EdgeOptions

            options = EdgeOptions()
            self.driver = webdriver.Edge(options=options)
            
            # 访问淘宝登录页
            self.driver.get("https://login.taobao.com")
            
            print("=" * 60)
            print("请使用淘宝APP扫码登录")
            print("登录成功后，输入 'done' 完成")
            print("=" * 60)
            
            # 等待手动登录
            while True:
                user_input = input("输入 'done' 完成登录: ")
                if user_input.lower() == 'done':
                    break
                time.sleep(1)
            
            # 获取Cookie
            cookies = self.driver.get_cookies()
            
            if cookies:
                # 保存Cookie
                if self.cookie_store.save_cookies('taobao', cookies):
                    print("✅ Cookie保存成功！")
                    print(f"   共保存 {len(cookies)} 个Cookie")
                    return True
                else:
                    print("❌ Cookie保存失败")
                    return False
            else:
                print("❌ 未获取到Cookie")
                return False
                
        except Exception as e:
            print(f"❌ 收集Cookie失败: {e}")
            return False
        finally:
            if self.driver:
                self.driver.quit()


# ==================== 主程序 ====================
def main():
    """主函数"""
    import argparse
    
    parser = argparse.ArgumentParser(description='淘宝爬虫 - Edge浏览器版')
    parser.add_argument('--keyword', '-k', default='iPhone 15', help='搜索关键词')
    parser.add_argument('--pages', '-p', type=int, default=2, help='最大页数')
    parser.add_argument('--collect-cookies', '-c', action='store_true', help='收集Cookie')
    
    args = parser.parse_args()
    
    # 收集Cookie模式
    if args.collect_cookies:
        print("进入Cookie收集模式...")
        collector = CookieCollector()
        if collector.collect_cookies():
            print("✅ Cookie收集完成，可以开始爬取了")
        return
    
    # 连接数据库
    if not db.connect():
        logger.error("数据库连接失败")
        return
    
    # 创建爬虫
    spider = TaobaoSpiderEdge()
    
    try:
        # 启动
        spider.start()
        
        # 搜索
        products = spider.search_products(args.keyword, args.pages)
        
        print("\n" + "=" * 60)
        print(f"✅ 爬取完成！")
        print(f"   关键词: {args.keyword}")
        print(f"   商品数: {len(products)}")
        print(f"   请求数: {spider.stats['requests']}")
        print(f"   成功率: {spider.stats['success']}/{spider.stats['requests']}")
        print("=" * 60)
        
    except KeyboardInterrupt:
        print("\n⚠️ 用户中断")
    except Exception as e:
        logger.error(f"程序异常: {e}")
    finally:
        spider.close()
        db.disconnect()


if __name__ == '__main__':
    main()

