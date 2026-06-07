"""Versioned REST API."""
from __future__ import annotations

import json
import os
from decimal import Decimal, InvalidOperation
from typing import Any

from flask import Blueprint, jsonify, request

from sqlalchemy import select

from extensions import db as sa_db
from models.database import db
from models.orm_models import CrawlTask, Subscription, crawl_task_to_dict
from services.crawl_queue import enqueue_crawl_task

api_bp = Blueprint("api", __name__)

ALL_PLATFORMS = ["taobao", "jingdong", "pinduoduo", "suning"]

PLATFORM_NAMES = {
    "taobao": "淘宝",
    "jingdong": "京东",
    "pinduoduo": "拼多多",
    "suning": "苏宁",
}
PLATFORM_COLORS = {
    "taobao": "#ea580c",
    "jingdong": "#2563eb",
    "pinduoduo": "#dc2626",
    "suning": "#16a34a",
}


def _float_or_none(v: Any) -> float | None:
    if v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x


def _product_row_api(p: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": p["id"],
        "platform": p["platform"],
        "platform_sku": p.get("product_id"),
        "title": p["title"],
        "main_image": p.get("main_image"),
        "shop_name": p.get("shop_name"),
        "product_url": p["product_url"],
        "price": _float_or_none(p.get("price")),
        "original_price": _float_or_none(p.get("original_price")),
        "discount": _float_or_none(p.get("discount")),
        "sales_volume": p.get("sales_volume"),
        "good_rate": p.get("good_rate"),
        "record_date": str(p["record_date"]) if p.get("record_date") else None,
        "kept_reason": p.get("kept_reason"),
        "beaten_by": p.get("beaten_by"),
    }


@api_bp.route("/health")
def health():
    db_ok = db.connect()
    return jsonify({"status": "ok" if db_ok else "degraded", "database": db_ok})


@api_bp.get("/products/search")
def products_search():
    keyword = (request.args.get("q") or request.args.get("keyword") or "").strip()
    platform = request.args.get("platform", "").strip() or None
    if not keyword:
        return jsonify({"error": "missing_q", "message": "Query parameter q or keyword is required"}), 400

    rows = db.search_products(keyword, platform)
    return jsonify({"keyword": keyword, "platform": platform, "items": [_product_row_api(r) for r in rows]})


@api_bp.post("/crawl/tasks")
def create_crawl_task():
    body = request.get_json(silent=True) or {}
    keyword = (body.get("keyword") or "").strip()
    if not keyword:
        return jsonify({"error": "missing_keyword"}), 400

    platforms = body.get("platforms")
    if platforms is None:
        platforms = list(ALL_PLATFORMS)
    elif not platforms:
        platforms = list(ALL_PLATFORMS)
    if not isinstance(platforms, list):
        return jsonify({"error": "platforms_must_be_list"}), 400

    # 幂等去重：同关键词且 10 秒内仍在 pending/running 的任务视为重复提交，直接返回已有任务
    # 用 SQL 端 NOW() 比较，避免 Python 进程与 MySQL 服务器时区差导致的窗口偏移
    from sqlalchemy import text as _sa_text

    try:
        existing_id = sa_db.session.execute(
            _sa_text(
                "SELECT id FROM crawl_tasks "
                "WHERE keyword = :kw AND status IN ('pending', 'running') "
                "AND created_at >= NOW() - INTERVAL 10 SECOND "
                "ORDER BY id DESC LIMIT 1"
            ),
            {"kw": keyword},
        ).scalar()
    except Exception:
        existing_id = None  # 兼容非 MySQL/未来迁移；查询失败则走原有创建逻辑
    if existing_id:
        existing = sa_db.session.get(CrawlTask, int(existing_id))
        if existing is not None:
            return jsonify(crawl_task_to_dict(existing)), 202

    max_pages = int(body.get("max_pages") or 2)
    task = CrawlTask(keyword=keyword, max_pages=max_pages, status="pending")
    task.set_platforms(platforms)
    sa_db.session.add(task)
    sa_db.session.commit()

    use_celery = os.getenv("USE_CELERY", "0") == "1"
    celery_id = enqueue_crawl_task(task.id, use_celery=use_celery)
    if celery_id:
        task.celery_task_id = celery_id
        sa_db.session.commit()

    return jsonify(crawl_task_to_dict(task)), 202


@api_bp.get("/crawl/tasks/<int:task_id>")
def get_crawl_task(task_id: int):
    task = sa_db.session.get(CrawlTask, task_id)
    if not task:
        return jsonify({"error": "not_found"}), 404
    resp = jsonify(crawl_task_to_dict(task))
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    resp.headers["Pragma"] = "no-cache"
    return resp


@api_bp.get("/crawl/tasks")
def list_crawl_tasks():
    limit = min(int(request.args.get("limit", 20)), 100)
    stmt = select(CrawlTask).order_by(CrawlTask.id.desc()).limit(limit)
    rows = sa_db.session.scalars(stmt).all()
    resp = jsonify({"items": [crawl_task_to_dict(t) for t in rows]})
    resp.headers["Cache-Control"] = "no-store"
    return resp


@api_bp.get("/crawl/tasks/<int:task_id>/products")
def crawl_task_products(task_id: int):
    """获取采集任务关联的商品数据，支持平台筛选和排序。"""
    task = sa_db.session.get(CrawlTask, task_id)
    if not task:
        return jsonify({"error": "not_found"}), 404

    platform = request.args.get("platform", "").strip() or None
    sort = request.args.get("sort", "price_asc").strip()
    keyword = (task.keyword or "").strip()

    raw_summary = None
    if task.result_summary_json:
        try:
            raw_summary = json.loads(task.result_summary_json)
        except json.JSONDecodeError:
            raw_summary = None

    use_product_ids = False
    product_ids: list[int] = []
    if isinstance(raw_summary, dict) and "product_ids" in raw_summary:
        pi = raw_summary.get("product_ids")
        if isinstance(pi, list):
            use_product_ids = True
            for x in pi:
                try:
                    product_ids.append(int(x))
                except (TypeError, ValueError):
                    continue

    if use_product_ids:
        rows = db.get_products_by_ids(product_ids, platform)
    else:
        rows = db.search_products_for_crawl_task(keyword, platform, task)

    pc = None
    if isinstance(raw_summary, dict):
        pc = raw_summary.get("product_comparisons")
        if not isinstance(pc, dict):
            pc = None
    rows = db.attach_crawl_comparisons(rows, pc)

    # 排序
    if sort == "price_desc":
        rows.sort(key=lambda r: float(r.get("price") or 0), reverse=True)
    elif sort == "price_asc":
        rows.sort(key=lambda r: float(r.get("price") or 0))

    items = [_product_row_api(r) for r in rows]

    # 统计各平台数量
    platform_counts = {}
    for item in items:
        p = item["platform"]
        platform_counts[p] = platform_counts.get(p, 0) + 1

    raw_total = 0
    if isinstance(raw_summary, dict):
        rc = raw_summary.get("raw_counts")
        if isinstance(rc, dict):
            raw_total = sum(int(v) for v in rc.values())

    body = {
        "task_id": task_id,
        "keyword": keyword,
        "total": len(items),
        "raw_total": raw_total,
        "ingested_total": len(items),
        "platform_counts": platform_counts,
        "items": items,
    }
    if isinstance(raw_summary, dict) and raw_summary.get("discarded_count"):
        body["discarded_count"] = int(raw_summary["discarded_count"])
        sample = raw_summary.get("discarded_sample")
        if sample is None:
            sample = raw_summary.get("discarded_items") or []
        body["discarded_items"] = sample
        reasons = raw_summary.get("discarded_reasons")
        if isinstance(reasons, dict) and reasons:
            body["discarded_reasons"] = reasons

    resp = jsonify(body)
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _multi_platform_series(keyword: str) -> dict[str, Any]:
    group = db.get_cross_platform_by_keyword(keyword)
    if not group:
        return {
            "dates": [],
            "series": {},
            "lowest_platform": None,
            "lowest_price": None,
        }
    all_dates: set[str] = set()
    raw_series: dict[str, dict[str, float]] = {}
    lowest_plat = None
    lowest_val = None
    for p in group:
        plat = p["platform"]
        hist = db.get_price_history(int(p["id"]))
        mapping = {str(h["record_date"]): float(h["price"]) for h in hist}
        raw_series[plat] = mapping
        all_dates.update(mapping.keys())
        cp = p.get("price")
        if cp is not None:
            fv = float(cp)
            if lowest_val is None or fv < lowest_val:
                lowest_val = fv
                lowest_plat = plat
    dates_sorted = sorted(all_dates)
    series_out: dict[str, list[float | None]] = {}
    for plat, m in raw_series.items():
        series_out[plat] = [m.get(d) for d in dates_sorted]
    return {
        "dates": dates_sorted,
        "series": series_out,
        "lowest_platform": lowest_plat,
        "lowest_price": lowest_val,
    }


@api_bp.get("/compare/series")
def compare_series():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify({"error": "missing_q"}), 400
    return jsonify(_multi_platform_series(q))


@api_bp.get("/compare/series/detail")
def compare_series_detail():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify({"error": "missing_q"}), 400
    return jsonify(db.get_compare_series_detail(q))


@api_bp.get("/products/<int:product_id>/forecast")
def product_forecast(product_id: int):
    hist = db.get_price_history(product_id)
    dates = [str(h["record_date"]) for h in hist]
    prices = [float(h["price"]) for h in hist]
    mmb_pts = db.get_manmanbuy_price_points(product_id)
    mmb_meta = db.get_manmanbuy_insight(product_id)
    mmb_dates: list[str] = []
    mmb_prices: list[float] = []
    for row in sorted(
        mmb_pts,
        key=lambda x: (x.get("price_date") or ""),
    ):
        d = row.get("price_date")
        pr = row.get("price")
        if d and pr is not None:
            mmb_dates.append(str(d))
            mmb_prices.append(float(pr))
    from services.price_forecast import forecast_dates_after, linear_forecast_with_meta

    raw_days = request.args.get("days", default="7")
    try:
        days_i = int(raw_days)
    except (TypeError, ValueError):
        days_i = 7
    horizon = min(max(days_i, 1), 90)
    meta = linear_forecast_with_meta(prices, horizon)
    fut = meta.get("forecast") or []
    fut_labels = forecast_dates_after(dates[-1], horizon) if dates else []
    return jsonify(
        {
            "historical": {"dates": dates, "prices": prices},
            "manmanbuy": {"dates": mmb_dates, "prices": mmb_prices},
            "manmanbuy_meta": mmb_meta,
            "forecast": {"labels": fut_labels, "prices": fut},
            "forecast_meta": {
                "trend": meta.get("trend"),
                "floor": meta.get("floor"),
                "cap": meta.get("cap"),
                "avg": meta.get("avg"),
            },
            "note": "线性外推演示，不构成购买建议",
        }
    )


@api_bp.get("/search/suggest")
def search_suggest():
    q = request.args.get("q", "").strip()
    items = db.search_title_suggestions(q, 10)
    return jsonify({"q": q, "items": items})


@api_bp.get("/home/category-hot/<int:root_id>")
def home_category_hot(root_id):
    raw = request.args.getlist("platform")
    plats = [x for x in raw if x in ALL_PLATFORMS] or list(ALL_PLATFORMS)
    rows = db.get_hot_under_category_root(root_id, plats, 4)
    return jsonify({"items": [_product_row_api(r) for r in rows]})


def _home_hot_feed(limit: int = 32, platform: str | None = None) -> list:
    rows = db.get_hot_products(limit, platform=platform)
    if not rows:
        rows = db.get_recent_products(limit, platform=platform)
    return rows


@api_bp.get("/home")
def home_feed():
    plat = (request.args.get("platform") or "").strip()
    if plat not in ALL_PLATFORMS:
        plat = ""

    # 分页/筛选参数（全部可选；未传则保留旧行为）
    page = request.args.get("page", type=int)
    page_size = request.args.get("page_size", type=int)
    pmin = request.args.get("price_min", type=float)
    pmax = request.args.get("price_max", type=float)
    sort_by = (request.args.get("sort_by") or "").strip().lower()
    if sort_by not in ("latest", "earliest"):
        sort_by = "latest"
    use_pagination = page is not None or page_size is not None or pmin is not None or pmax is not None

    stats = db.get_home_stats()
    platform_stats = db.get_platform_stats()
    category_tree: list = []
    try:
        from flask import current_app

        if current_app.config.get("SHOW_CATEGORY_NAV", True):
            category_tree = db.get_category_nav_tree()
    except Exception:
        category_tree = []

    payload: dict = {
        "stats": stats,
        "platform_stats": platform_stats,
        "category_tree": category_tree,
        "filter_platform": plat,
        "platform_names": PLATFORM_NAMES,
        "platform_colors": PLATFORM_COLORS,
    }

    if use_pagination:
        cur_page = max(1, page or 1)
        size = max(1, min(page_size or 8, 60))
        rows, total = db.get_paginated_feed(
            platform=plat or None,
            price_min=pmin,
            price_max=pmax,
            sort_by=sort_by,
            page=cur_page,
            page_size=size,
        )
        total_pages = (total + size - 1) // size if total else 0
        payload.update(
            {
                "feed": [_product_row_api(r) for r in rows],
                "today_drops": [],  # 分页模式不再返回降价列表，前端也已不展示
                "current_page": cur_page,
                "page_size": size,
                "total_count": total,
                "total_pages": total_pages,
                "sort_by": sort_by,
                "price_min": pmin,
                "price_max": pmax,
            }
        )
    else:
        feed = _home_hot_feed(32, plat or None)
        drops = db.get_today_price_drops([plat] if plat else list(ALL_PLATFORMS), 16)
        payload.update(
            {
                "feed": [_product_row_api(r) for r in feed],
                "today_drops": [_product_row_api(r) for r in drops],
            }
        )

    return jsonify(payload)


@api_bp.get("/stats/platform")
def stats_platform():
    return jsonify({"stats": db.get_platform_stats()})


@api_bp.get("/stats/price-drops")
def stats_price_drops():
    limit = min(int(request.args.get("limit", 16)), 64)
    plat = (request.args.get("platform") or "").strip()
    plats = [plat] if plat in ALL_PLATFORMS else list(ALL_PLATFORMS)
    drops = db.get_today_price_drops(plats, limit)
    return jsonify({"items": [_product_row_api(r) for r in drops]})


@api_bp.get("/products/<int:product_id>/detail")
def product_detail_bundle(product_id: int):
    from services.auth_service import current_user
    from services.detail_api import build_product_detail_payload

    keyword = (request.args.get("keyword") or "").strip()
    focus = request.args.get("focus", type=int)
    refresh_mmb = request.args.get("refresh_mmb") == "1"
    u = current_user()
    payload = build_product_detail_payload(
        product_id,
        keyword=keyword,
        focus=focus,
        refresh_mmb=refresh_mmb,
        browse_user_id=u.id if u else None,
    )
    if not payload:
        return jsonify({"error": "not_found"}), 404
    payload["platform_names"] = PLATFORM_NAMES
    payload["platform_colors"] = PLATFORM_COLORS
    return jsonify(payload)


@api_bp.post("/products/<int:product_id>/manmanbuy")
def product_manmanbuy_fetch(product_id: int):
    """按站内商品 ID 拉取慢慢买（使用该平台 SKU）。"""
    body = request.get_json(silent=True) or {}
    force = bool(body.get("force", True))
    row = db.get_product_by_id(product_id)
    if not row:
        return jsonify({"error": "not_found"}), 404
    from services.manmanbuy_service import ensure_manmanbuy_history

    # 把站内商品当前价作为爬虫 sanity 基准：避免慢慢买把万元 ThinkPad
    # 错配到 10 元小商品的整组历史价污染数据库
    ref_price = None
    try:
        rp = row.get("price")
        if rp is not None:
            rp_f = float(rp)
            if rp_f > 0:
                ref_price = rp_f
    except (TypeError, ValueError):
        ref_price = None

    out = ensure_manmanbuy_history(
        str(row.get("product_id") or ""),
        row.get("platform") or "jingdong",
        (row.get("title") or "")[:500],
        row.get("product_url") or "",
        force=force,
        reference_price=ref_price,
    )
    return jsonify(out)


@api_bp.get("/categories/nav")
def categories_nav():
    from flask import current_app

    if not current_app.config.get("SHOW_CATEGORY_NAV", True):
        return jsonify({"items": []})
    return jsonify({"items": db.get_category_nav_tree()})


@api_bp.get("/categories/<int:category_id>/products")
def category_products(category_id: int):
    platform = (request.args.get("platform") or "").strip() or None
    brand = (request.args.get("brand") or "").strip() or None
    pmin = request.args.get("pmin", type=float)
    pmax = request.args.get("pmax", type=float)
    sort = (request.args.get("sort") or "price_asc").strip()
    if sort not in ("price_asc", "price_desc", "date_desc"):
        sort = "price_asc"
    bc = db.get_category_breadcrumbs(category_id)
    if not bc:
        return jsonify({"error": "category_not_found"}), 404
    products = db.search_products_by_category(
        category_id,
        platform=platform,
        brand_kw=brand,
        price_min=pmin,
        price_max=pmax,
        sort=sort,
        limit=120,
    )
    return jsonify(
        {
            "category_id": category_id,
            "breadcrumbs": bc,
            "items": [_product_row_api(r) for r in products],
            "platform": platform,
            "brand": brand,
            "pmin": pmin,
            "pmax": pmax,
            "sort": sort,
        }
    )


@api_bp.get("/categories/suggest")
def categories_suggest():
    title = (request.args.get("title") or request.args.get("q") or "").strip()
    if not title:
        return jsonify({"error": "missing_title"}), 400
    from services.categorization_service import get_category_suggestions

    raw = get_category_suggestions(title)
    return jsonify(
        {
            "suggestions": [
                {"id": x.get("id"), "path": x.get("path"), "score": x.get("score")} for x in raw
            ]
        }
    )


@api_bp.post("/auth/login")
def api_auth_login():
    from services.auth_service import login_session, verify_login
    from services.subscription_service import refresh_subscriptions_for_user

    body = request.get_json(silent=True) or {}
    user = verify_login(body.get("username", ""), body.get("password", ""))
    if not user:
        return jsonify({"error": "invalid_credentials"}), 401
    login_session(user)
    refresh_subscriptions_for_user(user.id)
    return jsonify({"ok": True, "user": {"id": user.id, "username": user.username}})


@api_bp.post("/auth/logout")
def api_auth_logout():
    from services.auth_service import logout_session

    logout_session()
    return jsonify({"ok": True})


@api_bp.get("/auth/me")
def api_auth_me():
    from services.auth_service import current_user

    u = current_user()
    if not u:
        return jsonify({"user": None})
    return jsonify({"user": {"id": u.id, "username": u.username}})


@api_bp.post("/auth/register")
def api_auth_register():
    from services.auth_service import login_session, register_user

    body = request.get_json(silent=True) or {}
    user, err = register_user(body.get("username", ""), body.get("password", ""))
    if not user:
        return jsonify({"error": err or "register_failed"}), 400
    login_session(user)
    return jsonify({"ok": True, "user": {"id": user.id, "username": user.username}})


def _subscription_api_dict(
    s: Subscription, historical_min: float | None = None
) -> dict[str, Any]:
    p = s.product
    title = (p.title if p else "") or ""
    plat = p.platform if p else None
    prod_updated = (
        p.updated_at.strftime("%Y-%m-%d %H:%M:%S")
        if (p is not None and p.updated_at is not None)
        else None
    )
    return {
        "id": s.id,
        "product_id": s.product_id,
        "product_title": title[:200],
        "keyword": s.keyword,
        "last_price": float(s.last_price) if s.last_price is not None else None,
        "last_direction": s.last_direction,
        "last_check_at": s.last_check_at.strftime("%Y-%m-%d %H:%M:%S") if s.last_check_at else None,
        "platform": plat,
        # 新增：目标价配置与历史最低、商品最后更新时间，前端订阅页直接渲染
        "target_price": float(s.target_price) if s.target_price is not None else None,
        "notify_on_target": bool(s.notify_on_target),
        "historical_min": float(historical_min) if historical_min is not None else None,
        "product_updated_at": prod_updated,
    }


def _subscriptions_list_response():
    from services.auth_service import current_user
    from services.subscription_service import (
        acknowledge_subscription_price_alerts,
        refresh_subscriptions_for_user,
    )

    u = current_user()
    if not u:
        return jsonify({"error": "unauthorized"}), 401
    refresh_subscriptions_for_user(u.id)
    acknowledge_subscription_price_alerts(u.id)
    rows = sa_db.session.scalars(
        select(Subscription).where(Subscription.user_id == u.id).order_by(Subscription.id.desc())
    ).all()
    # batch 查所有订阅商品的历史最低，避免 N+1
    hist_mins = db.get_historical_min_prices([s.product_id for s in rows]) if rows else {}
    return jsonify(
        {
            "subscriptions": [
                _subscription_api_dict(s, hist_mins.get(s.product_id)) for s in rows
            ]
        }
    )


@api_bp.get("/user/subscriptions")
def api_user_subscriptions():
    return _subscriptions_list_response()


@api_bp.get("/subscriptions")
def api_subscriptions_list():
    """当前登录用户的订阅列表（与 /user/subscriptions 等价）。

    部分反向代理 / 网关会对路径中的 ``user`` 分段误拦截，故提供无前缀别名。
    """
    return _subscriptions_list_response()


def _subscription_alerts_response():
    from services.auth_service import current_user
    from services.subscription_service import count_subscription_price_alerts

    u = current_user()
    if not u:
        return jsonify({"error": "unauthorized"}), 401
    n = count_subscription_price_alerts(u.id)
    disp = "99+" if n > 99 else (str(n) if n else "")
    return jsonify({"count": n, "display": disp})


@api_bp.get("/user/alerts")
def api_user_alerts():
    return _subscription_alerts_response()


@api_bp.get("/alerts")
def api_alerts():
    """订阅价格变动未读数（与 /user/alerts 等价，路径别名）。"""
    return _subscription_alerts_response()


@api_bp.post("/products/<int:product_id>/subscribe")
def api_product_subscribe(product_id: int):
    from services.auth_service import current_user
    from services.subscription_service import subscribe_product

    u = current_user()
    if not u:
        return jsonify({"error": "unauthorized"}), 401
    body = request.get_json(silent=True) or {}
    keyword = (body.get("keyword") or "").strip()
    tp_raw = (body.get("target_price") or "").strip()
    target_price = None
    if tp_raw:
        try:
            target_price = Decimal(tp_raw)
            if target_price <= 0:
                target_price = None
        except (InvalidOperation, ValueError):
            target_price = None
    ok, err = subscribe_product(u.id, product_id, keyword, target_price=target_price)
    if ok:
        return jsonify({"ok": True, "message": "已加入订阅；登录时会根据数据库最新价格刷新涨跌。"})
    return jsonify({"error": err or "subscribe_failed"}), 400


@api_bp.post("/subscriptions/<int:sub_id>/target")
def api_subscription_update_target(sub_id: int):
    """更新订阅的目标价与提醒开关。

    Body: {"target_price": "199.00" | "" | null, "notify_on_target": true | false}
    target_price 为空字符串 / null / <=0 时表示清除目标价。
    """
    from services.auth_service import current_user

    u = current_user()
    if not u:
        return jsonify({"error": "unauthorized"}), 401
    sub = sa_db.session.get(Subscription, sub_id)
    if not sub or sub.user_id != u.id:
        return jsonify({"error": "not_found"}), 404

    body = request.get_json(silent=True) or {}
    raw = body.get("target_price")
    raw_str = "" if raw is None else str(raw).strip()
    if raw_str:
        try:
            tp = Decimal(raw_str)
            if tp <= 0:
                sub.target_price = None
            else:
                sub.target_price = tp
        except (InvalidOperation, ValueError):
            return jsonify({"error": "invalid_target_price"}), 400
    else:
        sub.target_price = None
    sub.notify_on_target = bool(body.get("notify_on_target", True))
    sa_db.session.commit()

    hist_min = db.get_historical_min_prices([sub.product_id]).get(sub.product_id)
    return jsonify({"ok": True, "subscription": _subscription_api_dict(sub, hist_min)})


@api_bp.post("/subscriptions/<int:sub_id>/crawl")
def api_subscription_queue_crawl(sub_id: int):
    from services.auth_service import current_user

    u = current_user()
    if not u:
        return jsonify({"error": "unauthorized"}), 401
    sub = sa_db.session.get(Subscription, sub_id)
    if not sub or sub.user_id != u.id:
        return jsonify({"error": "not_found"}), 404
    task = CrawlTask(keyword=sub.keyword, max_pages=2, status="pending")
    task.set_platforms(list(ALL_PLATFORMS))
    sa_db.session.add(task)
    sa_db.session.commit()
    use_celery = os.getenv("USE_CELERY", "0") == "1"
    celery_id = enqueue_crawl_task(task.id, use_celery=use_celery)
    if celery_id:
        task.celery_task_id = celery_id
        sa_db.session.commit()
    return jsonify(
        {
            "ok": True,
            "message": f"已为「{sub.keyword}」创建采集任务 #{task.id}，请在爬虫中心查看进度。",
            "task_id": task.id,
        }
    )


@api_bp.get("/products/<int:product_id>/similar")
def api_product_similar(product_id: int):
    kw = (request.args.get("keyword") or "").strip()
    rows = db.get_similar_products(product_id, kw, 16) if kw else db.get_similar_products(product_id, "精选", 16)
    return jsonify({"items": [_product_row_api(r) for r in rows]})


@api_bp.get("/products/<int:product_id>/price-history")
def api_product_price_history(product_id: int):
    hist = db.get_price_history(product_id)
    return jsonify({"items": hist})


@api_bp.get("/analysis/center")
def api_analysis_center():
    raw_plats = request.args.getlist("p")
    plats = [x for x in raw_plats if x in ALL_PLATFORMS]
    if not plats:
        plats = list(ALL_PLATFORMS)
    try:
        days_i = int(request.args.get("days", 30))
    except (TypeError, ValueError):
        days_i = 30
    days_i = max(7, min(days_i, 365))
    bundle = db.get_analysis_center_data(plats, days=days_i)
    bundle["platform_names"] = PLATFORM_NAMES
    bundle["platform_colors"] = PLATFORM_COLORS
    return jsonify(bundle)

