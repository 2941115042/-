import os
from typing import Dict, List

from spiders import (
    JingdongDrissionSpider,
    JingdongSpiderWithFallback,
    PinduoduoSpider,
    PinduoduoAPISpider,
    SuningSpider,
    TaobaoSpider,
    TaobaoSpiderEdge,
    TaobaoSpiderEnhanced,
    TaobaoSpiderLite,
    TaobaoSpiderV3,
)
from models.database import db


def _make_jingdong_spider():
    """默认 Selenium 主方案 + Drission 备用（JD_DP_FALLBACK=0 关闭备用）。
    仅 Drission：JD_ENGINE=drission。
    """
    mode = (os.getenv("JD_ENGINE") or "selenium").strip().lower()
    if mode == "drission":
        return JingdongDrissionSpider()
    return JingdongSpiderWithFallback()


def _make_pinduoduo_spider():
    """api=多多进宝官方API（推荐，稳定快速）；selenium=Selenium Edge（默认）。"""
    engine = (os.getenv("PDD_ENGINE") or "selenium").strip().lower()
    if engine == "api":
        return PinduoduoAPISpider()
    return PinduoduoSpider()


def _make_suning_spider():
    """browser：Edge 渲染（默认）；http：Requests 静态兜底（project0124 SUNING_STATIC_MODE 同类）。"""
    engine = (os.getenv("SUNING_ENGINE") or "browser").strip().lower()
    if engine in ("http", "static", "requests"):
        from spiders.suning_static_spider import SuningStaticSpider

        return SuningStaticSpider()
    return SuningSpider()


# basic | enhanced | edge | lite | v3（project0124 TaobaoCrawlerV3 / Edge+JS）— 见 .env.example
DEFAULT_SPIDER_PROFILE = "v3"


def _spider_profile() -> str:
    v = (os.getenv("SPIDER_PROFILE") or DEFAULT_SPIDER_PROFILE).strip().lower()
    if v in ("enhanced", "edge", "lite", "v3"):
        return v
    return "basic"


def build_platform_spiders() -> Dict[str, object]:
    """
    按 SPIDER_PROFILE 选用淘宝/拼多多实现；京东、苏宁另受 JD_ENGINE / SUNING_ENGINE 控制。

    - v3（默认）: 淘宝 TaobaoSpiderV3；京东 Selenium + Drission 备用；苏宁 browser。
    - basic: 淘宝基础 Selenium；京东含备用；苏宁 browser。
    - enhanced: 淘宝 TaobaoSpiderEnhanced；其余同上。
    - edge: 淘宝 TaobaoSpiderEdge；其余同上。
    - lite: 淘宝 TaobaoSpiderLite（轻量）。

    拼多多受 PDD_ENGINE 控制（api=官方API，selenium=Edge 爬虫）。
    """
    profile = _spider_profile()
    jd = _make_jingdong_spider()
    pdd = _make_pinduoduo_spider()
    suning = _make_suning_spider()

    if profile == "v3":
        taobao = TaobaoSpiderV3() if TaobaoSpiderV3 else TaobaoSpider()
        return {
            "taobao": taobao,
            "jingdong": jd,
            "pinduoduo": pdd,
            "suning": suning,
        }
    if profile == "lite":
        taobao = TaobaoSpiderLite() if TaobaoSpiderLite else TaobaoSpider()
        return {
            "taobao": taobao,
            "jingdong": jd,
            "pinduoduo": pdd,
            "suning": suning,
        }
    if profile == "edge":
        taobao = TaobaoSpiderEdge() if TaobaoSpiderEdge else TaobaoSpider()
        return {
            "taobao": taobao,
            "jingdong": jd,
            "pinduoduo": pdd,
            "suning": suning,
        }
    if profile == "enhanced":
        return {
            "taobao": TaobaoSpiderEnhanced(),
            "jingdong": jd,
            "pinduoduo": pdd,
            "suning": suning,
        }
    return {
        "taobao": TaobaoSpider(),
        "jingdong": jd,
        "pinduoduo": pdd,
        "suning": suning,
    }


class SpiderManager:
    """爬虫管理器：统一管理所有平台的爬虫"""

    def __init__(self):
        self.spiders = build_platform_spiders()
        self.active_spiders = []
    
    def start_all(self):
        """启动所有爬虫"""
        for platform, spider in self.spiders.items():
            try:
                spider.start()
                self.active_spiders.append(platform)
                print(f"已启动 {platform} 爬虫")
            except Exception as e:
                print(f"启动 {platform} 爬虫失败: {e}")
    
    def start_spider(self, platform: str):
        """启动指定平台的爬虫"""
        if platform not in self.spiders:
            print(f"不支持的平台: {platform}")
            return False
        
        try:
            self.spiders[platform].start()
            if platform not in self.active_spiders:
                self.active_spiders.append(platform)
            print(f"已启动 {platform} 爬虫")
            return True
        except Exception as e:
            print(f"启动 {platform} 爬虫失败: {e}")
            return False
    
    def close_all(self):
        """关闭所有爬虫"""
        for platform in self.active_spiders:
            try:
                self.spiders[platform].close()
                print(f"已关闭 {platform} 爬虫")
            except Exception as e:
                print(f"关闭 {platform} 爬虫失败: {e}")
        self.active_spiders = []
    
    def search_all_platforms(self, keyword: str, max_pages: int = 2) -> Dict[str, List[Dict]]:
        """
        在所有平台搜索商品
        
        参数:
            keyword: 搜索关键词
            max_pages: 每个平台最大页数
        
        返回:
            各平台的商品列表
        """
        results = {}
        
        for platform in self.spiders.keys():
            try:
                print(f"\n开始在 {platform} 搜索 '{keyword}'...")
                
                if platform not in self.active_spiders:
                    self.start_spider(platform)
                
                spider = self.spiders[platform]
                products = spider.search_products(keyword, max_pages)
                results[platform] = products
                
                print(f"{platform} 搜索完成，获取 {len(products)} 个商品")
                
            except Exception as e:
                print(f"{platform} 搜索失败: {e}")
                results[platform] = []
        
        return results
    
    def search_platform(self, platform: str, keyword: str, max_pages: int = 2) -> List[Dict]:
        """
        在指定平台搜索商品
        
        参数:
            platform: 平台名称
            keyword: 搜索关键词
            max_pages: 最大页数
        
        返回:
            商品列表
        """
        if platform not in self.spiders:
            print(f"不支持的平台: {platform}")
            return []
        
        try:
            if platform not in self.active_spiders:
                self.start_spider(platform)
            
            spider = self.spiders[platform]
            return spider.search_products(keyword, max_pages)
        except Exception as e:
            print(f"{platform} 搜索失败: {e}")
            return []


def main():
    """主函数：示例用法"""
    import argparse

    from application import create_app

    parser = argparse.ArgumentParser(description="电商比价系统")
    parser.add_argument("--keyword", type=str, default="iPhone 15", help="搜索关键词")
    parser.add_argument(
        "--platform",
        type=str,
        default="all",
        help="指定平台 (taobao/jingdong/pinduoduo/suning/all)",
    )
    parser.add_argument("--pages", type=int, default=2, help="每个平台最大页数")

    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        if not db.connect():
            print("数据库连接失败，请检查配置")
            return

        manager = SpiderManager()

        try:
            if args.platform == "all":
                results = manager.search_all_platforms(args.keyword, args.pages)

                total = sum(len(products) for products in results.values())
                print(f"\n{'=' * 50}")
                print(f"搜索完成，共获取 {total} 个商品")
                for platform, products in results.items():
                    print(f"  {platform}: {len(products)} 个商品")
                print(f"{'=' * 50}")
            else:
                products = manager.search_platform(
                    args.platform, args.keyword, args.pages
                )
                print(f"\n在 {args.platform} 获取 {len(products)} 个商品")

        finally:
            manager.close_all()
            db.disconnect()


if __name__ == "__main__":
    main()

