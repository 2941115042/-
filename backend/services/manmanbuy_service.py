"""
慢慢买历史价格：搜索 → 匹配商品 → 解析图表（HTML 优先，其次 OCR）→ 写入 price_history_external。

触发方式（按需，非打开详情即爬）：
    前端「获取慢慢买历史数据」→ POST ``/api/v1/products/<id>/manmanbuy``，
    或带 ``refresh_mmb=1`` 请求详情。详情首屏默认 ``click_to_fetch``，不会在用户未确认时启动爬虫。

浏览器：
    默认优先 Edge；可通过环境变量 ``MANMANBUY_BROWSER_PATH`` 指定可执行文件路径，
    与你在 Edge 下验证的选择器/页面结构保持一致。

实现： spiders.manmanbuy_spider.ManmanbuySpider；入库： services.price_history_service。
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from services.price_history_service import (
    PriceHistoryService,
    ensure_manmanbuy_history,
)

__all__ = [
    "PriceHistoryService",
    "ensure_manmanbuy_history",
    "fetch_manmanbuy_history",
]


def fetch_manmanbuy_history(
    external_product_id: str,
    platform: str,
    title: str,
    source_url: str = "",
    *,
    force: bool = False,
    reference_price: Optional[float] = None,
) -> Dict[str, Any]:
    """与 ensure_manmanbuy_history 相同，便于按「服务模块」命名导入。"""
    return ensure_manmanbuy_history(
        external_product_id,
        platform,
        title,
        source_url,
        force=force,
        reference_price=reference_price,
    )
