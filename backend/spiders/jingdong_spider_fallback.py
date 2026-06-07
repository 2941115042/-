"""
京东双链路：优先当前 Selenium「re.m.jd.com + data-item」主方案；无数据或异常时自动切换 DrissionPage（project0124/jd_crawler_dp 同类实现）。

环境变量：
  JD_DP_FALLBACK=0 — 关闭备用，仅用主方案（与旧行为一致）
  JD_ENGINE=drission — 仅使用 DrissionPage，不走本包装类（由 spider_manager 处理）
"""
from __future__ import annotations

import logging
import os
from typing import Dict, List, Optional

from spiders.jingdong_drission_spider import JingdongDrissionSpider
from spiders.jingdong_spider import JingdongSpider

logger = logging.getLogger(__name__)

_FALLBACK_ON = (os.getenv("JD_DP_FALLBACK") or "1").strip().lower() not in ("0", "false", "no", "off")


class JingdongSpiderWithFallback:
    """主：JingdongSpider；备：JingdongDrissionSpider（无痕失败时再启动第二条浏览器实例）。"""

    platform = "jingdong"

    def __init__(self) -> None:
        self._primary = JingdongSpider()
        self._fallback: Optional[JingdongDrissionSpider] = None

    def start(self) -> None:
        self._primary.start()

    def close(self) -> None:
        self._primary.close()
        if self._fallback:
            try:
                self._fallback.close()
            except Exception:
                pass
            self._fallback = None

    def search_products(self, keyword: str, max_pages: int = 3) -> List[Dict]:
        out: List[Dict] = []
        if not _FALLBACK_ON:
            return self._primary.search_products(keyword, max_pages)

        try:
            out = self._primary.search_products(keyword, max_pages)
        except Exception as exc:
            logger.warning("[jd] 主方案异常，将尝试 Drission 备用: %s", exc, exc_info=False)
            out = []

        if out:
            return out

        logger.info("[jd] 主方案未返回商品（可能登录/风控），启用 DrissionPage 备用采集")
        fb = JingdongDrissionSpider()
        self._fallback = fb
        try:
            fb.start()
            return fb.search_products(keyword, max_pages)
        finally:
            try:
                fb.close()
            except Exception:
                pass
            self._fallback = None
