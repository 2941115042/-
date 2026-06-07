"""
拼多多 — DrissionPage（project0124 pdd_crawler_dp 迁移，平台码统一为 pinduoduo）。

模拟搜索框输入、滑块与可选登录等待；仅第一页结果（与 0124 行为一致）。
"""
from __future__ import annotations

import logging
import os
import random
import re
import sys
import time
from typing import Dict, List, Optional

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.database import db
from services.drission_browser import DrissionBrowserSession

logger = logging.getLogger(__name__)


class _PddDrissionSession(DrissionBrowserSession):
    def _get_options(self):
        co = super()._get_options()
        co.set_user_agent(
            "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36"
        )
        return co


class PinduoduoDrissionSpider:
    HOME_URL = "https://mobile.yangkeduo.com/"

    def __init__(self):
        self.platform = "pinduoduo"
        self._b = _PddDrissionSession("pdd")

    def start(self):
        self._b.get_page()

    def close(self):
        self._b.close()

    def search_products(self, keyword: str, max_pages: int = 3) -> List[Dict]:
        if max_pages > 1:
            logger.warning(
                "[pdd-drission] 多页暂未实现，仅采集当前搜索结果第一屏（max_pages=%s）",
                max_pages,
            )
        raw = self._run_search(keyword)
        norm = [self._normalize(x) for x in raw]
        for p in norm:
            self._save_product(p)
        return norm

    def _run_search(self, keyword: str) -> List[dict]:
        page_obj = self._b.get_page()
        try:
            logger.info("[pdd] 访问首页…")
            page_obj.get(self.HOME_URL)
            self._b.human_delay(3, 5)

            if self._is_system_busy(page_obj):
                for _ in range(3):
                    self._b.human_delay(5, 10)
                    page_obj.get(self.HOME_URL)
                    self._b.human_delay(3, 5)
                    if not self._is_system_busy(page_obj):
                        break

            if self._check_verification(page_obj):
                if not self._handle_slider(page_obj):
                    if not self._wait_for_verification(page_obj, 60):
                        return []

            if self._check_need_login(page_obj):
                if not self._b.require_login:
                    logger.warning("[pdd] 需要登录，无登录模式跳过")
                    return []
                if not self._wait_for_login(page_obj, 120):
                    return []
                self._b.save_cookies(page_obj)
                page_obj.get(self.HOME_URL)
                self._b.human_delay(2, 4)

            self._b.save_cookies(page_obj)

            if not self._do_search(page_obj, keyword):
                return []

            self._b.human_delay(2, 4)

            if self._is_system_busy(page_obj):
                page_obj.refresh()
                self._b.human_delay(3, 5)
                if self._is_system_busy(page_obj):
                    return []

            if self._check_verification(page_obj):
                if not self._handle_slider(page_obj):
                    if not self._wait_for_verification(page_obj, 60):
                        return []

            if self._check_need_login(page_obj):
                if not self._b.require_login:
                    return []
                if not self._wait_for_login(page_obj, 120):
                    return []
                self._b.save_cookies(page_obj)
                self._do_search(page_obj, keyword)
                self._b.human_delay(2, 4)

            self._b.human_scroll(page_obj, 5)
            items = self._extract_products(page_obj)
            if items:
                self._b.save_cookies(page_obj)
            return items
        except Exception as exc:
            logger.exception("[pdd] 搜索异常: %s", exc)
            return []

    def _do_search(self, page_obj, keyword: str) -> bool:
        try:
            search_input = None
            for sel in [
                'css:input[type="search"]',
                'css:input[placeholder*="搜索"]',
                'css:[class*="search"] input',
                'css:[class*="search-input"]',
                'css:input[name="search_key"]',
                "tag:input",
            ]:
                try:
                    ele = page_obj.ele(sel, timeout=3)
                    if ele:
                        search_input = ele
                        break
                except Exception:
                    continue

            if not search_input:
                area = page_obj.ele('css:[class*="search"]', timeout=3)
                if area:
                    area.click()
                    self._b.human_delay(1, 2)
                    for sel in [
                        'css:input[type="search"]',
                        "css:input[placeholder*=\"搜索\"]",
                        "tag:input",
                    ]:
                        try:
                            ele = page_obj.ele(sel, timeout=3)
                            if ele:
                                search_input = ele
                                break
                        except Exception:
                            continue

            if not search_input:
                logger.error("[pdd] 找不到搜索框")
                return False

            search_input.click()
            self._b.human_delay(0.5, 1)
            search_input.clear()
            self._b.human_delay(0.3, 0.5)

            for char in keyword:
                search_input.input(char)
                time.sleep(random.uniform(0.05, 0.15))

            self._b.human_delay(0.5, 1)
            try:
                from DrissionPage.common import Keys

                search_input.input(Keys.ENTER)
            except Exception:
                btn = page_obj.ele('css:[class*="search"] button', timeout=2)
                if not btn:
                    btn = page_obj.ele('css:[class*="search-btn"]', timeout=2)
                if not btn:
                    btn = page_obj.ele("css:button[type=submit]", timeout=2)
                if btn:
                    btn.click()
                else:
                    search_input.input("\n")

            self._b.human_delay(3, 5)
            return True
        except Exception as exc:
            logger.error("[pdd] _do_search: %s", exc)
            return False

    def _is_system_busy(self, page_obj) -> bool:
        try:
            body = page_obj.ele("tag:body", timeout=5)
            if body:
                t = body.text
                if "系统繁忙" in t or "网络繁忙" in t:
                    return True
        except Exception:
            pass
        return False

    def _check_verification(self, page_obj) -> bool:
        try:
            url = page_obj.url or ""
            if "psnl_verification" in url or "verification" in url:
                return True
            title = page_obj.title or ""
            if "安全验证" in title or "滑动验证" in title:
                return True
            body = page_obj.ele("tag:body", timeout=3)
            if body and "安全验证" in body.text:
                return True
        except Exception:
            pass
        return False

    def _check_need_login(self, page_obj) -> bool:
        try:
            url = page_obj.url or ""
            if "login" in url:
                return True
            title = page_obj.title or ""
            if "登录" in title:
                return True
            body = page_obj.ele("tag:body", timeout=3)
            if body:
                bt = body.text[:500]
                if "请登录" in bt and "商品" not in bt:
                    return True
                if "扫码登录" in bt and "搜索结果" not in bt:
                    return True
        except Exception:
            pass
        return False

    def _handle_slider(self, page_obj) -> bool:
        try:
            slider = page_obj.ele('css:[class*="slider"]', timeout=5)
            if not slider:
                slider = page_obj.ele("@aria-label=滑块", timeout=3)
            if not slider:
                slider = page_obj.ele('css:[class*="btn_slide"]', timeout=3)
            if not slider:
                return False
            rect = slider.rect
            w = rect.get("width", 200) or 200
            distance = int(w * 1.5 + random.randint(20, 60))
            slider.drag(offset_x=distance, duration=random.uniform(0.8, 1.5))
            self._b.human_delay(1, 2)
            if not self._check_verification(page_obj):
                return True
            for attempt in range(3):
                d2 = distance + random.randint(-50, 80)
                slider = page_obj.ele('css:[class*="slider"]', timeout=3)
                if not slider:
                    slider = page_obj.ele("@aria-label=滑块", timeout=3)
                if not slider:
                    break
                slider.drag(offset_x=d2, duration=random.uniform(0.8, 1.5))
                self._b.human_delay(1, 2)
                if not self._check_verification(page_obj):
                    return True
            return False
        except Exception as exc:
            logger.error("[pdd] slider: %s", exc)
            return False

    def _wait_for_verification(self, page_obj, max_wait: int) -> bool:
        start = time.time()
        while time.time() - start < max_wait:
            time.sleep(3)
            if not self._check_verification(page_obj):
                return True
        return False

    def _wait_for_login(self, page_obj, max_wait: int) -> bool:
        start = time.time()
        while time.time() - start < max_wait:
            time.sleep(3)
            if not self._check_need_login(page_obj):
                return True
        return False

    def _extract_products(self, page_obj) -> List[dict]:
        if self._is_system_busy(page_obj):
            return []
        cards = (
            page_obj.eles('css:[class*="goodsListCard"]')
            or page_obj.eles('css:a[class*="goods-name"]')
            or page_obj.eles('css:[class*="search-result"] a')
        )
        items = []
        if cards:
            for card in cards:
                try:
                    it = self._parse_card(card)
                    if it:
                        items.append(it)
                except Exception:
                    continue
            if items:
                return items
        return self._extract_fallback(page_obj)

    def _parse_card(self, card) -> Optional[dict]:
        title_el = card.ele('css:[class*="goods-name"]', timeout=2) or card.ele(
            'css:[class*="title"]', timeout=2
        )
        title = title_el.text.strip() if title_el else ""
        if not title and card.tag == "a":
            title = card.text.strip()
        if not title or len(title) < 3:
            return None

        price = 0.0
        pe = card.ele('css:[class*="price"]', timeout=2) or card.ele(
            'css:span[class*="price"]', timeout=2
        )
        if pe:
            try:
                price = float(re.sub(r"[^\d.]", "", pe.text.strip()))
            except ValueError:
                pass
        if price <= 0:
            return None

        image_url = ""
        img = card.ele("tag:img", timeout=2)
        if img:
            image_url = img.attr("src") or img.attr("data-src") or ""

        link_el = card if card.tag == "a" else card.ele("tag:a", timeout=2)
        url = ""
        external_id = ""
        if link_el:
            href = link_el.attr("href") or ""
            if href.startswith("//"):
                href = "https:" + href
            url = href
            m = re.search(r"goods_id=(\d+)", href)
            if not m:
                m = re.search(r"/goods/(\d+)", href)
            if m:
                external_id = m.group(1)
        if not external_id:
            return None

        return {
            "title": title,
            "price": price,
            "image_url": image_url,
            "url": url,
            "external_id": external_id,
            "platform": self.platform,
        }

    def _extract_fallback(self, page_obj) -> List[dict]:
        items = []
        for link in page_obj.eles("tag:a"):
            try:
                href = link.attr("href") or ""
                if not href or "goods" not in href:
                    continue
                m = re.search(r"goods_id=(\d+)", href) or re.search(
                    r"/goods/(\d+)", href
                )
                if not m:
                    continue
                external_id = m.group(1)
                title = link.text.strip()
                if not title or len(title) < 5:
                    continue
                price = 0.0
                parent = link.parent()
                if parent:
                    pe = parent.ele('css:[class*="price"]', timeout=1)
                    if pe:
                        try:
                            price = float(re.sub(r"[^\d.]", "", pe.text.strip()))
                        except ValueError:
                            pass
                if price <= 0:
                    continue
                img = link.ele("tag:img", timeout=1) or (
                    parent.ele("tag:img", timeout=1) if parent else None
                )
                image_url = ""
                if img:
                    image_url = img.attr("src") or img.attr("data-src") or ""
                u = href if href.startswith("http") else "https:" + href.lstrip("/")
                items.append(
                    {
                        "title": title,
                        "price": price,
                        "image_url": image_url,
                        "url": u,
                        "external_id": external_id,
                        "platform": self.platform,
                    }
                )
            except Exception:
                continue
        return items

    def _normalize(self, raw: dict) -> Dict:
        pid = str(raw.get("external_id", ""))
        url = raw.get("url", "")
        if not url:
            url = f"https://mobile.yangkeduo.com/goods.html?goods_id={pid}"
        return {
            "platform": self.platform,
            "product_id": pid,
            "title": raw.get("title", ""),
            "main_image": raw.get("image_url", ""),
            "price": float(raw.get("price", 0)),
            "original_price": None,
            "discount": None,
            "sales_volume": "",
            "good_rate": "",
            "shop_name": "",
            "product_url": url,
        }

    def _save_product(self, product: Dict):
        try:
            product_data = {
                "product_id": product["product_id"],
                "platform": product["platform"],
                "title": product["title"],
                "main_image": product.get("main_image") or "",
                "shop_name": product.get("shop_name") or "",
                "product_url": product["product_url"],
            }
            price_data = {
                "price": product["price"],
                "original_price": product.get("original_price"),
                "discount": product.get("discount"),
                "sales_volume": product.get("sales_volume", ""),
                "good_rate": product.get("good_rate", ""),
            }
            pid = db.insert_product(product_data)
            if pid:
                db.insert_price_history(pid, price_data)
                print(f"已保存拼多多商品: {product['title'][:30]}...")
        except Exception as e:
            print(f"保存拼多多商品失败: {e}")

