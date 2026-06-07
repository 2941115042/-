"""Server-rendered pages and legacy JSON used by templates."""
from __future__ import annotations

import logging
import os
import re
import base64
import requests
from io import BytesIO
from urllib.parse import urlparse, unquote

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
    Response,
)

from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from application.routes.auth import login_required
from extensions import db as sa_db
from models.database import db
from models.orm_models import CrawlTask, Subscription
from services.auth_service import current_user
from services.crawl_queue import enqueue_crawl_task
from services.subscription_service import (
    acknowledge_subscription_price_alerts,
    refresh_subscriptions_for_user,
    subscribe_product,
)
from utils.jd_image_url import normalize_jd_cdn_image_url

web_bp = Blueprint("web", __name__)
logger = logging.getLogger(__name__)

_PLATFORM = re.compile(r"^img\d*\.jd\.com$|^m\.360buyimg\.com$")


def _allowed_product_image_proxy_url(url: str) -> bool:
    """允许主流电商平台图床域名，避免开放代理成 SSRF。"""
    try:
        p = urlparse(url.strip())
        if p.scheme not in ("http", "https"):
            return False
        host = (p.hostname or "").lower()
        if not host:
            return False
        if host in ("localhost", "127.0.0.1", "0.0.0.0") or host.startswith("192.168."):
            return False
        if host.startswith("10."):
            return False
        # 京东系
        if "360buyimg.com" in host or "360buyimg.cn" in host:
            return True
        if "jdcdn.com" in host or "jcloudcdn.com" in host:
            return True
        if _PLATFORM.match(host) or host == "img.jd.com":
            return True
        # 苏宁
        if "suning.com" in host or "suning.cn" in host or "cnsuning.com" in host:
            return True
        # 阿里 / 淘宝 / 天猫
        if (
            "alicdn.com" in host
            or "alibaba.com" in host
            or "tbcdn.cn" in host
            or host.endswith(".taobao.com")
            or host.endswith(".tmall.com")
        ):
            return True
        # 拼多多
        if "pddpic.com" in host or "pinduoduo.com" in host or "yangkeduo.com" in host:
            return True
        return False
    except Exception:
        return False


def _referer_for_proxied_image(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        host = ""
    if "suning" in host:
        return "https://www.suning.com/"
    if any(x in host for x in ("alicdn", "taobao", "tmall", "tbcdn")):
        return "https://www.taobao.com/"
    if any(x in host for x in ("pdd", "pinduoduo", "yangkeduo")):
        return "https://mobile.yangkeduo.com/"
    return "https://www.jd.com/"


def _allowed_jd_proxy_url(url: str) -> bool:
    """兼容旧名；请改用 _allowed_product_image_proxy_url。"""
    return _allowed_product_image_proxy_url(url)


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

PLATFORM_ICONS = {
    "taobao": "/static/images/platforms/taobao.png",
    "jingdong": "/static/images/platforms/jingdong.png",
    "pinduoduo": "/static/images/platforms/pinduoduo.png",
    "suning": "/static/images/platforms/suning.png",
}

ALL_PLATFORMS = ["taobao", "jingdong", "pinduoduo", "suning"]


def _home_hot_feed(limit: int = 32, platform: str | None = None) -> list:
    """热门优先；无数据时回退为最新商品，保证首页右侧有默认网格。"""
    rows = db.get_hot_products(limit, platform=platform)
    if not rows:
        rows = db.get_recent_products(limit, platform=platform)
    return rows


@web_bp.route("/")
def index():
    stats = db.get_home_stats()
    plat = (request.args.get("platform") or "").strip()
    if plat not in ALL_PLATFORMS:
        plat = ""
    feed = _home_hot_feed(32, plat or None)
    drops = db.get_today_price_drops([plat] if plat else list(ALL_PLATFORMS), 16)
    platform_stats = db.get_platform_stats()
    category_tree = []
    if current_app.config.get("SHOW_CATEGORY_NAV", True):
        try:
            category_tree = db.get_category_nav_tree()
        except Exception:
            category_tree = []
    return render_template(
        "index.html",
        stats=stats,
        recent_products=feed,
        hot_products=feed,
        today_drops=drops,
        filter_platform=plat,
        platform_stats=platform_stats,
        platform_names=PLATFORM_NAMES,
        platform_colors=PLATFORM_COLORS,
        platform_icons=PLATFORM_ICONS,
        all_platforms=ALL_PLATFORMS,
        category_tree=category_tree,
    )


@web_bp.route("/category/<int:category_id>")
def category_list(category_id):
    bc = db.get_category_breadcrumbs(category_id)
    if not bc:
        flash("分类不存在", "error")
        return redirect(url_for("web.index"))
    platform = (request.args.get("platform") or "").strip()
    brand = (request.args.get("brand") or "").strip()
    pmin = request.args.get("pmin", type=float)
    pmax = request.args.get("pmax", type=float)
    sort = (request.args.get("sort") or "price_asc").strip()
    if sort not in ("price_asc", "price_desc", "date_desc"):
        sort = "price_asc"
    products = db.search_products_by_category(
        category_id,
        platform=platform if platform else None,
        brand_kw=brand if brand else None,
        price_min=pmin,
        price_max=pmax,
        sort=sort,
        limit=120,
    )
    return render_template(
        "category.html",
        breadcrumbs=bc,
        category_id=category_id,
        products=products,
        platform=platform,
        brand=brand,
        pmin=pmin,
        pmax=pmax,
        sort=sort,
        platform_names=PLATFORM_NAMES,
        platform_colors=PLATFORM_COLORS,
    )


@web_bp.route("/search")
def search():
    keyword = request.args.get("keyword", "")
    platform = request.args.get("platform", "")

    if not keyword.strip():
        plat = (request.args.get("platform") or "").strip()
        if plat not in ALL_PLATFORMS:
            plat = ""
        stats = db.get_home_stats()
        feed = _home_hot_feed(32, plat or None)
        drops = db.get_today_price_drops([plat] if plat else list(ALL_PLATFORMS), 16)
        platform_stats = db.get_platform_stats()
        category_tree = []
        if current_app.config.get("SHOW_CATEGORY_NAV", True):
            try:
                category_tree = db.get_category_nav_tree()
            except Exception:
                category_tree = []
        return render_template(
            "index.html",
            error="请输入搜索关键词",
            stats=stats,
            recent_products=feed,
            hot_products=feed,
            today_drops=drops,
            filter_platform=plat,
            platform_stats=platform_stats,
            platform_names=PLATFORM_NAMES,
            platform_colors=PLATFORM_COLORS,
            platform_icons=PLATFORM_ICONS,
            all_platforms=ALL_PLATFORMS,
            category_tree=category_tree,
        )

    plat_q = platform.strip() if platform.strip() in ALL_PLATFORMS else None
    products = db.search_products(keyword.strip(), plat_q)
    return render_template(
        "search.html",
        products=products,
        keyword=keyword,
        platform=platform,
        platform_names=PLATFORM_NAMES,
    )


@web_bp.route("/product/<int:product_id>")
def product_detail(product_id):
    keyword = (request.args.get("keyword") or "").strip()
    focus = request.args.get("focus", type=int)

    u = current_user()
    if u:
        db.record_browse_history(u.id, product_id)

    product = db.get_product_by_id(product_id)
    if not product:
        return redirect(url_for("web.index"))

    compare_group = db.get_cross_platform_by_keyword(keyword) if keyword else []

    if compare_group:
        ids_in_group = {int(p["id"]) for p in compare_group}
        if focus and focus in ids_in_group:
            sel_id = focus
        elif product_id in ids_in_group:
            sel_id = product_id
        else:
            sel_id = compare_group[0]["id"]
    else:
        sel_id = product_id

    sel_card = db.get_product_by_id(sel_id)
    if not sel_card:
        sel_card = product

    seed = db.infer_detail_seed_price(sel_id, keyword, compare_group)
    db.ensure_price_history_seed(sel_id, seed)
    price_history = db.get_price_history(sel_id)

    # 同类商品推荐 / 猜你喜欢
    similar = db.get_similar_products(product_id, keyword, 6) if keyword else []
    gkw = ""
    if isinstance(sel_card, dict):
        gkw = (keyword or (sel_card.get("title") or ""))[:80]
    guess_like: list = []
    raw_gl = db.get_similar_products(product_id, gkw or "精选", 12)
    seen_g = {product_id}
    for x in raw_gl:
        pid = x.get("id")
        if not pid or pid in seen_g:
            continue
        seen_g.add(pid)
        guess_like.append(x)
        if len(guess_like) >= 4:
            break

    ft = ""
    if isinstance(sel_card, dict):
        ft = (sel_card.get("title") or "")[:120]
    db.enrich_recommendation_rows(similar, keyword, fallback_title=ft)
    db.enrich_recommendation_rows(guess_like, keyword, fallback_title=ft)

    display_price = None
    historical_min = None
    for r in price_history:
        try:
            v = float(r["price"])
            if v > 0:
                if historical_min is None or v < historical_min:
                    historical_min = v
        except (TypeError, ValueError, KeyError):
            continue
    if price_history:
        try:
            lp = float(price_history[-1]["price"])
            if lp > 0:
                display_price = lp
        except (TypeError, ValueError, KeyError):
            display_price = None
        if display_price is None:
            for r in reversed(price_history):
                try:
                    v = float(r["price"])
                    if v > 0:
                        display_price = v
                        break
                except (TypeError, ValueError, KeyError):
                    continue

    price_suggestion = None
    if display_price and historical_min and historical_min > 0:
        ratio = display_price / historical_min
        if ratio <= 1.05:
            price_suggestion = "当前价格接近历史最低，建议购买"
        elif ratio <= 1.12:
            price_suggestion = "价格处于中等区间，可关注大促或通过比价选购"
        else:
            price_suggestion = "价格仍明显高于历史低位，建议等待或对比其他平台"
    elif not display_price:
        price_suggestion = "暂无足够价格数据，建议加入订阅观察走势"
    else:
        price_suggestion = "建议结合右侧走势图与平台比价表做购买决策"

    compare_min_price = None
    for p in compare_group or []:
        pr = p.get("price")
        if pr is None:
            continue
        try:
            fv = float(pr)
            if fv > 0 and (compare_min_price is None or fv < compare_min_price):
                compare_min_price = fv
        except (TypeError, ValueError):
            continue
    if compare_min_price is not None:
        compare_min_price = float(compare_min_price)

    manmanbuy_status = None
    if isinstance(sel_card, dict):
        # 慢慢买爬虫较慢：仅在用户点击「获取慢慢买数据」后附带 ?refresh_mmb=1 时拉取（不再在打开页面时自动请求）
        if request.args.get("refresh_mmb") == "1":
            from services.manmanbuy_service import ensure_manmanbuy_history

            manmanbuy_status = ensure_manmanbuy_history(
                str(sel_card.get("product_id") or ""),
                sel_card.get("platform") or "jingdong",
                sel_card.get("title") or "",
                sel_card.get("product_url") or "",
                force=True,
            )
        else:
            manmanbuy_status = {"attempted": False, "skipped": True, "click_to_fetch": True}

    return render_template(
        "detail.html",
        product=product,
        sel_product=sel_card,
        sel_id=sel_id,
        price_history=price_history,
        compare_group=compare_group,
        compare_min_price=compare_min_price,
        similar=similar,
        guess_like=guess_like,
        keyword=keyword,
        platform_names=PLATFORM_NAMES,
        platform_colors=PLATFORM_COLORS,
        display_price=display_price,
        historical_min=historical_min,
        price_suggestion=price_suggestion,
        manmanbuy_status=manmanbuy_status,
    )


@web_bp.route("/product/<int:product_id>/subscribe", methods=["POST"])
@login_required
def product_subscribe(product_id):
    user = current_user()
    assert user is not None
    keyword = (request.form.get("keyword") or "").strip()
    tp_raw = (request.form.get("target_price") or "").strip()
    target_price = None
    if tp_raw:
        try:
            target_price = Decimal(tp_raw)
            if target_price <= 0:
                target_price = None
        except (InvalidOperation, ValueError):
            target_price = None
    ok, err = subscribe_product(user.id, product_id, keyword, target_price=target_price)
    if ok:
        flash("已加入订阅；登录时会根据数据库最新价格刷新涨跌。", "success")
    else:
        flash(err or "订阅失败", "error")
    return redirect(
        request.referrer
        or url_for("web.product_detail", product_id=product_id, keyword=keyword)
    )


@web_bp.route("/subscriptions")
@login_required
def subscriptions():
    user = current_user()
    assert user is not None
    refresh_subscriptions_for_user(user.id)
    rows = sa_db.session.scalars(
        select(Subscription).where(Subscription.user_id == user.id)
    ).all()
    acknowledge_subscription_price_alerts(user.id)
    pid_list = [s.product_id for s in rows]
    hist_mins = db.get_historical_min_prices(pid_list)
    return render_template(
        "subscriptions.html",
        subscriptions=rows,
        hist_mins=hist_mins,
        platform_names=PLATFORM_NAMES,
    )


@web_bp.route("/subscriptions/<int:sub_id>/target", methods=["POST"])
@login_required
def subscription_update_target(sub_id):
    user = current_user()
    assert user is not None
    sub = sa_db.session.get(Subscription, sub_id)
    if not sub or sub.user_id != user.id:
        flash("订阅不存在", "error")
        return redirect(url_for("web.subscriptions"))
    raw = (request.form.get("target_price") or "").strip()
    notify_on = request.form.get("notify_on_target") == "1"
    if raw:
        try:
            sub.target_price = Decimal(raw)
            if sub.target_price <= 0:
                sub.target_price = None
        except (InvalidOperation, ValueError):
            flash("目标价格式无效", "error")
            return redirect(url_for("web.subscriptions"))
    else:
        sub.target_price = None
    sub.notify_on_target = notify_on
    sa_db.session.commit()
    flash("已保存目标价设置", "success")
    return redirect(url_for("web.subscriptions"))


@web_bp.route("/subscriptions/<int:sub_id>/crawl", methods=["POST"])
@login_required
def subscription_queue_crawl(sub_id):
    user = current_user()
    assert user is not None
    sub = sa_db.session.get(Subscription, sub_id)
    if not sub or sub.user_id != user.id:
        flash("订阅不存在", "error")
        return redirect(url_for("web.subscriptions"))
    task = CrawlTask(keyword=sub.keyword, max_pages=2, status="pending")
    task.set_platforms(list(ALL_PLATFORMS))
    sa_db.session.add(task)
    sa_db.session.commit()
    use_celery = os.getenv("USE_CELERY", "0") == "1"
    celery_id = enqueue_crawl_task(task.id, use_celery=use_celery)
    if celery_id:
        task.celery_task_id = celery_id
        sa_db.session.commit()
    flash(f"已为「{sub.keyword}」创建采集任务 #{task.id}，请在爬虫中心查看进度。", "success")
    return redirect(url_for("web.crawler_manage"))


@web_bp.route("/crawler")
def crawler_manage():
    return render_template(
        "crawler.html",
        platform_names=PLATFORM_NAMES,
        all_platforms=ALL_PLATFORMS,
        platform_colors=PLATFORM_COLORS,
        platform_icons=PLATFORM_ICONS,
    )


@web_bp.route("/analysis")
def analysis_dashboard():
    raw_plats = request.args.getlist("p")
    plats = [x for x in raw_plats if x in ALL_PLATFORMS]
    if not plats:
        plats = list(ALL_PLATFORMS)
    days = request.args.get("days", default=30, type=int)
    days = max(7, min(days or 30, 365))
    analysis = db.get_analysis_center_data(plats, days=days)
    return render_template(
        "analysis.html",
        analysis=analysis,
        selected_platforms=plats,
        all_platforms=ALL_PLATFORMS,
        platform_names=PLATFORM_NAMES,
        platform_colors=PLATFORM_COLORS,
    )


@web_bp.route("/api/price_history/<int:product_id>")
def api_price_history(product_id):
    """Legacy endpoint used by detail.html chart."""
    price_history = db.get_price_history(product_id)

    dates = []
    prices = []
    min_price = None

    for record in price_history:
        dates.append(str(record["record_date"]))
        prices.append(float(record["price"]))

        if min_price is None or float(record["price"]) < min_price:
            min_price = float(record["price"])

    return jsonify({"dates": dates, "prices": prices, "min_price": min_price})


@web_bp.route("/compare")
def compare():
    keyword = request.args.get("keyword", "")

    if not keyword:
        return redirect(url_for("web.index"))

    products = db.search_products(keyword)

    platform_products = {}
    for p in products:
        plat = p["platform"]
        price = p.get("price")
        cur = platform_products.get(plat)
        cur_price = cur.get("price") if cur else None
        if cur is None or (
            price is not None
            and (cur_price is None or price < cur_price)
        ):
            platform_products[plat] = p

    lowest_products = list(platform_products.values())
    lowest_products.sort(
        key=lambda x: float(x["price"]) if x.get("price") is not None else float("inf")
    )

    return render_template(
        "compare.html",
        products=lowest_products,
        keyword=keyword,
        platform_names=PLATFORM_NAMES,
        platform_colors=PLATFORM_COLORS,
    )


@web_bp.route("/proxy/img")
def proxy_image():
    """图片代理：绕过电商平台防盗链（限定常见图床域名）。"""
    raw = (request.args.get("url") or "").strip()
    if not raw:
        logger.warning("proxy_image: missing url param")
        return "", 404

    img_url = normalize_jd_cdn_image_url(unquote(raw).strip())
    if not img_url:
        logger.warning("proxy_image: empty url after normalize")
        return "", 404

    if not _allowed_product_image_proxy_url(img_url):
        logger.warning("proxy_image: host not allowed (%.80s)", img_url)
        return "", 404

    try:
        ref = _referer_for_proxied_image(img_url)
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Referer": ref,
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        resp = requests.get(img_url, headers=headers, timeout=(6, 20), allow_redirects=True)
        if resp.status_code != 200 or not resp.content:
            logger.warning(
                "proxy_image: upstream status=%s bytes=%s url=%.80s",
                resp.status_code,
                len(resp.content or b""),
                img_url,
            )
            return "", 404
        ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip()
        if "text/html" in ctype.lower():
            logger.warning("proxy_image: got html, url=%.80s", img_url)
            return "", 404
        if not ctype.lower().startswith("image/"):
            sniff = resp.content[:12]
            if sniff[:3] != b"\xff\xd8\xff" and sniff[:8] != b"\x89PNG\r\n\x1a\n" and sniff[:4] not in (b"GIF8", b"RIFF"):
                logger.warning("proxy_image: unknown binary, ctype=%s url=%.80s", ctype, img_url)
                return "", 404
            ctype = "image/jpeg"
        return Response(resp.content, mimetype=ctype)
    except Exception as exc:
        logger.warning("proxy_image: fetch error for %.80s: %s", img_url, exc)
    return "", 404

