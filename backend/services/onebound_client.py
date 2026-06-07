"""
可选 OneBound API 兜底（与 project0124 对齐）。未配置 URL/key 时所有方法返回空列表。
"""
from __future__ import annotations

import logging
import os
from typing import Any

import requests

logger = logging.getLogger(__name__)


class OneBoundClient:
    def __init__(
        self,
        api_url: str | None = None,
        api_key: str | None = None,
        api_secret: str | None = None,
    ):
        self.api_url = (api_url or os.getenv("ONEBOUND_API_URL", "")).strip()
        self.api_key = (api_key or os.getenv("ONEBOUND_API_KEY", "")).strip()
        self.api_secret = (api_secret or os.getenv("ONEBOUND_API_SECRET", "")).strip()

    @property
    def enabled(self) -> bool:
        return bool(self.api_url and self.api_key)

    def taobao_search(self, keyword: str, page: int = 1) -> list[dict[str, Any]]:
        if not self.enabled:
            return []
        params = {
            "key": self.api_key,
            "secret": self.api_secret,
            "q": keyword,
            "page": page,
        }
        try:
            resp = requests.get(self.api_url, params=params, timeout=15)
            resp.raise_for_status()
            payload = resp.json()
        except Exception as exc:
            logger.warning("[onebound] request failed: %s", exc)
            return []

        rows = []
        for key in ("items", "result", "data", "list"):
            value = payload.get(key) if isinstance(payload, dict) else None
            if isinstance(value, list):
                rows = value
                break
            if isinstance(value, dict):
                for subkey in ("items", "list", "data"):
                    sub = value.get(subkey)
                    if isinstance(sub, list):
                        rows = sub
                        break
                if rows:
                    break

        normalized = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            title = row.get("title") or row.get("name") or ""
            price = row.get("price") or row.get("zk_final_price") or row.get("final_price")
            item_id = str(row.get("item_id") or row.get("num_iid") or row.get("id") or "")
            url = row.get("detail_url") or row.get("url") or ""
            image_url = row.get("pict_url") or row.get("pic_url") or row.get("image") or ""
            if not title or not price or not item_id:
                continue
            try:
                price_f = float(str(price).replace(",", ""))
            except ValueError:
                continue
            normalized.append(
                {
                    "title": str(title),
                    "price": price_f,
                    "image_url": str(image_url),
                    "url": str(url),
                    "external_id": item_id,
                    "platform": "taobao",
                }
            )
        return normalized

