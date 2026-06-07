"""Simple linear trend for demo price prediction (not financial advice)."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any


def linear_forecast_prices(prices: list[float], horizon: int = 7) -> list[float]:
    """
    最小二乘直线外推，并对预测值做边界约束，避免出现明显负价或离奇高价。
    """
    n = len(prices)
    if n < 2:
        return []
    hist = [float(p) for p in prices]
    x_mean = (n - 1) / 2.0
    y_mean = sum(hist) / n
    num = sum((i - x_mean) * (hist[i] - y_mean) for i in range(n))
    den = sum((i - x_mean) ** 2 for i in range(n)) or 1.0
    b = num / den
    a = y_mean - b * x_mean
    raw = [a + b * (n + k - 1) for k in range(1, horizon + 1)]

    lo = min(hist)
    hi = max(hist)
    avg = y_mean
    if hi <= 0:
        return [round(max(0.0, p), 2) for p in raw]
    floor_v = max(0.0, lo * 0.3)
    cap_v = hi * 1.5

    out: list[float] = []
    for p in raw:
        c = max(floor_v, min(cap_v, p))
        if c < 0:
            c = floor_v
        out.append(round(c, 2))
    return out


def forecast_dates_after(last_historical_date_str: str, horizon: int) -> list[str]:
    """ISO calendar dates for the `horizon` days after the last known history date."""
    try:
        base = datetime.strptime(last_historical_date_str, "%Y-%m-%d").date()
    except ValueError:
        base = date.today()
    return [(base + timedelta(days=i + 1)).isoformat() for i in range(horizon)]


def linear_forecast_with_meta(
    prices: list[float],
    horizon: int = 7,
) -> dict[str, Any]:
    """供 API 使用：返回预测值与约束区间说明。"""
    n = len(prices)
    hist = [float(p) for p in prices]
    fut = linear_forecast_prices(hist, horizon)
    if n < 2:
        return {
            "forecast": fut,
            "trend": "insufficient_data",
            "floor": None,
            "cap": None,
            "avg": None,
        }
    lo, hi = min(hist), max(hist)
    avg = sum(hist) / n
    floor_v = max(0.0, lo * 0.3) if lo > 0 else 0.0
    cap_v = hi * 1.5 if hi > 0 else 0.0
    b = 0.0
    if n >= 2:
        x_mean = (n - 1) / 2.0
        y_mean = avg
        num = sum((i - x_mean) * (hist[i] - y_mean) for i in range(n))
        den = sum((i - x_mean) ** 2 for i in range(n)) or 1.0
        b = num / den
    if b > 0.5:
        trend = "rising"
    elif b < -0.5:
        trend = "falling"
    else:
        trend = "stable"
    return {
        "forecast": fut,
        "trend": trend,
        "floor": round(floor_v, 4),
        "cap": round(cap_v, 4),
        "avg": round(avg, 4),
    }
