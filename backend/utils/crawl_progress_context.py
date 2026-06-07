"""Thread-local 当前采集任务上下文（供爬虫线程与 DB 钩子更新进度）。"""
from __future__ import annotations

import threading

_tls = threading.local()


def crawl_tls_set(task_id: int, platform: str, *, max_pages: int | None = None) -> None:
    _tls.task_id = task_id
    _tls.platform = platform
    if max_pages is not None:
        _tls.max_pages = int(max_pages)
    elif hasattr(_tls, "max_pages"):
        delattr(_tls, "max_pages")


def crawl_tls_clear() -> None:
    for k in ("task_id", "platform", "max_pages"):
        if hasattr(_tls, k):
            delattr(_tls, k)


def crawl_tls_get() -> tuple[int | None, str | None, int | None]:
    return (
        getattr(_tls, "task_id", None),
        getattr(_tls, "platform", None),
        getattr(_tls, "max_pages", None),
    )
