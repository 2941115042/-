"""
拼多多爬虫 - Playwright版
=====================================

使用Playwright+Chromium+playwright_stealth的游客模式爬虫

仅用于毕业设计，非商业用途
仅爬取公开页面，不进行登录、下单等操作
"""

import sys
import os
import asyncio
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import logging
from typing import List, Dict, Optional

from utils.pdd_anti_crawler import (
    PDDUserAgentPool,
    PDDBezierMouse,
    PDDProxyPool,
    PDDQuotaManager,
    PDDCSSSelector,
    PDDDiscountMatcher,
    PDDRandomDelay,
    PDDPlaywrightBrowser,
    PDDProductExtractor,
    PDDVisitorFlow
)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class PDDSpiderPlaywright:
    """
    拼多多爬虫 - Playwright版
    完全游客模式，无需登录
    """
    
    def __init__(self):
        self.browser = PDDPlaywrightBrowser()
        self.proxy_pool = PDDProxyPool()
        self.quota_manager = PDDQuotaManager()
        self.visitor_flow = None
        self.is_running = False
    
    async def start(self, use_proxy: bool = False):
        """启动爬虫"""
        proxy = None
        if use_proxy:
            proxy = self.proxy_pool.get_random_proxy()
            if proxy:
                logger.info(f"使用代理: {proxy[:30]}...")
        
        await self.browser.launch(proxy=proxy)
        
        self.visitor_flow = PDDVisitorFlow(
            self.browser,
            self.proxy_pool,
            self.quota_manager
        )
        
        self.is_running = True
        logger.info("Playwright版拼多多爬虫启动成功")
    
    async def close(self):
        """关闭爬虫"""
        await self.browser.close()
        self.is_running = False
        logger.info("Playwright版拼多多爬虫已关闭")
    
    async def search_products(self, keyword: str, max_searches: int = 3) -> List[Dict]:
        """
        搜索商品
        """
        all_products = []
        
        for i in range(max_searches):
            if not self.quota_manager.can_request(self.visitor_flow.current_ip):
                logger.warning("IP请求已达上限")
                break
            
            logger.info(f"第 {i+1}/{max_searches} 次搜索: {keyword}")
            
            # 随机延迟
            await PDDRandomDelay.wait()
            
            # 执行搜索
            products = await self.visitor_flow.run_search(keyword)
            all_products.extend(products)
            
            # 记录请求
            self.quota_manager.record_request(self.visitor_flow.current_ip)
            
            # 随机切换IP
            if random.random() < 0.5:
                new_proxy = self.proxy_pool.get_random_proxy()
                if new_proxy:
                    await self.browser.close()
                    await self.browser.launch(proxy=new_proxy)
                    self.visitor_flow.browser = self.browser
        
        logger.info(f"搜索完成，共获取 {len(all_products)} 个商品")
        return all_products


async def main():
    """主函数示例"""
    print("="*60)
    print("Playwright版拼多多爬虫 - 毕业设计专用")
    print("游客模式，仅爬取公开商品信息")
    print("="*60)
    
    spider = PDDSpiderPlaywright()
    
    try:
        await spider.start(use_proxy=False)
        products = await spider.search_products("iPhone", max_searches=2)
        
        print(f"\n爬取完成，共 {len(products)} 个商品")
        
        if products:
            print("\n前5个商品:")
            for i, p in enumerate(products[:5]):
                print(f"{i+1}. 价格: {p.get('price', 'N/A')}, 优惠: {p.get('discount', 'N/A')}")
                
    except Exception as e:
        logger.error(f"运行出错: {e}")
        
    finally:
        await spider.close()


if __name__ == "__main__":
    import random
    asyncio.run(main())

