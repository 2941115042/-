"""京东主图 URL 规范化。

列表页 JSON 中的 imageUrl 常为 ``https://img*.360buyimg.com/jfs/t1/...``（无 ``n1`` 段），
直接 GET 会得到 404；需规范为 ``.../n1/jfs/t1/...`` 方可拉取。
"""
from __future__ import annotations

from urllib.parse import urlparse, urlunparse


def normalize_jd_cdn_image_url(url: str | None) -> str:
    if not url:
        return ""
    u = str(url).strip()
    if not u:
        return ""
    if u.startswith("//"):
        u = "https:" + u
    if not u.startswith("http"):
        u = "https://img14.360buyimg.com/" + u.lstrip("/")
    try:
        p = urlparse(u)
        host = (p.hostname or "").lower()
        if "360buyimg.com" not in host and "360buyimg.cn" not in host:
            return u
        path = p.path or ""
        if path.startswith("/n1/") or path.startswith("/n2/") or path.startswith("/n3/"):
            return u
        if path.startswith("/jfs/"):
            new_path = "/n1" + path
            return urlunparse((p.scheme, p.netloc, new_path, p.params, p.query, p.fragment))
        return u
    except Exception:
        return u
