"""
拼多多API爬虫 — 多多进宝接口版
==============================
通过拼多多开放平台官方API获取商品数据，无需浏览器，速度快且稳定。

核心接口：
  - pdd.ddk.goods.search ：关键词搜索商品列表（含店铺名、品牌、原价、优惠券等）

前置条件：
  1. 在 open.pinduoduo.com 注册开发者账号并创建应用
  2. 获取 client_id 和 client_secret
  3. 在 jinbao.pinduoduo.com 绑定 client_id
  4. 完成推广者登记 + 媒体备案 + 创建推广位（获取 PID）
  5. 运行 python spiders/pinduoduo_api_spider.py --auth 完成授权备案

环境变量：
  PDD_API_CLIENT_ID     — 应用 client_id
  PDD_API_CLIENT_SECRET  — 应用 client_secret
  PDD_API_PID            — 推广位 ID（必填，格式如 44306527_315402643）
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests

sys_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if sys_path not in os.sys.path:
    os.sys.path.insert(0, sys_path)

from dotenv import load_dotenv

load_dotenv(Path(sys_path) / ".env")

from models.database import db

logger = logging.getLogger(__name__)

# ── 常量 ──────────────────────────────────────────────
GATEWAY = "https://gw-api.pinduoduo.com/api/router"
SEARCH_API = "pdd.ddk.goods.search"

# 每页最大条数（API限制100）
PAGE_SIZE = 40

# 请求间隔（秒），避免触发频率限制
REQUEST_INTERVAL = 0.6


class PinduoduoAPISpider:
    """拼多多API爬虫 — 基于多多进宝官方接口"""

    platform = "pinduoduo"

    def __init__(self):
        self.client_id = os.getenv("PDD_API_CLIENT_ID", "")
        self.client_secret = os.getenv("PDD_API_CLIENT_SECRET", "")
        self.pid = os.getenv("PDD_API_PID", "")
        logger.info(
            "PDD API配置: client_id=%s, pid=%s, env文件=%s",
            self.client_id[:8] + "..." if len(self.client_id) > 8 else self.client_id,
            self.pid,
            "存在" if (Path(sys_path) / ".env").exists() else "不存在",
        )
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "DealHunter/1.0 (Graduation Project)",
            "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
        })
        if not self.client_id or not self.client_secret:
            logger.warning(
                "PDD_API_CLIENT_ID 或 PDD_API_CLIENT_SECRET 未配置，"
                "API调用将失败。请在 .env 文件中设置。"
            )
        if not self.pid:
            logger.warning(
                "PDD_API_PID 未配置，搜索接口需要推广位ID。"
                "请在 .env 文件中设置。"
            )

    # ── 公共接口（与 Selenium 爬虫保持一致） ──────────

    def start(self):
        """初始化（API模式无需启动浏览器）"""
        logger.info("拼多多API爬虫已初始化")

    def close(self):
        """关闭（API模式无需关闭浏览器）"""
        self.session.close()
        logger.info("拼多多API爬虫已关闭")

    def search_products(self, keyword: str, max_pages: int = 2) -> List[Dict]:
        """
        搜索商品并返回标准化商品列表。

        流程：
          1. 调用 search 接口获取商品列表（含店铺名、品牌、原价、优惠券等）
          2. 存入数据库
        """
        if not self.client_id or not self.client_secret:
            logger.error("缺少 API 凭证，无法搜索")
            return []
        if not self.pid:
            logger.error("缺少推广位 PID，无法搜索。请在 .env 中设置 PDD_API_PID")
            return []

        all_products: List[Dict] = []
        list_id = ""  # 翻页凭证

        for page in range(1, max_pages + 1):
            logger.info("搜索第 %d/%d 页: '%s'", page, max_pages, keyword)
            try:
                items, list_id = self._search_page(keyword, page, list_id)
            except Exception as e:
                logger.error("搜索第 %d 页失败: %s", page, e)
                break

            if not items:
                logger.info("第 %d 页无结果，停止翻页", page)
                break

            logger.info("第 %d 页获取 %d 条商品", page, len(items))
            all_products.extend(items)

            try:
                from services.crawl_runner import crawl_report_fetch_progress

                crawl_report_fetch_progress(len(all_products), page)
            except Exception:
                pass

            if not list_id:
                # 没有返回 list_id 说明没有更多数据
                break

            if page < max_pages:
                time.sleep(REQUEST_INTERVAL)

        # 存入数据库
        saved_count = self._save_to_db(all_products)
        logger.info("共获取 %d 条商品，成功入库 %d 条", len(all_products), saved_count)

        return all_products

    # ── 搜索接口 ────────────────────────────────────────

    def _search_page(
        self, keyword: str, page: int, list_id: str = ""
    ) -> Tuple[List[Dict], str]:
        """
        调用 pdd.ddk.goods.search 获取一页商品。

        返回: (商品列表, 新的list_id)
        """
        params = {
            "type": SEARCH_API,
            "client_id": self.client_id,
            "timestamp": str(int(time.time())),
            "keyword": keyword,
            "pid": self.pid,
            "page": str(page),
            "page_size": str(PAGE_SIZE),
            "sort_type": "0",  # 0=综合排序
        }

        # 第2页起必须传入上一页返回的 list_id
        if list_id:
            params["list_id"] = list_id

        resp_data = self._call_api(params)
        if not resp_data:
            return [], ""

        # 响应结构: {"goods_search_response": {"goods_list": [...], "list_id": "..."}}
        search_resp = resp_data.get("goods_search_response", {})
        goods_list = search_resp.get("goods_list", [])
        new_list_id = search_resp.get("list_id", "")

        products: List[Dict] = []
        for item in goods_list:
            goods_sign = item.get("goods_sign", "")
            if not goods_sign:
                continue

            # 价格：API返回单位为分，需转为元
            min_group_price = item.get("min_group_price", 0)
            min_normal_price = item.get("min_normal_price", 0)

            # 优惠券
            coupon_discount = item.get("coupon_discount", 0)
            has_coupon = item.get("has_coupon", False)

            # 销量
            sales_tip = item.get("sales_tip", "")

            # 店铺名（search 接口直接返回）
            mall_name = item.get("mall_name", "")

            product = {
                "platform": "pinduoduo",
                "product_id": goods_sign,
                "title": item.get("goods_name", ""),
                "main_image": self._fix_image_url(
                    item.get("goods_image_url", "")
                    or item.get("goods_thumbnail_url", "")
                    or item.get("thumb_url", "")
                ),
                "price": round(min_group_price / 100, 2) if min_group_price else 0,
                "original_price": round(min_normal_price / 100, 2) if min_normal_price else None,
                "discount": round(coupon_discount / 100, 2) if coupon_discount and has_coupon else None,
                "sales_volume": sales_tip,
                "good_rate": "",
                "shop_name": mall_name,
                "product_url": f"https://mobile.yangkeduo.com/goods2.html?goods_sign={goods_sign}",
            }
            products.append(product)

        # 批量生成推广链接（确保商品URL可正常打开）
        if products:
            products = self._generate_promo_urls(products)

        return products, new_list_id

    # ── 推广链接生成 ──────────────────────────────────────

    def _generate_promo_urls(self, products: List[Dict]) -> List[Dict]:
        """
        调用 pdd.ddk.goods.promotion.url.generate 批量生成推广链接。
        goods_sign 不能直接拼成商品URL，必须通过此接口生成才能正常打开。
        """
        goods_signs = [p["product_id"] for p in products]
        if not goods_signs:
            return products

        try:
            params = {
                "type": "pdd.ddk.goods.promotion.url.generate",
                "client_id": self.client_id,
                "timestamp": str(int(time.time())),
                "p_id": self.pid,
                "goods_sign_list": json.dumps(goods_signs),
                "generate_short_url": "true",
            }
            resp_data = self._call_api(params)
            if not resp_data:
                return products

            logger.info("推广链接响应: %s", json.dumps(resp_data, ensure_ascii=False)[:1000])

            promo_list = (
                resp_data.get("goods_promotion_url_generate_response", {})
                .get("goods_promotion_url_list", [])
            )
            # 按位置顺序匹配（API返回顺序与传入goods_sign_list顺序一致）
            for i, item in enumerate(promo_list):
                if i < len(products):
                    url = (
                        item.get("mobile_short_url", "")
                        or item.get("short_url", "")
                        or item.get("mobile_url", "")
                        or item.get("url", "")
                    )
                    if url:
                        products[i]["product_url"] = url

            matched = min(len(promo_list), len(products))
            logger.info("已为 %d/%d 个商品生成推广链接", matched, len(products))

        except Exception as e:
            logger.error("生成推广链接失败: %s", e)

        return products

    # ── API调用基础方法 ─────────────────────────────────

    def _call_api(self, params: Dict) -> Optional[Dict]:
        """发送API请求并返回JSON"""
        # 生成签名
        sign = self._generate_sign(params)
        params["sign"] = sign

        try:
            resp = self.session.post(GATEWAY, data=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()

            # 检查API级错误
            error_resp = data.get("error_response")
            if error_resp:
                error_code = error_resp.get("error_code", 0)
                sub_msg = error_resp.get("sub_msg", "")
                msg = error_resp.get("error_msg", "")
                logger.error(
                    "API错误 [%s]: %s — %s", error_code, msg, sub_msg
                )
                return None

            return data

        except requests.Timeout:
            logger.error("API请求超时")
            return None
        except requests.ConnectionError:
            logger.error("API连接失败，请检查网络")
            return None
        except json.JSONDecodeError:
            logger.error("API返回非JSON格式: %s", resp.text[:200])
            return None

    def _generate_sign(self, params: Dict) -> str:
        """
        生成API签名（拼多多官方算法）。
        步骤：
          1. 过滤空值参数
          2. 按 key 的 ASCII 码升序排列
          3. 无缝拼接 key+value
          4. 头尾各拼接 client_secret
          5. MD5 加密 → 大写
        """
        # 过滤空值（拼多多要求空值参数不参与签名）
        filtered = {
            k: v
            for k, v in params.items()
            if k != "sign" and v is not None and str(v) != ""
        }
        # 按 key ASCII 升序排列
        sorted_params = sorted(filtered.items())
        # 无缝拼接
        param_str = "".join(f"{k}{v}" for k, v in sorted_params)
        # 头尾拼接 client_secret
        sign_str = self.client_secret + param_str + self.client_secret
        return hashlib.md5(sign_str.encode("utf-8")).hexdigest().upper()

    # ── 工具方法 ────────────────────────────────────────

    @staticmethod
    def _fix_image_url(url: str) -> str:
        """修复图片URL：补全协议头"""
        if not url:
            return ""
        if url.startswith("//"):
            return "https:" + url
        if not url.startswith("http"):
            return "https://" + url
        return url

    def _save_to_db(self, products: List[Dict]) -> int:
        """将商品列表存入数据库，返回成功数量"""
        saved = 0
        for product in products:
            try:
                # 构造 insert_product 需要的数据
                product_data = {
                    "product_id": product["product_id"],
                    "platform": product["platform"],
                    "title": product["title"],
                    "product_url": product["product_url"],
                    "main_image": product.get("main_image", ""),
                    "shop_name": product.get("shop_name", ""),
                }
                pid = db.insert_product(product_data)
                if pid:
                    # 存入价格历史
                    price_data = {
                        "price": product.get("price", 0),
                        "original_price": product.get("original_price"),
                        "discount": product.get("discount"),
                        "sales_volume": product.get("sales_volume", ""),
                        "good_rate": product.get("good_rate", ""),
                    }
                    db.insert_price_history(pid, price_data)
                    saved += 1
            except Exception as e:
                logger.error("入库失败 [%s]: %s", product.get("product_id", "?"), e)
        return saved

    def generate_auth_url(self) -> str:
        """
        生成授权备案链接。
        调用 pdd.ddk.rp.prom.url.generate 接口（红包推广链接），
        传入 channel_type=10 + pid，返回授权URL。
        在浏览器中打开该URL并确认，即可完成PID备案。
        """
        if not self.pid:
            return ""

        params = {
            "type": "pdd.ddk.rp.prom.url.generate",
            "client_id": self.client_id,
            "timestamp": str(int(time.time())),
            "p_id_list": json.dumps([self.pid]),
            "channel_type": "10",
            "generate_short_url": "true",
        }

        resp_data = self._call_api(params)
        if not resp_data:
            return ""

        promo_response = resp_data.get("rp_promotion_url_generate_response", {})
        url_list = promo_response.get("url_list", [])
        if url_list:
            url = url_list[0].get("url", "")
            mobile_url = url_list[0].get("mobile_url", "")
            if url:
                logger.info("授权备案链接（PC）: %s", url)
            if mobile_url:
                logger.info("授权备案链接（移动）: %s", mobile_url)
            return url or mobile_url

        logger.error("授权响应中无 url_list: %s", json.dumps(resp_data, ensure_ascii=False)[:500])
        return ""


# ── 独立测试 ────────────────────────────────────────────
if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
    )

    import sys

    if "--auth" in sys.argv:
        # 一键授权备案模式
        spider = PinduoduoAPISpider()
        print("\n正在生成授权备案链接...")
        url = spider.generate_auth_url()
        if url:
            print(f"\n请在浏览器中打开以下链接完成授权：")
            print(f"\n  {url}\n")
            print("授权成功后，即可正常使用搜索接口。")
        else:
            print("生成授权链接失败，请检查日志。")
        spider.close()
    else:
        # 正常搜索模式
        spider = PinduoduoAPISpider()
        spider.start()

        try:
            results = spider.search_products("元气森林", max_pages=2)
            print(f"\n{'='*60}")
            print(f"搜索完成，共获取 {len(results)} 条商品")
            for i, p in enumerate(results[:5], 1):
                print(
                    f"  {i}. {p['title'][:40]} | "
                    f"¥{p['price']} | "
                    f"店铺: {p.get('shop_name', '-')} | "
                    f"原价: {p.get('original_price', '-')}"
                )
            if len(results) > 5:
                print(f"  ... 还有 {len(results)-5} 条")
            print(f"{'='*60}")
        finally:
            spider.close()
