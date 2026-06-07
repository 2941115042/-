import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import time
import json
import re
from typing import List, Dict, Optional
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from utils.anti_crawler import anti_crawler, font_anti_crawler
from models.database import db


class TaobaoSpider:
    """淘宝爬虫类：负责淘宝商品数据的抓取"""
    
    def __init__(self):
        """初始化淘宝爬虫"""
        self.platform = 'taobao'
        self.driver = None
        self.wait = None
    
    def start(self):
        """启动爬虫：初始化WebDriver"""
        # 获取随机代理（如果有）
        proxy = anti_crawler.get_random_proxy()
        
        # 初始化WebDriver
        self.driver = anti_crawler.get_chrome_driver(proxy=proxy)
        self.wait = WebDriverWait(self.driver, 20)
    
    def close(self):
        """关闭爬虫：释放WebDriver资源"""
        if self.driver:
            self.driver.quit()
            self.driver = None
    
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
        
        try:
            # 访问淘宝搜索页
            search_url = f"https://s.taobao.com/search?q={keyword}"
            self.driver.get(search_url)
            
            # 等待页面加载
            time.sleep(5)
            
            # 随机鼠标移动
            anti_crawler.random_mouse_movement(self.driver)
            
            # 检查是否需要登录
            if self._need_login():
                print("需要登录，请手动登录后继续...")
                time.sleep(30)  # 给时间手动登录
            
            for page in range(1, max_pages + 1):
                print(f"正在抓取第 {page} 页...")
                
                # 随机滚动页面
                anti_crawler.random_scroll(self.driver)
                
                # 解析当前页商品
                products = self._parse_search_page()
                all_products.extend(products)
                
                # 保存到数据库
                for product in products:
                    self._save_product(product)
                
                # 翻页
                if page < max_pages:
                    if not self._next_page():
                        break
                    
                    # 随机延迟
                    anti_crawler.random_delay()
        
        except Exception as e:
            print(f"搜索商品失败: {e}")
        
        return all_products
    
    def _need_login(self) -> bool:
        """
        检查是否需要登录
        
        返回:
            是否需要登录
        """
        try:
            # 检查是否有登录相关元素
            login_elements = self.driver.find_elements(By.XPATH, "//*[contains(text(), '登录') or contains(@id, 'login')]")
            return len(login_elements) > 0
        except Exception:
            return False
    
    def _parse_search_page(self) -> List[Dict]:
        """
        解析淘宝搜索结果页
        
        返回:
            商品列表
        """
        products = []
        
        try:
            # 等待商品列表加载
            self.wait.until(EC.presence_of_element_located((By.XPATH, "//div[contains(@class, 'Item--root') or contains(@class, 'item')]")))
            
            # 获取商品元素
            # 淘宝搜索结果页有多种布局，需要尝试多种选择器
            item_selectors = [
                "//div[contains(@class, 'Item--root')]",
                "//div[contains(@class, 'm-item')]",
                "//div[contains(@class, 'item J_MouserOnverReq')]",
                "//div[@data-item]"
            ]
            
            items = []
            for selector in item_selectors:
                items = self.driver.find_elements(By.XPATH, selector)
                if items:
                    break
            
            for item in items[:10]:  # 限制每页10个，避免过长
                try:
                    product = self._parse_item(item)
                    if product:
                        products.append(product)
                except Exception as e:
                    print(f"解析商品失败: {e}")
                    continue
        
        except Exception as e:
            print(f"解析搜索页失败: {e}")
        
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
            'price': 0,
            'original_price': None,
            'discount': None,
            'sales_volume': '',
            'good_rate': '',
            'shop_name': '',
            'product_url': ''
        }
        
        try:
            # 提取商品链接和ID
            try:
                link_element = item.find_element(By.XPATH, ".//a[contains(@class, 'ItemCard--title') or contains(@class, 'title') or @data-nid]")
                product['product_url'] = link_element.get_attribute('href')
                
                # 从链接或属性中提取商品ID
                nid = link_element.get_attribute('data-nid')
                if nid:
                    product['product_id'] = nid
                else:
                    # 从URL中提取ID
                    id_match = re.search(r'id=(\d+)', product['product_url'])
                    if id_match:
                        product['product_id'] = id_match.group(1)
            except Exception:
                pass
            
            if not product['product_id']:
                # 尝试其他方式获取ID
                try:
                    nid = item.get_attribute('data-nid') or item.get_attribute('data-item')
                    if nid:
                        product['product_id'] = nid
                except Exception:
                    pass
            
            if not product['product_id']:
                return None
            
            # 提取标题
            try:
                title_element = item.find_element(By.XPATH, ".//*[contains(@class, 'title') or contains(@class, 'ItemCard--title')]")
                product['title'] = title_element.text.strip()
            except Exception:
                pass
            
            # 提取主图
            try:
                img_element = item.find_element(By.XPATH, ".//img[contains(@class, 'img') or contains(@class, 'J_ItemImg')]")
                src = img_element.get_attribute('src') or img_element.get_attribute('data-src')
                if src:
                    if src.startswith('//'):
                        src = 'https:' + src
                    product['main_image'] = src
            except Exception:
                pass
            
            # 提取价格
            try:
                price_element = item.find_element(By.XPATH, ".//*[contains(@class, 'price') or contains(@class, 'Price--price')]")
                # 使用字体反爬工具解码价格
                price_text = price_element.text.strip()
                # 提取数字
                price_match = re.search(r'[\d.]+', price_text)
                if price_match:
                    product['price'] = float(price_match.group())
            except Exception:
                pass
            
            # 提取原价（如果有）
            try:
                original_price_element = item.find_element(By.XPATH, ".//*[contains(@class, 'originalPrice') or contains(@class, 'originPrice')]")
                original_price_text = original_price_element.text.strip()
                original_price_match = re.search(r'[\d.]+', original_price_text)
                if original_price_match:
                    product['original_price'] = float(original_price_match.group())
                    
                    # 计算优惠
                    if product['original_price'] and product['price']:
                        product['discount'] = product['original_price'] - product['price']
            except Exception:
                pass
            
            # 提取销量
            try:
                sales_element = item.find_element(By.XPATH, ".//*[contains(@class, 'deal-cnt') or contains(@class, 'sales') or contains(@class, 'SalePoint--salePoint')]")
                product['sales_volume'] = sales_element.text.strip()
            except Exception:
                pass
            
            # 提取店铺名
            try:
                shop_element = item.find_element(By.XPATH, ".//*[contains(@class, 'shop') or contains(@class, 'ShopInfo--shopName')]//a")
                product['shop_name'] = shop_element.text.strip()
            except Exception:
                pass
            
            # 补全商品链接（如果缺失）
            if not product['product_url'] and product['product_id']:
                product['product_url'] = f"https://item.taobao.com/item.htm?id={product['product_id']}"
            
            return product
        
        except Exception as e:
            print(f"解析商品元素失败: {e}")
            return None
    
    def _next_page(self) -> bool:
        """
        翻到下一页
        
        返回:
            是否成功翻页
        """
        try:
            # 查找下一页按钮
            next_selectors = [
                "//*[contains(@class, 'next') and contains(@class, 'page')]//a",
                "//li[@class='item next']//a",
                "//a[contains(@class, 'J_Ajax') and contains(text(), '下一页')]",
                "//button[contains(text(), '下一页')]"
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
                # 随机鼠标移动到按钮位置
                anti_crawler.random_mouse_movement(self.driver)
                time.sleep(1)
                
                # 点击
                next_btn.click()
                
                # 等待页面加载
                time.sleep(5)
                
                return True
            else:
                print("找不到下一页按钮")
                return False
        
        except Exception as e:
            print(f"翻页失败: {e}")
            return False
    
    def _save_product(self, product: Dict) -> None:
        """
        保存商品到数据库
        
        参数:
            product: 商品信息字典
        """
        try:
            # 分离商品基础信息和价格信息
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
            
            # 保存商品基础信息
            product_id = db.insert_product(product_data)
            
            if product_id:
                # 保存价格历史
                db.insert_price_history(product_id, price_data)
                print(f"已保存商品: {product['title'][:30]}...")
        
        except Exception as e:
            print(f"保存商品失败: {e}")
    
    def get_product_detail(self, item_id: str) -> Optional[Dict]:
        """
        获取商品详情页信息
        
        参数:
            item_id: 淘宝商品ID
        
        返回:
            商品详细信息
        """
        product_url = f"https://item.taobao.com/item.htm?id={item_id}"
        
        try:
            self.driver.get(product_url)
            
            # 等待加载
            time.sleep(5)
            
            # 随机操作
            anti_crawler.random_mouse_movement(self.driver)
            anti_crawler.random_scroll(self.driver)
            
            # 解析详情页
            detail = self._parse_detail_page(item_id, product_url)
            
            return detail
        
        except Exception as e:
            print(f"获取商品详情失败: {e}")
            return None
    
    def _parse_detail_page(self, item_id: str, product_url: str) -> Optional[Dict]:
        """
        解析商品详情页
        
        参数:
            item_id: 商品ID
            product_url: 商品链接
        
        返回:
            商品详细信息
        """
        product = {
            'platform': self.platform,
            'product_id': item_id,
            'title': '',
            'main_image': '',
            'price': 0,
            'original_price': None,
            'discount': None,
            'sales_volume': '',
            'good_rate': '',
            'shop_name': '',
            'product_url': product_url
        }
        
        try:
            # 提取标题
            try:
                title_element = self.driver.find_element(By.XPATH, "//h1[contains(@class, 'ItemHeader--mainTitle')] | //h1[@data-spm]")
                product['title'] = title_element.text.strip()
            except Exception:
                pass
            
            # 提取价格（详情页可能有更准确的价格）
            try:
                price_element = self.driver.find_element(By.XPATH, "//*[contains(@class, 'Price--priceText')] | //span[@class='tm-price']")
                price_text = price_element.text.strip()
                price_match = re.search(r'[\d.]+', price_text)
                if price_match:
                    product['price'] = float(price_match.group())
            except Exception:
                pass
            
            # 提取店铺名
            try:
                shop_element = self.driver.find_element(By.XPATH, "//*[contains(@class, 'ShopHeader--shopName')]//a | //a[contains(@class, 'slogo-shopname')]")
                product['shop_name'] = shop_element.text.strip()
            except Exception:
                pass
            
            # 提取主图
            try:
                img_element = self.driver.find_element(By.XPATH, "//*[contains(@class, 'main-image')]//img | //img[@id='J_ImgBooth']")
                src = img_element.get_attribute('src')
                if src:
                    if src.startswith('//'):
                        src = 'https:' + src
                    product['main_image'] = src
            except Exception:
                pass
            
            return product
        
        except Exception as e:
            print(f"解析详情页失败: {e}")
            return None


# 使用示例
if __name__ == "__main__":
    spider = TaobaoSpider()
    
    try:
        spider.start()
        
        # 搜索商品
        keyword = "iPhone 15"
        products = spider.search_products(keyword, max_pages=2)
        
        print(f"共获取 {len(products)} 个商品")
        
    finally:
        spider.close()

