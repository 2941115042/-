"""淘宝采集（Edge + 页面脚本解析，支持调试端口与 API 兜底）。"""
from __future__ import annotations

import json
import os
import re
import hashlib
import shutil
import sys
import tempfile
import threading
import time
from typing import Dict, List, Optional
from urllib.parse import quote

from selenium import webdriver
from selenium.webdriver.edge.options import Options
from selenium.webdriver.edge.service import Service

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.database import db
from services.onebound_client import OneBoundClient

try:
    from webdriver_manager.microsoft import EdgeChromiumDriverManager

    _WDM_EDGE = True
except ImportError:
    _WDM_EDGE = False

# 淘宝 debugger 会话全局锁：避免多线程/多任务同时 driver.get 抢同一 Edge 标签页
_TB_DRIVER_LOCK = threading.RLock()


def _tb_cfg() -> dict:
    """运行时读取 .env，避免模块 import 早于 load_dotenv 时配置仍为默认值。"""
    return {
        "edge_driver_path": os.getenv("EDGE_DRIVER_PATH", "").strip() or None,
        "edge_binary_path": os.getenv(
            "EDGE_BINARY_PATH",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        ),
        "use_debugger": os.getenv("TAOBAO_USE_DEBUGGER", "0") == "1",
        "debugger_address": os.getenv("TAOBAO_DEBUGGER_ADDRESS", "127.0.0.1:9222"),
        "headless": os.getenv("CRAWLER_HEADLESS", "1") == "1",
        "login_grace_seconds": max(
            0,
            int((os.getenv("TAOBAO_LOGIN_GRACE_SECONDS", "90") or "90").strip() or 90),
        ),
        "keep_browser_seconds": max(
            0,
            int((os.getenv("TAOBAO_KEEP_BROWSER_SECONDS", "45") or "45").strip() or 45),
        ),
    }

JS_EXTRACT = """
try {
    let cards = document.querySelectorAll(
        '[class*="doubleCard--"], [class*="contentWrapAdapt"], [class*="Card--doubleCard"]'
    );
    let items = [];
    for (let i = 0; i < cards.length; i++) {
        let card = cards[i];
        let parent = card.parentElement;
        let priceEl = card.querySelector('[class*="priceInt"]');
        let priceFloat = card.querySelector('[class*="priceFloat"]');
        if (!priceEl) {
            priceEl = card.querySelector('[class*="innerPriceWrapper"], [class*="price--"]');
        }
        let price = '';
        if (priceEl) {
            price = priceEl.textContent.trim();
            if (priceFloat) {
                price = price + priceFloat.textContent.trim();
            }
        }
        let titleEl = card.querySelector('[class*="title--"], [class*="title"]');
        let title = '';
        if (titleEl) {
            title = titleEl.getAttribute('title') || titleEl.textContent.trim();
        }
        let imgEl = card.querySelector('img[class*="mainImg"], img');
        let image = '';
        if (imgEl) {
            let src = imgEl.getAttribute('src') || imgEl.getAttribute('data-src') || '';
            if (src && src.indexOf('alicdn') > -1 && src.length > 60) {
                if (src.indexOf('//') === 0) { src = 'https:' + src; }
                image = src;
            }
        }
        let url = '';
        let itemId = '';
        let linkEl = card.querySelector(
            'a[href*="item.taobao.com"], a[href*="detail.tmall.com"], a[href*="click.simba.taobao.com"], a[href*="s.click.taobao.com"], a[href]'
        );
        if (!linkEl && parent && parent.tagName === 'A') {
            linkEl = parent;
        }
        if (linkEl) {
            let href = linkEl.getAttribute('href') || '';
            if (href.indexOf('//') === 0) { href = 'https:' + href; }
            if (href && href.indexOf('http') !== 0) { href = 'https:' + href; }
            let m = href.match(/[?&]id=(\\d+)/) || href.match(/itemId=(\\d+)/);
            if (m) { itemId = m[1]; }
            url = href;
            if (itemId) {
                if (href.indexOf('detail.tmall.com') > -1) {
                    url = 'https://detail.tmall.com/item.htm?id=' + itemId;
                } else if (href.indexOf('item.taobao.com') > -1) {
                    url = 'https://item.taobao.com/item.htm?id=' + itemId;
                }
            }
        }
        if (title && price && url) {
            items.push({
                title: title,
                price: price,
                image_url: image,
                url: url,
                external_id: itemId,
            });
        }
    }
    return JSON.stringify(items);
} catch(e) {
    return JSON.stringify({error: e.message});
}
"""


class TaobaoSpiderV3:
    """淘宝 V3：debugger 或独立 Edge + JS 抽取 + 可选 OneBound。"""

    def __init__(self):
        self.platform = "taobao"
        self.driver = None
        self._temp_profile_dir: Optional[str] = None
        self._automation_window: Optional[str] = None
        self.onebound = OneBoundClient()

    def start(self):
        self._connect_driver()

    def close(self):
        if self.driver:
            cfg = _tb_cfg()
            # debugger 模式下连接的是用户已打开浏览器，不主动关闭，避免打断手动登录。
            if cfg["use_debugger"]:
                self.driver = None
                self._automation_window = None
            else:
                try:
                    self.driver.quit()
                except Exception:
                    pass
                self.driver = None
        if self._temp_profile_dir and os.path.exists(self._temp_profile_dir):
            try:
                shutil.rmtree(self._temp_profile_dir, ignore_errors=True)
            except Exception:
                pass
            self._temp_profile_dir = None

    def _service(self) -> Service:
        edge_driver_path = _tb_cfg()["edge_driver_path"]
        if edge_driver_path and os.path.isfile(edge_driver_path):
            return Service(executable_path=edge_driver_path)
        if _WDM_EDGE:
            try:
                # 优先使用 webdriver-manager 自动匹配；离线/网络受限时回退到 Selenium Manager。
                return Service(EdgeChromiumDriverManager().install())
            except Exception as exc:
                print(f"[TaobaoSpiderV3] webdriver-manager unavailable, fallback to Selenium Manager: {exc}")
        return Service()

    def _is_login_page(self, url: str, title: str) -> bool:
        u = (url or "").lower()
        t = title or ""
        if "login.taobao.com" in u:
            return True
        if "passport.taobao.com" in u or u.startswith("https://passport."):
            return True
        if "sec.taobao.com" in u and "verify" in u:
            return True
        if "登录" in t or "验证码" in t:
            return True
        return False

    def _prepare_debugger_tab(self) -> None:
        """debugger 模式：固定一个标签页给自动化，避免多标签时 get 到空白页。"""
        if not self.driver:
            return
        chosen = None
        for handle in self.driver.window_handles:
            try:
                self.driver.switch_to.window(handle)
                cur = self.driver.current_url or ""
                if self._is_login_page(cur, self.driver.title or ""):
                    continue
                if "taobao.com" in cur.lower() or "tmall.com" in cur.lower():
                    chosen = handle
                    break
            except Exception:
                continue
        if not chosen:
            try:
                self.driver.switch_to.new_window("tab")
                chosen = self.driver.current_window_handle
            except Exception:
                chosen = self.driver.window_handles[-1] if self.driver.window_handles else None
        self._automation_window = chosen

    def _switch_automation_tab(self) -> None:
        if not self.driver or not self._automation_window:
            return
        try:
            if self._automation_window in self.driver.window_handles:
                self.driver.switch_to.window(self._automation_window)
        except Exception:
            pass

    def _connect_driver(self) -> bool:
        cfg = _tb_cfg()
        with _TB_DRIVER_LOCK:
            if self.driver:
                try:
                    self.driver.current_url
                    if cfg["use_debugger"]:
                        self._switch_automation_tab()
                    return True
                except Exception:
                    self.driver = None
                    self._automation_window = None

            options = Options()
            if os.path.exists(cfg["edge_binary_path"]):
                options.binary_location = cfg["edge_binary_path"]
            options.add_argument("--disable-blink-features=AutomationControlled")
            options.add_argument("--window-size=1440,900")
            options.add_argument("--lang=zh-CN")

            if cfg["use_debugger"]:
                options.add_experimental_option(
                    "debuggerAddress", cfg["debugger_address"]
                )
                service = self._service()
            else:
                self._temp_profile_dir = tempfile.mkdtemp(prefix="tb-crawler-")
                options.add_argument(f"--user-data-dir={self._temp_profile_dir}")
                if cfg["headless"]:
                    options.add_argument("--headless=new")
                service = self._service()

            try:
                self.driver = webdriver.Edge(service=service, options=options)
                try:
                    self.driver.execute_script(
                        "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
                    )
                except Exception:
                    pass
                if cfg["use_debugger"]:
                    self._prepare_debugger_tab()
                    self._switch_automation_tab()
                return True
            except Exception as e:
                print(f"[TaobaoSpiderV3] connect failed: {e}")
                return False

    def _wait_for_search_results(self, keyword: str, page: int = 1, timeout: int = 25) -> bool:
        cfg = _tb_cfg()
        with _TB_DRIVER_LOCK:
            if not self._connect_driver():
                print("[TaobaoSpiderV3] cannot connect browser")
                return False

            offset = max(page - 1, 0) * 44
            # 第 1 页勿带 s=0：实测会导致搜索页标题为空、商品卡片永远为 0（timeout）
            if offset > 0:
                search_url = (
                    f"https://s.taobao.com/search?q={quote(keyword)}&s={offset}"
                )
            else:
                search_url = f"https://s.taobao.com/search?q={quote(keyword)}"
            self._switch_automation_tab()
            self.driver.get(search_url)
            time.sleep(2)
            grace = cfg["login_grace_seconds"]
            if grace > 0:
                for _ in range(grace):
                    cur = self.driver.current_url or ""
                    title = self.driver.title or ""
                    if self._is_login_page(cur, title):
                        time.sleep(1)
                        continue
                    break

            for i in range(timeout):
                time.sleep(1)
                try:
                    count = self.driver.execute_script(
                        'return document.querySelectorAll(\'[class*="doubleCard--"], '
                        '[class*="contentWrapAdapt"], [class*="Card--doubleCard"]\').length;'
                    )
                    if count and count > 0:
                        print(f"[TaobaoSpiderV3] {count} cards after {i+1}s")
                        time.sleep(2)
                        return True
                except Exception:
                    pass

            print("[TaobaoSpiderV3] timeout waiting for results")
            return False

    def _search_page(self, keyword: str, page: int) -> List[Dict]:
        print(f"[TaobaoSpiderV3] page {page}: {keyword}")
        if not self._wait_for_search_results(keyword, page):
            fb = self.onebound.taobao_search(keyword, page)
            return [self._from_api_row(x) for x in fb]

        with _TB_DRIVER_LOCK:
            self._switch_automation_tab()
            result = self.driver.execute_script(JS_EXTRACT)
        if not result:
            fb = self.onebound.taobao_search(keyword, page)
            return [self._from_api_row(x) for x in fb]

        try:
            raw_items = json.loads(result)
        except json.JSONDecodeError:
            fb = self.onebound.taobao_search(keyword, page)
            return [self._from_api_row(x) for x in fb]

        if isinstance(raw_items, dict) and "error" in raw_items:
            print(f"[TaobaoSpiderV3] JS error: {raw_items.get('error')}")
            fb = self.onebound.taobao_search(keyword, page)
            return [self._from_api_row(x) for x in fb]

        rows = []
        for raw in raw_items:
            price_raw = raw.get("price", "")
            try:
                price_val = float(re.sub(r"[^\d.]", "", str(price_raw)))
            except ValueError:
                price_val = 0.0
            if price_val <= 0:
                continue
            rows.append(self._normalize_raw(raw, price_val))

        if rows:
            return rows

        fb = self.onebound.taobao_search(keyword, page)
        return [self._from_api_row(x) for x in fb]

    @staticmethod
    def _from_api_row(x: dict) -> Dict:
        return {
            "platform": "taobao",
            "product_id": str(x.get("external_id", "")),
            "title": x.get("title", ""),
            "main_image": x.get("image_url", ""),
            "price": float(x.get("price", 0)),
            "original_price": None,
            "discount": None,
            "sales_volume": "",
            "good_rate": "",
            "shop_name": "",
            "product_url": x.get("url", ""),
        }

    def _normalize_raw(self, raw: dict, price_val: float) -> Dict:
        ext = str(raw.get("external_id", ""))
        url = raw.get("url", "")
        title = raw.get("title", "")
        # 第二层修复：若页面未提供 item_id，则基于 URL/标题生成稳定外部ID，
        # 避免被“信息不完整”规则整体丢弃（仅作用于淘宝 v3）。
        if not ext:
            seed = (url or "").strip() or (title or "").strip()
            if seed:
                ext = "tbx_" + hashlib.md5(seed.encode("utf-8", errors="ignore")).hexdigest()[:16]
        # 淘宝广告位常给超长 click.simba 链接，数据库 product_url 长度为 1000；
        # 有 item_id 时统一回填为标准详情链接，避免超长 URL 导致入库事务失败。
        if ext:
            if ext.isdigit() and "detail.tmall.com" in (url or ""):
                url = f"https://detail.tmall.com/item.htm?id={ext}"
            elif ext.isdigit():
                url = f"https://item.taobao.com/item.htm?id={ext}"
        if not url and ext:
            url = f"https://item.taobao.com/item.htm?id={ext}"
        if url and len(url) > 1000:
            url = url[:1000]
        return {
            "platform": self.platform,
            "product_id": ext,
            "title": raw.get("title", ""),
            "main_image": raw.get("image_url", ""),
            "price": price_val,
            "original_price": None,
            "discount": None,
            "sales_volume": "",
            "good_rate": "",
            "shop_name": "",
            "product_url": url,
        }

    def search_products(self, keyword: str, max_pages: int = 3) -> List[Dict]:
        all_rows: List[Dict] = []
        if not self.driver:
            self.start()
        for page in range(1, max_pages + 1):
            chunk = self._search_page(keyword, page)
            all_rows.extend(chunk)
            for p in chunk:
                self._save_product(p)
            if not chunk:
                break
            time.sleep(2)
        cfg = _tb_cfg()
        if (
            not all_rows
            and cfg["keep_browser_seconds"] > 0
            and not cfg["use_debugger"]
        ):
            print(
                f"[TaobaoSpiderV3] no rows, keep browser open "
                f"{cfg['keep_browser_seconds']}s for manual verify/login"
            )
            time.sleep(cfg["keep_browser_seconds"])
        return all_rows

    def _save_product(self, product: Dict):
        try:
            product_data = {
                "product_id": product["product_id"],
                "platform": product["platform"],
                "title": product["title"],
                "main_image": product.get("main_image") or "",
                "shop_name": product.get("shop_name") or "",
                "product_url": (product["product_url"] or "")[:1000],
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
                print(f"已保存淘宝商品: {product['title'][:30]}...")
        except Exception as e:
            print(f"保存淘宝商品失败: {e}")
            try:
                from extensions import db as sa_db

                sa_db.session.rollback()
            except Exception:
                pass

