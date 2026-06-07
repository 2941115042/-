"""
DrissionPage 浏览器会话（与 project0124 的 drission_base 对齐，去除了对 Flask-App ORM 的依赖）。

用于京东等平台：无登录访客抓取、Cookie 可选持久化、反爬页等待。
"""
from __future__ import annotations

import json
import logging
import os
import random
import time
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
COOKIE_DIR = ROOT / "cookies"


class DrissionBrowserSession:
    """管理 ChromiumPage、人类延迟、滚动、Cookie 与反爬检测。"""

    def __init__(self, platform_key: str):
        self.platform_key = platform_key
        self._page = None
        self._co = None
        self.require_login = os.getenv("CRAWLER_REQUIRE_LOGIN", "0") == "1"
        self.allow_cookie_reuse = os.getenv("CRAWLER_ALLOW_COOKIE_REUSE", "0") == "1"

    def _get_options(self):
        from DrissionPage import ChromiumOptions

        co = ChromiumOptions()
        edge_path = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
        if os.path.exists(edge_path):
            co.set_browser_path(edge_path)
        else:
            edge_path2 = r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"
            if os.path.exists(edge_path2):
                co.set_browser_path(edge_path2)

        user_data_dir = COOKIE_DIR / f"{self.platform_key}_profile"
        user_data_dir.mkdir(parents=True, exist_ok=True)
        co.set_user_data_path(str(user_data_dir))
        co.set_timeouts(base=10, page_load=30, script=15)
        return co

    def get_page(self):
        if self._page is not None:
            try:
                self._page.title
                return self._page
            except Exception:
                logger.warning("[%s] Drission 连接断开，重新创建", self.platform_key)
                self._page = None

        from DrissionPage import ChromiumPage

        self._co = self._get_options()
        self._page = ChromiumPage(self._co)
        logger.info("[%s] DrissionPage 已启动", self.platform_key)
        return self._page

    def close(self):
        if self._page:
            try:
                self._page.quit()
            except Exception:
                pass
            self._page = None

    def human_delay(self, min_sec: float = 1.0, max_sec: float = 3.0):
        time.sleep(random.uniform(min_sec, max_sec))

    def human_scroll(self, page, scroll_times: int = 3):
        for _ in range(scroll_times):
            scroll_height = random.randint(300, 800)
            page.scroll.down(scroll_height)
            time.sleep(random.uniform(0.5, 1.5))

    def check_anti_crawl(self, page) -> bool:
        title = ""
        try:
            title = page.title or ""
        except Exception:
            return True

        anti_keywords = [
            "访问频繁",
            "验证",
            "安全验证",
            "滑块",
            "异常请求",
            "请稍后再试",
            "Anti-Bot",
            "robot check",
            "blocked",
            "forbidden",
        ]
        body_text = ""
        try:
            body = page.ele("tag:body")
            body_text = body.text[:500] if body else ""
        except Exception:
            pass

        full = (title + " " + body_text).lower()
        for kw in anti_keywords:
            if kw.lower() in full:
                logger.warning("[%s] 疑似反爬: %s", self.platform_key, kw)
                return True
        return False

    def wait_anti_crawl(self, page, max_wait: int = 60) -> bool:
        start = time.time()
        while time.time() - start < max_wait:
            time.sleep(3)
            if not self.check_anti_crawl(page):
                return True
        return False

    def save_cookies(self, page):
        if not self.allow_cookie_reuse:
            return
        try:
            COOKIE_DIR.mkdir(parents=True, exist_ok=True)
            path = COOKIE_DIR / f"{self.platform_key}_cookies.json"
            cookies = page.cookies()
            path.write_text(json.dumps(cookies, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("[%s] 保存 Cookie 失败: %s", self.platform_key, exc)

    def load_cookies(self, page) -> bool:
        if not self.allow_cookie_reuse:
            return False
        path = COOKIE_DIR / f"{self.platform_key}_cookies.json"
        if not path.is_file():
            return False
        try:
            cookies = json.loads(path.read_text(encoding="utf-8"))
            page.set.cookies(cookies)
            return True
        except Exception as exc:
            logger.warning("[%s] 加载 Cookie 失败: %s", self.platform_key, exc)
            return False

