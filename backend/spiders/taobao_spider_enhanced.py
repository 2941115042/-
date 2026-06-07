"""
淘宝爬虫增强版 - 集成Sign加密和字体反爬解析
============================================

本模块实现了完整的淘宝商品数据采集，包括：
1. Sign签名生成 - 用于API请求验证
2. WOFF字体解析 - 解码被混淆的价格信息
3. Selenium动态渲染 - 处理JavaScript加载
4. 智能反爬策略 - 随机延迟、模拟操作等

使用方法：
    spider = TaobaoSpiderEnhanced()
    spider.start()
    products = spider.search_products("iPhone 15")
    spider.close()
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import time
import json
import re
import hashlib
from typing import List, Dict, Optional
from datetime import datetime
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains
from selenium.common.exceptions import TimeoutException, NoSuchElementException

from utils.anti_crawler import anti_crawler
from utils.taobao_sign import TaobaoSignGenerator, TaobaoTokenManager
from utils.woff_parser import TaobaoFontAntiCrawler, WOFFParser
from models.database import db


class TaobaoSpiderEnhanced:
    """
    淘宝爬虫增强版
    
    集成了完整的反爬策略，包括：
    - Sign签名生成
    - WOFF字体解析
    - 智能请求延迟
    - 模拟真人操作
    """
    
    # 淘宝API端点
    API_ENDPOINTS = {
        'search': 'https://h5api.m.taobao.com/h5/mtop.taobao.search.search/1.0/',
        'detail': 'https://h5api.m.taobao.com/h5/mtop.taobao.detail/1.0/',
        'recommend': 'https://h5api.m.taobao.com/h5/mtop.taobao.recommend.recommend/1.0/',
    }
    
    # 搜索页URL模板
    SEARCH_URL = "https://s.taobao.com/search?q={keyword}"
    
    # 商品详情页URL模板
    ITEM_URL = "https://item.taobao.com/item.htm?id={item_id}"
    
    def __init__(self):
        """初始化增强版淘宝爬虫"""
        self.platform = 'taobao'
        self.driver = None
        self.wait = None
        
        # Sign签名生成器
        self.sign_generator = TaobaoSignGenerator()
        
        # Token管理器
        self.token_manager = TaobaoTokenManager()
        
        # 字体反爬处理器
        self.font_anti_crawler = TaobaoFontAntiCrawler()
        
        # 当前页面的字体解析器
        self.current_font_parser: Optional[WOFFParser] = None
        
        # 请求统计
        self.request_count = 0
        self.success_count = 0
        self.fail_count = 0
    
    def start(self):
        """
        启动爬虫
        
        初始化WebDriver和相关组件
        """
        # 获取随机代理
        proxy = anti_crawler.get_random_proxy()
        
        # 初始化WebDriver
        self.driver = anti_crawler.get_chrome_driver(proxy=proxy)
        self.wait = WebDriverWait(self.driver, 20)
        
        print("✅ 淘宝爬虫增强版已启动")
        print(f"   - Sign签名: 已启用")
        print(f"   - 字体解析: 已启用")
        print(f"   - 代理: {'已配置' if proxy else '未配置'}")
    
    def close(self):
        """
        关闭爬虫
        
        释放所有资源
        """
        if self.driver:
            self.driver.quit()
            self.driver = None
        
        print(f"\n📊 爬虫统计:")
        print(f"   - 总请求: {self.request_count}")
        print(f"   - 成功: {self.success_count}")
        print(f"   - 失败: {self.fail_count}")
    
    def _init_token(self) -> bool:
        """
        初始化Token
        
        访问淘宝首页获取_m_h5_tk token
        
        返回:
            是否成功获取token
        """
        print("\n🔑 正在获取Token...")
        
        try:
            # 访问淘宝首页
            self.driver.get("https://www.taobao.com")
            time.sleep(3)
            
            # 执行一些模拟操作
            anti_crawler.random_mouse_movement(self.driver)
            anti_crawler.random_scroll(self.driver)
            
            # 获取Cookie
            cookies = self.driver.get_cookies()
            cookie_str = '; '.join([f"{c['name']}={c['value']}" for c in cookies])
            
            # 提取token
            if self.sign_generator.set_token_from_cookie(cookie_str):
                print(f"✅ Token获取成功: {self.sign_generator.token[:20]}...")
                return True
            else:
                print("⚠️ Token获取失败，将尝试使用无token模式")
                return False
                
        except Exception as e:
            print(f"❌ Token初始化失败: {e}")
            return False
    
    def _extract_font_and_build_mapping(self) -> bool:
        """
        提取当前页面的字体并建立映射
        
        这是字体反爬的核心步骤
        
        返回:
            是否成功解析字体
        """
        try:
            # 获取页面源码
            html_content = self.driver.page_source
            
            # 尝试提取并解析字体
            parser = self.font_anti_crawler.get_parser_for_page(html_content)
            
            if parser:
                self.current_font_parser = parser
                print("✅ 字体解析成功")
                return True
            else:
                print("⚠️ 未检测到自定义字体或解析失败")
                return False
                
        except Exception as e:
            print(f"⚠️ 字体解析异常: {e}")
            return False
    
    def _decode_price_text(self, price_text: str) -> Optional[float]:
        """
        解码价格文本
        
        使用字体解析器解码被混淆的价格
        
        参数:
            price_text: 原始价格文本
            
        返回:
            解码后的价格数值
        """
        if not price_text:
            return None
        
        # 方法1：使用字体解析器解码
        if self.current_font_parser:
            decoded = self.current_font_parser.decode_price(price_text)
            if decoded is not None:
                return decoded
        
        # 方法2：正则提取数字（后备方案）
        try:
            # 移除货币符号
            clean_text = re.sub(r'[¥￥$€£]', '', price_text)
            # 提取数字
            numbers = re.findall(r'[\d.]+', clean_text)
            if numbers:
                return float(numbers[0])
        except (ValueError, IndexError):
            pass
        
        return None
    
    def search_products(self, keyword: str, max_pages: int = 3) -> List[Dict]:
        """
        搜索淘宝商品
        
        参数:
            keyword: 搜索关键词
            max_pages: 最大抓取页数
            
        返回:
            商品信息列表
        """
        all_products = []
        
        print(f"\n{'='*60}")
        print(f"🔍 开始搜索: {keyword}")
        print(f"{'='*60}")
        
        try:
            # 初始化Token
            self._init_token()
            
            # 构建搜索URL
            search_url = self.SEARCH_URL.format(keyword=keyword)
            
            print(f"\n📡 访问搜索页...")
            self.driver.get(search_url)
            time.sleep(5)
            
            # 模拟真人操作
            anti_crawler.random_mouse_movement(self.driver)
            
            # 检查是否需要登录
            if self._need_login():
                print("\n⚠️ 检测到登录页面")
                print("请在浏览器中手动登录，登录后爬虫将自动继续...")
                time.sleep(30)  # 等待手动登录
            
            # 提取字体并建立映射
            self._extract_font_and_build_mapping()
            
            # 逐页抓取
            for page in range(1, max_pages + 1):
                print(f"\n📄 正在抓取第 {page}/{max_pages} 页...")
                
                self.request_count += 1
                
                # 随机滚动
                anti_crawler.random_scroll(self.driver)
                
                # 解析商品
                products = self._parse_search_page()
                
                if products:
                    all_products.extend(products)
                    self.success_count += 1
                    
                    # 保存到数据库
                    for product in products:
                        self._save_product(product)
                else:
                    self.fail_count += 1
                    print("⚠️ 当前页未获取到商品")
                
                # 翻页
                if page < max_pages:
                    if self._next_page():
                        # 随机延迟
                        anti_crawler.random_delay()
                    else:
                        print("⚠️ 无法翻到下一页")
                        break
            
            print(f"\n✅ 搜索完成，共获取 {len(all_products)} 个商品")
            
        except Exception as e:
            print(f"❌ 搜索失败: {e}")
            import traceback
            traceback.print_exc()
        
        return all_products
    
    def _need_login(self) -> bool:
        """
        检查是否需要登录
        
        返回:
            是否需要登录
        """
        try:
            # 检查URL是否跳转到登录页
            current_url = self.driver.current_url
            if 'login' in current_url.lower():
                return True
            
            # 检查页面中是否有登录相关元素
            login_selectors = [
                "//input[@type='password']",
                "//*[contains(text(), '登录')]",
                "//*[contains(@class, 'login')]",
            ]
            
            for selector in login_selectors:
                try:
                    elements = self.driver.find_elements(By.XPATH, selector)
                    if elements:
                        return True
                except Exception:
                    continue
            
            return False
            
        except Exception:
            return False
    
    def _parse_search_page(self) -> List[Dict]:
        """
        解析搜索结果页
        
        返回:
            商品列表
        """
        products = []
        
        try:
            # 等待商品列表加载
            # 淘宝页面结构经常变化，需要尝试多种选择器
            item_selectors = [
                "//div[contains(@class, 'Item--root')]",
                "//div[contains(@class, 'm-item')]",
                "//div[contains(@class, 'item J_MouserOnverReq')]",
                "//div[@data-item]",
                "//div[contains(@class, 'Card--root')]",
            ]
            
            items = []
            for selector in item_selectors:
                try:
                    self.wait.until(
                        EC.presence_of_element_located((By.XPATH, selector))
                    )
                    items = self.driver.find_elements(By.XPATH, selector)
                    if items:
                        print(f"   找到 {len(items)} 个商品元素")
                        break
                except TimeoutException:
                    continue
            
            if not items:
                print("   ⚠️ 未找到商品元素，尝试其他方法...")
                # 尝试等待更长时间
                time.sleep(3)
                items = self.driver.find_elements(By.XPATH, "//div[contains(@class, 'item')]")
            
            # 解析每个商品
            for i, item in enumerate(items[:15]):  # 限制每页15个
                try:
                    product = self._parse_item(item)
                    if product and product.get('product_id'):
                        products.append(product)
                        print(f"   [{i+1}] {product['title'][:40]}... - ¥{product.get('price', 'N/A')}")
                except Exception as e:
                    continue
            
        except Exception as e:
            print(f"   ❌ 解析页面失败: {e}")
        
        return products
    
    def _parse_item(self, item) -> Optional[Dict]:
        """
        解析单个商品元素
        
        参数:
            item: Selenium WebElement
            
        返回:
            商品信息字典
        """
        product = {
            'platform': self.platform,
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
            # 1. 提取商品ID和链接
            product['product_id'], product['product_url'] = self._extract_item_id_and_url(item)
            
            if not product['product_id']:
                return None
            
            # 2. 提取标题
            product['title'] = self._extract_title(item)
            
            # 3. 提取主图
            product['main_image'] = self._extract_main_image(item)
            
            # 4. 提取价格（使用字体解码）
            product['price'] = self._extract_price(item)
            
            # 5. 提取原价
            product['original_price'] = self._extract_original_price(item)
            
            # 6. 计算优惠
            if product['original_price'] and product['price']:
                product['discount'] = product['original_price'] - product['price']
            
            # 7. 提取销量
            product['sales_volume'] = self._extract_sales(item)
            
            # 8. 提取店铺名
            product['shop_name'] = self._extract_shop_name(item)
            
            return product
            
        except Exception as e:
            return None
    
    def _extract_item_id_and_url(self, item) -> tuple:
        """
        提取商品ID和URL
        
        参数:
            item: 商品元素
            
        返回:
            (product_id, product_url) 元组
        """
        product_id = None
        product_url = None
        
        # 方法1：从链接属性提取
        link_selectors = [
            ".//a[contains(@class, 'title')]",
            ".//a[contains(@class, 'ItemCard--title')]",
            ".//a[@data-nid]",
            ".//a[contains(@href, 'item.taobao.com')]",
            ".//a[contains(@href, 'detail.tmall.com')]",
        ]
        
        for selector in link_selectors:
            try:
                link = item.find_element(By.XPATH, selector)
                product_url = link.get_attribute('href')
                
                # 从属性获取ID
                nid = link.get_attribute('data-nid')
                if nid:
                    product_id = nid
                    break
                
                # 从URL提取ID
                if product_url:
                    id_match = re.search(r'[?&]id=(\d+)', product_url)
                    if id_match:
                        product_id = id_match.group(1)
                        break
            except NoSuchElementException:
                continue
        
        # 方法2：从元素属性提取
        if not product_id:
            try:
                product_id = item.get_attribute('data-nid') or item.get_attribute('data-item-id')
            except Exception:
                pass
        
        # 方法3：从内部任何链接提取
        if not product_id:
            try:
                any_link = item.find_element(By.XPATH, ".//a[@href]")
                href = any_link.get_attribute('href')
                if href and 'id=' in href:
                    id_match = re.search(r'[?&]id=(\d+)', href)
                    if id_match:
                        product_id = id_match.group(1)
                        product_url = href
            except Exception:
                pass
        
        return product_id, product_url
    
    def _extract_title(self, item) -> str:
        """提取商品标题"""
        title_selectors = [
            ".//*[contains(@class, 'title')]",
            ".//*[contains(@class, 'ItemCard--title')]",
            ".//h3",
            ".//div[contains(@class, 'name')]",
        ]
        
        for selector in title_selectors:
            try:
                title_elem = item.find_element(By.XPATH, selector)
                title = title_elem.text.strip()
                if title:
                    return title
            except NoSuchElementException:
                continue
        
        return ""
    
    def _extract_main_image(self, item) -> str:
        """提取主图URL"""
        try:
            img = item.find_element(By.XPATH, ".//img")
            src = img.get_attribute('src') or img.get_attribute('data-src')
            if src:
                if src.startswith('//'):
                    src = 'https:' + src
                return src
        except NoSuchElementException:
            pass
        
        return ""
    
    def _extract_price(self, item) -> Optional[float]:
        """
        提取价格（支持字体解码）
        
        这是字体反爬的核心应用
        """
        price_selectors = [
            ".//*[contains(@class, 'price')]",
            ".//*[contains(@class, 'Price--price')]",
            ".//*[contains(@class, 'current-price')]",
        ]
        
        for selector in price_selectors:
            try:
                price_elem = item.find_element(By.XPATH, selector)
                price_text = price_elem.text.strip()
                
                # 使用字体解码器解码价格
                price = self._decode_price_text(price_text)
                if price is not None:
                    return price
                    
            except NoSuchElementException:
                continue
        
        return None
    
    def _extract_original_price(self, item) -> Optional[float]:
        """提取原价"""
        original_price_selectors = [
            ".//*[contains(@class, 'originalPrice')]",
            ".//*[contains(@class, 'originPrice')]",
            ".//*[contains(@class, 'old-price')]",
        ]
        
        for selector in original_price_selectors:
            try:
                price_elem = item.find_element(By.XPATH, selector)
                price_text = price_elem.text.strip()
                return self._decode_price_text(price_text)
            except NoSuchElementException:
                continue
        
        return None
    
    def _extract_sales(self, item) -> str:
        """提取销量"""
        sales_selectors = [
            ".//*[contains(@class, 'deal-cnt')]",
            ".//*[contains(@class, 'sales')]",
            ".//*[contains(@class, 'SalePoint')]",
        ]
        
        for selector in sales_selectors:
            try:
                sales_elem = item.find_element(By.XPATH, selector)
                return sales_elem.text.strip()
            except NoSuchElementException:
                continue
        
        return ""
    
    def _extract_shop_name(self, item) -> str:
        """提取店铺名"""
        shop_selectors = [
            ".//*[contains(@class, 'shop')]//a",
            ".//*[contains(@class, 'ShopInfo')]//a",
            ".//*[contains(@class, 'store')]//a",
        ]
        
        for selector in shop_selectors:
            try:
                shop_elem = item.find_element(By.XPATH, selector)
                return shop_elem.text.strip()
            except NoSuchElementException:
                continue
        
        return ""
    
    def _next_page(self) -> bool:
        """
        翻到下一页
        
        返回:
            是否成功翻页
        """
        next_selectors = [
            "//a[contains(@class, 'next') and not(contains(@class, 'disabled'))]",
            "//li[contains(@class, 'next')]//a",
            "//a[contains(text(), '下一页')]",
            "//button[contains(text(), '下一页')]",
        ]
        
        for selector in next_selectors:
            try:
                next_btn = self.driver.find_element(By.XPATH, selector)
                if next_btn.is_displayed() and next_btn.is_enabled():
                    # 模拟鼠标移动
                    anti_crawler.random_mouse_movement(self.driver)
                    time.sleep(1)
                    
                    # 点击
                    next_btn.click()
                    time.sleep(5)
                    
                    # 重新提取字体
                    self._extract_font_and_build_mapping()
                    
                    return True
            except NoSuchElementException:
                continue
            except Exception as e:
                continue
        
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
        except Exception as e:
            print(f"   ⚠️ 保存商品失败: {e}")
    
    def get_product_detail(self, item_id: str) -> Optional[Dict]:
        """
        获取商品详情
        
        参数:
            item_id: 商品ID
            
        返回:
            商品详细信息
        """
        detail_url = self.ITEM_URL.format(item_id=item_id)
        
        print(f"\n📦 获取商品详情: {item_id}")
        
        try:
            self.driver.get(detail_url)
            time.sleep(5)
            
            # 模拟操作
            anti_crawler.random_mouse_movement(self.driver)
            anti_crawler.random_scroll(self.driver)
            
            # 提取字体
            self._extract_font_and_build_mapping()
            
            # 解析详情页
            return self._parse_detail_page(item_id, detail_url)
            
        except Exception as e:
            print(f"❌ 获取详情失败: {e}")
            return None
    
    def _parse_detail_page(self, item_id: str, product_url: str) -> Optional[Dict]:
        """解析商品详情页"""
        product = {
            'platform': self.platform,
            'product_id': item_id,
            'title': '',
            'main_image': '',
            'price': None,
            'original_price': None,
            'shop_name': '',
            'product_url': product_url
        }
        
        try:
            # 提取标题
            title_selectors = [
                "//h1[contains(@class, 'ItemHeader--mainTitle')]",
                "//h1[contains(@class, 'title')]",
                "//h1",
            ]
            for selector in title_selectors:
                try:
                    title_elem = self.driver.find_element(By.XPATH, selector)
                    product['title'] = title_elem.text.strip()
                    if product['title']:
                        break
                except Exception:
                    continue
            
            # 提取价格
            price_selectors = [
                "//*[contains(@class, 'Price--priceText')]",
                "//*[contains(@class, 'price')]",
            ]
            for selector in price_selectors:
                try:
                    price_elem = self.driver.find_element(By.XPATH, selector)
                    product['price'] = self._decode_price_text(price_elem.text)
                    if product['price']:
                        break
                except Exception:
                    continue
            
            # 提取店铺名
            shop_selectors = [
                "//*[contains(@class, 'ShopHeader--shopName')]//a",
                "//*[contains(@class, 'shop-name')]//a",
            ]
            for selector in shop_selectors:
                try:
                    shop_elem = self.driver.find_element(By.XPATH, selector)
                    product['shop_name'] = shop_elem.text.strip()
                    if product['shop_name']:
                        break
                except Exception:
                    continue
            
            # 提取主图
            try:
                img = self.driver.find_element(By.XPATH, "//img[contains(@class, 'main-image') or @id='J_ImgBooth']")
                src = img.get_attribute('src')
                if src and src.startswith('//'):
                    src = 'https:' + src
                product['main_image'] = src
            except Exception:
                pass
            
            return product
            
        except Exception as e:
            print(f"   ⚠️ 解析详情页失败: {e}")
            return None


# 主程序入口
if __name__ == "__main__":
    print("=" * 60)
    print("淘宝爬虫增强版 - 集成Sign加密和字体反爬解析")
    print("=" * 60)
    
    # 创建爬虫实例
    spider = TaobaoSpiderEnhanced()
    
    try:
        # 启动爬虫
        spider.start()
        
        # 搜索商品
        keyword = "iPhone 15"
        products = spider.search_products(keyword, max_pages=2)
        
        print(f"\n{'='*60}")
        print(f"✅ 抓取完成！共获取 {len(products)} 个商品")
        print(f"{'='*60}")
        
    except KeyboardInterrupt:
        print("\n\n⚠️ 用户中断")
    except Exception as e:
        print(f"\n❌ 程序异常: {e}")
        import traceback
        traceback.print_exc()
    finally:
        # 关闭爬虫
        spider.close()

