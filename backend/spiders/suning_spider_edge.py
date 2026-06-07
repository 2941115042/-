"""
苏宁爬虫 - Edge浏览器专用版
=====================================

使用Edge浏览器和完整反爬功能爬取苏宁商品

仅用于毕业设计，非商业用途
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import time
import re
import logging
from typing import List, Dict, Optional
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from utils.suning_anti_crawler import (
    SuningEdgeBrowserConfig,
    SuningUserAgentPool,
    BezierMouseTracker,
    PoissonDelay,
    SuningSignGenerator,
    VMPSlideCaptchaSolver,
    SuningScrollController,
    SuningInputSimulator,
    SuningEncryptedCookieStore,
    SuningRateLimiter,
    SuningRequestHeaders,
    SuningProxyPool,
    SuningCanvasFingerprintBypass,
    SuningUnionAPI,
)
from models.database import db


logger = logging.getLogger(__name__)


class SuningSpiderEdge:
    """
    苏宁爬虫 - Edge浏览器版
    
    功能：
    - Edge浏览器配置
    - 贝塞尔曲线鼠标轨迹
    - SHA256 Sign签名
    - VMP滑块验证码
    - Cookie加密存储
    - 苏宁联盟API
    """
    
    def __init__(self, headless: bool | None = None, use_api: bool = True):
        """
        初始化爬虫

        参数:
            headless: 是否无头模式；默认 None 时读取环境变量 SUNING_EDGE_VISIBLE（
                未设置或为 0 则无头，设为 1/true/yes 则显示窗口）
            use_api: 是否使用联盟API
        """
        self.platform = 'suning'
        if headless is None:
            headless = os.getenv("SUNING_EDGE_VISIBLE", "").strip().lower() not in (
                "1", "true", "yes"
            )
        self.headless = headless
        self.use_api = use_api
        
        self.driver = None
        self.wait = None
        
        self.cookie_store = SuningEncryptedCookieStore()
        self.rate_limiter = SuningRateLimiter()
        self.request_headers = SuningRequestHeaders()
        self.proxy_pool = SuningProxyPool()
        self.captcha_solver = VMPSlideCaptchaSolver()
        self.union_api = SuningUnionAPI()
    
    def start(self):
        """启动爬虫"""
        options = SuningEdgeBrowserConfig.get_options(headless=self.headless)
        
        proxy = self.proxy_pool.get_random_proxy()
        if proxy:
            options.add_argument(f'--proxy-server={proxy}')
        
        self.driver = SuningEdgeBrowserConfig.create_driver(options=options)
        
        SuningCanvasFingerprintBypass.apply(self.driver)
        
        self.wait = WebDriverWait(self.driver, 20)
        
        self._load_cookies()
        
        logger.info("苏宁爬虫启动完成")
    
    def close(self):
        """关闭爬虫"""
        if self.driver:
            self.driver.quit()
            self.driver = None
    
    def _load_cookies(self):
        """加载Cookie"""
        cookies = self.cookie_store.load_cookies()
        
        if cookies:
            self.driver.get("https://www.suning.com/")
            time.sleep(2)
            
            for cookie in cookies:
                try:
                    self.driver.add_cookie(cookie)
                except Exception as e:
                    logger.warning(f"添加Cookie失败: {e}")
            
            logger.info(f"加载了 {len(cookies)} 个Cookie")
    
    def _save_cookies(self):
        """保存Cookie"""
        try:
            self.driver.get("https://www.suning.com/")
            time.sleep(1)
            
            cookies = []
            for cookie in self.driver.get_cookies():
                if cookie.get('domain', '').endswith('.suning.com'):
                    cookies.append({
                        'name': cookie.get('name', ''),
                        'value': cookie.get('value', ''),
                        'domain': '.suning.com',
                        'path': cookie.get('path', '/'),
                        'secure': True,
                        'sameSite': 'Lax'
                    })
            
            if cookies:
                self.cookie_store.save_cookies(cookies)
                logger.info(f"保存了 {len(cookies)} 个Cookie")
                
        except Exception as e:
            logger.error(f"保存Cookie失败: {e}")
    
    def _check_captcha(self) -> bool:
        """
        检查是否有验证码
        
        返回:
            是否有验证码
        """
        try:
            captcha_selectors = [
                "//div[contains(@class, 'captcha')]",
                "//div[contains(@class, 'slider')]",
                "//div[contains(@class, 'verify')]",
            ]
            
            for selector in captcha_selectors:
                try:
                    elements = self.driver.find_elements(By.XPATH, selector)
                    if elements:
                        logger.info("检测到验证码")
                        return True
                except Exception:
                    continue
            
            return False
            
        except Exception as e:
            logger.warning(f"检查验证码失败: {e}")
            return False
    
    def _handle_captcha(self):
        """处理验证码"""
        try:
            slider_selectors = [
                "div.slider-btn",
                "div.captcha-slider-btn",
                ".slide-verify-slider-mask-item",
            ]
            
            for selector in slider_selectors:
                try:
                    slider = self.driver.find_element(By.CSS_SELECTOR, selector)
                    if slider:
                        gap_x = self.captcha_solver.find_gap_position(
                            background_path="",  # 需要保存背景图
                            order_string=None
                        )
                        
                        self.captcha_solver.slide_to_position(
                            self.driver, selector, gap_x
                        )
                        
                        time.sleep(2)
                        return
                except Exception:
                    continue
            
            logger.warning("未找到滑块元素")
            
        except Exception as e:
            logger.error(f"处理验证码失败: {e}")
    
    def search_products(self, keyword: str, max_pages: int = 3) -> List[Dict]:
        """
        搜索商品
        
        参数:
            keyword: 搜索关键词
            max_pages: 最大页数
            
        返回:
            商品列表
        """
        all_products = []
        
        if self.use_api:
            return self._search_via_api(keyword, max_pages)
        
        try:
            search_url = f"https://search.suning.com/{keyword}/"
            
            self.rate_limiter.wait_if_needed()
            self.driver.get(search_url)
            self.rate_limiter.record_request()
            
            time.sleep(PoissonDelay.next_interval())
            
            SuningScrollController.random_scroll(self.driver)
            
            if self._check_captcha():
                self._handle_captcha()
            
            for page in range(1, max_pages + 1):
                logger.info(f"正在抓取苏宁第 {page} 页...")
                
                products = self._parse_search_page()
                all_products.extend(products)
                
                for product in products:
                    self._save_product(product)
                
                if page < max_pages:
                    if not self._next_page():
                        break
                    
                    self.rate_limiter.wait_if_needed()
                    self.rate_limiter.record_request()
                    
                    if self._check_captcha():
                        self._handle_captcha()
        
        except Exception as e:
            logger.error(f"苏宁搜索失败: {e}")
        
        return all_products
    
    def _search_via_api(self, keyword: str, max_pages: int = 3) -> List[Dict]:
        """
        通过联盟API搜索
        
        参数:
            keyword: 搜索关键词
            max_pages: 最大页数
            
        返回:
            商品列表
        """
        all_products = []
        
        try:
            for page in range(1, max_pages + 1):
                logger.info(f"通过API搜索苏宁第 {page} 页...")
                
                self.rate_limiter.wait_if_needed()
                
                response = self.union_api.search_commodity(keyword, page_no=page)
                self.rate_limiter.record_request()
                
                if response:
                    products = self.union_api.parse_commodity_response(response)
                    
                    for product in products:
                        product['platform'] = self.platform
                        self._save_product(product)
                    
                    all_products.extend(products)
                
                time.sleep(PoissonDelay.next_interval())
        
        except Exception as e:
            logger.error(f"API搜索失败: {e}")
        
        return all_products
    
    def _parse_search_page(self) -> List[Dict]:
        """解析搜索页面"""
        products = []
        
        try:
            self.wait.until(EC.presence_of_element_located(
                (By.XPATH, "//div[contains(@class, 'product-box') or contains(@class, 'item')]")
            ))
            
            items = self.driver.find_elements(
                By.XPATH, "//div[contains(@class, 'product-box') or contains(@class, 'res-info')]"
            )
            
            for item in items[:10]:
                try:
                    product = self._parse_item(item)
                    if product:
                        products.append(product)
                except Exception as e:
                    logger.warning(f"解析苏宁商品失败: {e}")
        
        except Exception as e:
            logger.error(f"解析苏宁搜索页失败: {e}")
        
        return products
    
    def _parse_item(self, item) -> Optional[Dict]:
        """解析商品项"""
        product = {
            'platform': self.platform,
            'product_id': '',
            'title': '',
            'main_image': '',
            'price': 0,
            'original_price': None,
            'discount': None,
            'sales_volume': '',
            'good_rate': '',
            'shop_name': '',
            'product_url': ''
        }
        
        try:
            try:
                link_element = item.find_element(
                    By.XPATH, ".//a[contains(@class, 'sell-point') or contains(@class, 'title')]"
                )
                product['product_url'] = link_element.get_attribute('href')
                
                id_match = re.search(r'/(\d+)\.html', product['product_url'])
                if id_match:
                    product['product_id'] = id_match.group(1)
            except Exception:
                pass
            
            if not product['product_id']:
                try:
                    product_id = item.get_attribute('data-pid') or item.get_attribute('data-product-id')
                    if product_id:
                        product['product_id'] = product_id
                except Exception:
                    pass
            
            if not product['product_id']:
                return None
            
            try:
                title_selectors = [
                    ".//a[contains(@class, 'sell-point')]",
                    ".//*[contains(@class, 'title')]",
                    ".//div[@class='title-selling-point']"
                ]
                for selector in title_selectors:
                    try:
                        title_element = item.find_element(By.XPATH, selector)
                        product['title'] = title_element.text.strip()
                        if product['title']:
                            break
                    except Exception:
                        continue
            except Exception:
                pass
            
            try:
                img_element = item.find_element(By.XPATH, ".//img")
                src = img_element.get_attribute('src') or img_element.get_attribute('data-src')
                if src:
                    if src.startswith('//'):
                        src = 'https:' + src
                    product['main_image'] = src
            except Exception:
                pass
            
            try:
                price_element = item.find_element(By.XPATH, ".//*[contains(@class, 'price')]//em")
                price_text = price_element.text.strip()
                price_match = re.search(r'[\d.]+', price_text)
                if price_match:
                    product['price'] = float(price_match.group())
            except Exception:
                pass
            
            try:
                sales_element = item.find_element(
                    By.XPATH, ".//*[contains(@class, 'evaluate') or contains(@class, 'sales')]"
                )
                product['sales_volume'] = sales_element.text.strip()
            except Exception:
                pass
            
            try:
                shop_element = item.find_element(
                    By.XPATH, ".//*[contains(@class, 'store') or contains(@class, 'shop')]"
                )
                product['shop_name'] = shop_element.text.strip()
            except Exception:
                pass
            
            if not product['product_url']:
                product['product_url'] = f"https://product.suning.com/{product['product_id']}.html"
            
            return product
        
        except Exception as e:
            logger.warning(f"解析苏宁商品元素失败: {e}")
            return None
    
    def _next_page(self) -> bool:
        """翻页"""
        try:
            next_selectors = [
                "//a[contains(@class, 'next')]",
                "//*[contains(text(), '下一页')]"
            ]
            
            next_btn = None
            for selector in next_selectors:
                try:
                    next_btn = self.driver.find_element(By.XPATH, selector)
                    if next_btn:
                        break
                except Exception:
                    continue
            
            if next_btn:
                BezierMouseTracker.move_to(
                    next_btn.location['x'] + next_btn.size['width'] // 2,
                    next_btn.location['y'] + next_btn.size['height'] // 2
                )
                
                next_btn.click()
                time.sleep(5)
                return True
        
        except Exception as e:
            logger.error(f"苏宁翻页失败: {e}")
        
        return False
    
    def _save_product(self, product: Dict):
        """保存商品"""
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
                'price': product['price'],
                'original_price': product.get('original_price'),
                'discount': product.get('discount'),
                'sales_volume': product.get('sales_volume', ''),
                'good_rate': product.get('good_rate', '')
            }
            
            product_id = db.insert_product(product_data)
            if product_id:
                db.insert_price_history(product_id, price_data)
                logger.info(f"已保存苏宁商品: {product['title'][:30]}...")
        
        except Exception as e:
            logger.error(f"保存苏宁商品失败: {e}")
    
    def get_product_detail(self, product_id: str) -> Optional[Dict]:
        """
        获取商品详情
        
        参数:
            product_id: 商品ID
            
        返回:
            商品详情
        """
        try:
            url = f"https://product.suning.com/{product_id}.html"
            
            self.rate_limiter.wait_if_needed()
            self.driver.get(url)
            self.rate_limiter.record_request()
            
            time.sleep(PoissonDelay.next_interval())
            
            SuningScrollController.random_scroll(self.driver)
            
            if self._check_captcha():
                self._handle_captcha()
            
            detail = {
                'product_id': product_id,
                'platform': self.platform,
                'title': '',
                'price': 0,
                'original_price': None,
                'main_image': '',
                'shop_name': '',
                'product_url': url,
            }
            
            try:
                title_element = self.driver.find_element(
                    By.XPATH, "//h1[contains(@class, 'title') or contains(@class, 'prod-name')]"
                )
                detail['title'] = title_element.text.strip()
            except Exception:
                pass
            
            try:
                price_element = self.driver.find_element(
                    By.XPATH, "//*[contains(@class, 'price')]//em"
                )
                price_text = price_element.text.strip()
                price_match = re.search(r'[\d.]+', price_text)
                if price_match:
                    detail['price'] = float(price_match.group())
            except Exception:
                pass
            
            try:
                img_element = self.driver.find_element(
                    By.XPATH, "//div[contains(@class, 'preview')]//img"
                )
                src = img_element.get_attribute('src')
                if src:
                    detail['main_image'] = src
            except Exception:
                pass
            
            try:
                shop_element = self.driver.find_element(
                    By.XPATH, "//*[contains(@class, 'shop') or contains(@class, 'store')]//a"
                )
                detail['shop_name'] = shop_element.text.strip()
            except Exception:
                pass
            
            return detail
            
        except Exception as e:
            logger.error(f"获取商品详情失败: {e}")
            return None


class SuningCookieCollector:
    """
    苏宁Cookie收集器
    
    通过小号扫码登录获取Cookie
    """
    
    def __init__(self):
        self.cookie_store = SuningEncryptedCookieStore()
    
    def collect_via_qrcode(self, timeout: int = 120) -> bool:
        """
        通过扫码收集Cookie
        
        参数:
            timeout: 超时时间（秒）
            
        返回:
            是否成功
        """
        try:
            options = SuningEdgeBrowserConfig.get_options(headless=False)
            driver = SuningEdgeBrowserConfig.create_driver(options=options)
            
            try:
                driver.get("https://passport.suning.com/")
                
                logger.info(f"请在 {timeout} 秒内扫码登录...")
                
                login_selectors = [
                    "//div[contains(@class, 'login-success')]",
                    "//*[contains(@class, 'user-info')]",
                ]
                
                start_time = time.time()
                logged_in = False
                
                while time.time() - start_time < timeout:
                    for selector in login_selectors:
                        try:
                            elements = driver.find_elements(By.XPATH, selector)
                            if elements:
                                logged_in = True
                                break
                        except Exception:
                            pass
                    
                    if logged_in:
                        break
                    
                    time.sleep(2)
                
                if logged_in:
                    driver.get("https://www.suning.com/")
                    time.sleep(3)
                    
                    cookies = []
                    for cookie in driver.get_cookies():
                        if cookie.get('domain', '').endswith('.suning.com'):
                            cookies.append({
                                'name': cookie.get('name', ''),
                                'value': cookie.get('value', ''),
                                'domain': '.suning.com',
                                'path': cookie.get('path', '/'),
                                'secure': True,
                                'sameSite': 'Lax'
                            })
                    
                    if cookies:
                        self.cookie_store.save_cookies(cookies)
                        logger.info(f"成功保存 {len(cookies)} 个Cookie")
                        return True
                else:
                    logger.warning("扫码超时")
                    return False
                    
            finally:
                driver.quit()
                
        except Exception as e:
            logger.error(f"收集Cookie失败: {e}")
            return False


if __name__ == "__main__":
    spider = SuningSpiderEdge(headless=False, use_api=False)
    try:
        spider.start()
        products = spider.search_products("iPhone 15", max_pages=2)
        print(f"共获取 {len(products)} 个苏宁商品")
        
        if products:
            detail = spider.get_product_detail(products[0]['product_id'])
            if detail:
                print(f"商品详情: {detail}")
    finally:
        spider.close()

