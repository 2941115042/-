"""Synchronous / threaded crawl execution with per-platform parallelism."""
from __future__ import annotations

import json
import logging
import re
import signal
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Any, Callable

from extensions import db
from models.database import db as product_db
from models.orm_models import CrawlTask
from spider_manager import SpiderManager, build_platform_spiders

logger = logging.getLogger(__name__)

ALL_PLATFORMS = ["taobao", "jingdong", "pinduoduo", "suning"]

# Flask 开发重载或进程退出时，通知平台线程停止，减轻 WinError 10038 等套接字错误
_shutdown_event = threading.Event()
_SIGNAL_HANDLERS_REGISTERED = False

INGEST_PREVIEW_CAP = 48
DISCARDED_SAMPLE_CAP = 5
_locks_mutex = threading.Lock()
_task_progress_locks: dict[int, threading.Lock] = {}


def _quiet_third_party_loggers() -> None:
    """降低 Selenium / urllib3 等库的 DEBUG 刷屏，减轻终端与 IO 压力。"""
    for name in (
        "selenium",
        "selenium.webdriver.remote.remote_connection",
        "urllib3",
        "urllib3.connectionpool",
        "WDM",
    ):
        logging.getLogger(name).setLevel(logging.WARNING)


def _register_crawl_shutdown_handlers() -> None:
    """主线程注册即可；Windows 上部分信号不可用，忽略失败。"""

    global _SIGNAL_HANDLERS_REGISTERED
    if _SIGNAL_HANDLERS_REGISTERED:
        return

    def _handler(signum: int, frame: Any) -> None:
        logger.info("crawl_runner: shutdown signal %s", signum)
        _shutdown_event.set()

    try:
        if hasattr(signal, "SIGTERM"):
            signal.signal(signal.SIGTERM, _handler)
    except (ValueError, OSError) as exc:
        logger.debug("SIGTERM handler skip: %s", exc)
    try:
        signal.signal(signal.SIGINT, _handler)
    except (ValueError, OSError) as exc:
        logger.debug("SIGINT handler skip: %s", exc)
    _SIGNAL_HANDLERS_REGISTERED = True


_register_crawl_shutdown_handlers()


def _lock_for_task(task_id: int) -> threading.Lock:
    with _locks_mutex:
        if task_id not in _task_progress_locks:
            _task_progress_locks[task_id] = threading.Lock()
        return _task_progress_locks[task_id]


def _dispose_task_lock(task_id: int) -> None:
    with _locks_mutex:
        _task_progress_locks.pop(task_id, None)


def _running_label(
    fetched: int,
    stored: int,
    *,
    page_cur: int | None = None,
    page_total: int | None = None,
) -> str:
    cleaning = max(0, fetched - stored)
    head = f"已获取 {fetched} 条"
    pt = int(page_total) if page_total else 0
    pc = int(page_cur) if page_cur is not None else 0
    if pt > 0 and pc > 0:
        pct = min(99, max(1, int(round(100 * min(pc, pt) / pt))))
        head = f"已获取 {fetched} 条({pct}%)"
    mid = f" — 清洗中 {cleaning} 条 — 已入库 {stored} 条"
    tail = ""
    if pt > 0 and pc > 0:
        tail = f" — 第{pc}页/共{pt}页"
    return head + mid + tail


def _apply_platform_progress_merge(
    task_id: int, platform: str, mutator: Callable[[dict], None]
) -> None:
    with _lock_for_task(task_id):
        row = db.session.get(CrawlTask, task_id)
        if not row or not row.progress_json:
            return
        try:
            progress = json.loads(row.progress_json)
        except json.JSONDecodeError:
            return
        ent = dict(progress.get(platform) or {})
        mutator(ent)
        progress[platform] = ent
        row.progress_json = json.dumps(progress, ensure_ascii=False, default=str)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            logger.exception("apply_platform_progress_merge failed task=%s plat=%s", task_id, platform)


def crawl_report_fetch_progress(
    fetched_total: int, page_index: int | None = None
) -> None:
    """爬虫在每页解析完成后调用，更新已获取条数与页进度（page_index 为已完成的页码，从 1 起）。"""
    from utils.crawl_progress_context import crawl_tls_get

    task_id, platform, max_pages_tls = crawl_tls_get()
    if task_id is None or not platform:
        return
    ft = int(fetched_total)

    def mut(ent: dict) -> None:
        ent["status"] = "running"
        ent["fetched"] = ft
        if max_pages_tls is not None:
            ent["page_total"] = int(max_pages_tls)
        if page_index is not None:
            ent["page_cur"] = int(page_index)
        f = int(ent.get("fetched") or 0)
        s = int(ent.get("stored") or 0)
        pt = int(ent.get("page_total") or 0)
        pc = int(ent.get("page_cur") or 0)
        ent["label"] = _running_label(
            f, s, page_cur=pc if pc else None, page_total=pt if pt else None
        )

    _apply_platform_progress_merge(task_id, platform, mut)


def crawl_notify_price_saved(product_id: int, price_data: dict) -> None:
    """insert_price_history 成功后调用，累计已入库与缩略列表。"""
    from utils.crawl_progress_context import crawl_tls_get
    from models.orm_models import Product

    task_id, platform, _mp = crawl_tls_get()
    if task_id is None or not platform:
        return
    row = db.session.get(Product, product_id)
    if not row:
        return
    try:
        pr = float(price_data.get("price")) if price_data.get("price") is not None else None
    except (TypeError, ValueError):
        pr = None
    snap = {
        "id": product_id,
        "title": (row.title or "")[:220],
        "price": pr,
        "main_image": row.main_image or "",
        "platform": platform,
        "product_url": row.product_url or "",
    }

    def mut(ent: dict) -> None:
        ent["status"] = "running"
        ent["stored"] = int(ent.get("stored") or 0) + 1
        prev = list(ent.get("ingested_preview") or [])
        prev.append(snap)
        if len(prev) > INGEST_PREVIEW_CAP:
            prev = prev[-INGEST_PREVIEW_CAP:]
        ent["ingested_preview"] = prev
        f = int(ent.get("fetched") or 0)
        s = int(ent.get("stored") or 0)
        if s > f:
            ent["fetched"] = s
            f = s
        pt = int(ent.get("page_total") or 0)
        pc = int(ent.get("page_cur") or 0)
        ent["label"] = _running_label(
            f, s, page_cur=pc if pc else None, page_total=pt if pt else None
        )

    _apply_platform_progress_merge(task_id, platform, mut)


def _item_price(item: dict) -> float | None:
    price = item.get("price")
    try:
        if price is None or price == "":
            return None
        return float(price)
    except (TypeError, ValueError):
        return None


def _norm_title(s: str) -> str:
    return " ".join((s or "").strip().lower().split())


def _good_rate_score(item: dict) -> float:
    gr = item.get("good_rate") or ""
    m = re.search(r"(\d+(?:\.\d+)?)", str(gr))
    return float(m.group(1)) if m else 0.0


def _clean_platform_products(
    platform: str, raw: list | None
) -> tuple[list, list[dict[str, object]], dict[tuple[str, str], dict[str, Any]]]:
    """清洗：无效字段丢弃；同平台同标题（归一化）聚类，保留价优（同价看评分）。"""
    kept: list = []
    discarded: list[dict[str, object]] = []
    winner_meta: dict[tuple[str, str], dict[str, Any]] = {}

    valid: list[dict] = []
    for item in raw or []:
        ext = str((item.get("product_id") or "")).strip()
        title = (item.get("title") or "").strip()
        pf = _item_price(item)
        if not ext or not title:
            discarded.append(
                {
                    "platform": platform,
                    "product_id": ext,
                    "title": (title or "(无标题)")[:500],
                    "price": pf,
                    "reason": "信息不完整",
                }
            )
            continue
        if pf is None or pf <= 0:
            discarded.append(
                {
                    "platform": platform,
                    "product_id": ext,
                    "title": title[:500],
                    "price": pf,
                    "reason": "价格异常",
                }
            )
            continue
        valid.append(item)

    groups: dict[str, list] = {}
    for item in valid:
        nt = _norm_title(item.get("title") or "")
        if not nt:
            discarded.append(
                {
                    "platform": platform,
                    "product_id": str((item.get("product_id") or "")).strip(),
                    "title": (item.get("title") or "(无标题)")[:500],
                    "price": _item_price(item),
                    "reason": "信息不完整",
                }
            )
            continue
        groups.setdefault(nt, []).append(item)

    for _nt, members in groups.items():
        if len(members) == 1:
            w = members[0]
            wext = str(w.get("product_id") or "").strip()
            kept.append(w)
            winner_meta[(platform, wext)] = {"kept_reason": "", "beaten_by": []}
            continue

        members_sorted = sorted(
            members,
            key=lambda it: (
                _item_price(it) if _item_price(it) is not None else 1e18,
                -_good_rate_score(it),
                str(it.get("product_id") or ""),
            ),
        )
        winner = members_sorted[0]
        wext = str(winner.get("product_id") or "").strip()
        wpx = _item_price(winner)
        wgr = _good_rate_score(winner)

        prices_all = [_item_price(m) for m in members]
        finite_prices = [p for p in prices_all if p is not None]
        min_p = min(finite_prices) if finite_prices else None
        if min_p is None:
            kr = ""
        else:
            at_min = sum(1 for p in finite_prices if p == min_p)
            kr = "评分更高" if at_min > 1 else "价格最低"

        beaten: list[dict[str, Any]] = []
        for loser in members_sorted[1:]:
            lex = str(loser.get("product_id") or "").strip()
            lpx = _item_price(loser)
            lgr = _good_rate_score(loser)
            if lex == wext:
                rsn = "重复商品"
            elif lpx is not None and wpx is not None and lpx > wpx:
                rsn = f"价格高 ¥{lpx - wpx:.2f}"
            elif lpx is not None and wpx is not None and lpx == wpx and lgr < wgr:
                rsn = "评分较低"
            elif lpx is not None and wpx is not None and lpx == wpx:
                rsn = "同价备选"
            else:
                rsn = "重复商品"
            beaten.append(
                {
                    "title": (loser.get("title") or "")[:500],
                    "price": lpx,
                    "reason": rsn,
                }
            )
            discarded.append(
                {
                    "platform": platform,
                    "product_id": lex,
                    "title": (loser.get("title") or "")[:500],
                    "price": lpx,
                    "reason": rsn,
                }
            )

        kept.append(winner)
        winner_meta[(platform, wext)] = {"kept_reason": kr, "beaten_by": beaten}

    return kept, discarded, winner_meta


def _remove_discarded_from_db(platform: str, discarded: list[dict]) -> None:
    """从数据库移除被判丢弃的商品；重复 SKU 不删（与首条共用一行）。"""
    for d in discarded:
        if (d.get("reason") or "") == "重复商品":
            continue
        ext = str((d.get("product_id") or "")).strip()
        if not ext:
            continue
        product_db.delete_product_by_platform_external(platform, ext)


def _discarded_summary_compact(discarded: list[dict]) -> dict[str, Any]:
    """摘要入库：总数 + 前几条示例 + 各原因统计，避免 result_summary_json 膨胀。"""
    reasons: dict[str, int] = {}
    for d in discarded:
        r = str(d.get("reason") or "").strip() or "未知"
        reasons[r] = reasons.get(r, 0) + 1
    sample: list[dict[str, Any]] = []
    for d in discarded[:DISCARDED_SAMPLE_CAP]:
        sample.append(
            {
                "title": ((d.get("title") or "")[:200]),
                "price": d.get("price"),
                "reason": (d.get("reason") or "")[:120],
            }
        )
    return {
        "discarded_count": len(discarded),
        "discarded_sample": sample,
        "discarded_reasons": reasons,
    }


def _norm_samples(raw: list | None, platform: str) -> list[dict[str, Any]]:
    """任务结果中的样例列表（与前端 sample-grid 字段一致）。"""
    out: list[dict[str, Any]] = []
    for x in raw or []:
        try:
            price = x.get("price")
            pf = float(price) if price is not None and price != "" else None
        except (TypeError, ValueError):
            pf = None
        out.append(
            {
                "title": ((x.get("title") or "")[:100]),
                "price": pf,
                "platform": x.get("platform") or platform,
                "url": x.get("product_url") or x.get("url") or "",
            }
        )
    return out


def _collect_product_ids_for_task(
    platforms: list[str], results: dict[str, list]
) -> list[int]:
    ordered: list[int] = []
    seen: set[int] = set()
    for plat in platforms:
        for item in results.get(plat) or []:
            ext = str((item.get("product_id") or "")).strip()
            if not ext:
                continue
            pid = product_db.get_internal_id_by_platform_external(plat, ext)
            if pid is not None and pid not in seen:
                seen.add(pid)
                ordered.append(pid)
    return ordered


def _build_product_comparisons(
    platforms: list[str], results: dict[str, list], winner_meta: dict[tuple[str, str], dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for plat in platforms:
        for item in results.get(plat) or []:
            ext = str((item.get("product_id") or "")).strip()
            meta = winner_meta.get((plat, ext))
            if not meta:
                continue
            pid = product_db.get_internal_id_by_platform_external(plat, ext)
            if pid is None:
                continue
            out[str(pid)] = {
                "kept_reason": meta.get("kept_reason") or "",
                "beaten_by": meta.get("beaten_by") or [],
            }
    return out


def _ingested_rows_from_kept(platform: str, items: list) -> list[dict[str, Any]]:
    """入库结果缩略列表（供进度下拉与最终 summary）。"""
    out: list[dict[str, Any]] = []
    for it in items or []:
        ext = str((it.get("product_id") or "")).strip()
        pid = (
            product_db.get_internal_id_by_platform_external(platform, ext) if ext else None
        )
        try:
            price = float(it.get("price")) if it.get("price") is not None else None
        except (TypeError, ValueError):
            price = None
        out.append(
            {
                "id": pid,
                "title": (it.get("title") or "")[:300],
                "price": price,
                "main_image": it.get("main_image") or "",
                "platform": platform,
                "product_url": it.get("product_url") or "",
            }
        )
    return out


def _run_single_platform(
    task_id: int, keyword: str, platform: str, max_pages: int
) -> tuple[str, list, list]:
    if _shutdown_event.is_set():
        return platform, [], []

    from application import create_app
    from utils.crawl_progress_context import crawl_tls_clear, crawl_tls_set

    app = create_app()
    crawl_tls_set(task_id, platform, max_pages=max_pages)
    try:
        with app.app_context():

            def _boot() -> None:
                def mut(ent: dict) -> None:
                    ent["status"] = "running"
                    ent.setdefault("fetched", 0)
                    ent.setdefault("stored", 0)
                    ent.setdefault("ingested_preview", [])
                    ent["page_total"] = max_pages
                    ent["page_cur"] = 0
                    ent["label"] = _running_label(
                        0, 0, page_cur=None, page_total=max_pages if max_pages else None
                    )

                _apply_platform_progress_merge(task_id, platform, mut)

            _boot()
            manager = SpiderManager()
            try:
                if platform not in manager.spiders:
                    return platform, [], []
                data = manager.search_platform(platform, keyword, max_pages)
                return platform, data, _norm_samples(data, platform)
            finally:
                manager.close_all()
    finally:
        crawl_tls_clear()


def _mark_task_failed(task_id: int, message: str) -> None:
    try:
        db.session.rollback()
    except Exception:
        pass
    try:
        row = db.session.get(CrawlTask, task_id)
        if row is None:
            return
        if row.status == "success":
            return
        row.status = "failed"
        row.error_message = (message or "unknown")[:2000]
        db.session.commit()
        logger.warning("CrawlTask %s marked failed: %s", task_id, message[:200])
    except Exception:
        logger.exception("Failed to mark CrawlTask %s as failed", task_id)
        try:
            db.session.rollback()
        except Exception:
            pass


def run_crawl_for_task(task_id: int) -> None:
    _shutdown_event.clear()
    task = db.session.get(CrawlTask, task_id)
    if not task:
        logger.error("CrawlTask %s not found", task_id)
        return

    executor: ThreadPoolExecutor | None = None
    results: dict[str, list] = {}
    samples: dict[str, list] = {}

    try:
        _quiet_third_party_loggers()
        task.status = "running"
        task.error_message = None
        task.progress_json = None
        task.result_summary_json = None
        db.session.commit()

        platforms = task.platforms_list()
        if not platforms:
            platforms = list(ALL_PLATFORMS)

        registered = build_platform_spiders()
        valid = [p for p in platforms if p in registered]
        if not valid:
            task.status = "failed"
            task.error_message = "没有可运行的平台"
            db.session.commit()
            return

        mp = int(task.max_pages or 2)
        progress: dict[str, dict] = {
            p: {"status": "pending", "count": 0, "label": "等待中"} for p in valid
        }
        task.progress_json = json.dumps(progress, ensure_ascii=False)
        db.session.commit()

        for p in valid:
            progress[p] = {
                "status": "running",
                "fetched": 0,
                "stored": 0,
                "page_total": mp,
                "page_cur": 0,
                "ingested_preview": [],
                "label": _running_label(0, 0, page_cur=None, page_total=mp if mp else None),
            }
        task.progress_json = json.dumps(progress, ensure_ascii=False)
        db.session.commit()

        # 多平台真正并行：上限放到 4（覆盖 taobao/jingdong/pinduoduo/suning 同时跑）
        # 各平台引擎相互独立（淘宝独占调试器、京东/苏宁各自 Selenium、拼多多走 API），
        # BERT 分类单例已有锁，MySQL session 各线程隔离，整体安全
        max_workers = min(4, max(1, len(valid)))
        executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="crawl-plat"
        )
        future_map = {
            executor.submit(
                _run_single_platform, task.id, task.keyword, p, task.max_pages
            ): p
            for p in valid
        }

        all_discarded: list[dict] = []
        all_winner_meta: dict[tuple[str, str], dict[str, Any]] = {}
        raw_by_platform: dict[str, int] = {p: 0 for p in valid}
        pending = set(future_map.keys())
        interrupted = False
        try:
            while pending:
                if _shutdown_event.is_set():
                    interrupted = True
                    for fut in pending:
                        fut.cancel()
                    break
                done, pending = wait(
                    pending, return_when=FIRST_COMPLETED, timeout=5.0
                )
                if _shutdown_event.is_set():
                    interrupted = True
                    for fut in pending:
                        fut.cancel()
                    break
                for fut in done:
                    plat = future_map.get(fut)
                    if plat is None:
                        continue
                    try:
                        _, data, _sample_unused = fut.result(timeout=2)
                        raw_by_platform[plat] = len(data or [])
                        kept, disc, wmeta = _clean_platform_products(plat, data)
                        all_winner_meta.update(wmeta)
                        _remove_discarded_from_db(plat, disc)
                        all_discarded.extend(disc)
                        results[plat] = kept
                        samples[plat] = _norm_samples(kept, plat)
                        raw_n = len(data or [])
                        stored_n = len(kept)
                        ingested = _ingested_rows_from_kept(plat, kept)
                        progress[plat] = {
                            "status": "done",
                            "fetched": raw_n,
                            "stored": stored_n,
                            "page_total": mp,
                            "page_cur": mp,
                            "label": f"获取数据 {raw_n} 条 — 入库数据 {stored_n} 条",
                            "ingested_preview": ingested,
                        }
                    except Exception as exc:
                        logger.exception("Platform %s failed", plat)
                        results[plat] = []
                        samples[plat] = []
                        progress[plat] = {
                            "status": "error",
                            "fetched": 0,
                            "stored": 0,
                            "page_total": mp,
                            "page_cur": 0,
                            "label": (str(exc) or "出错")[:120],
                            "ingested_preview": [],
                        }
                    try:
                        row = db.session.get(CrawlTask, task_id)
                        if row:
                            row.progress_json = json.dumps(
                                progress, ensure_ascii=False, default=str
                            )
                            db.session.commit()
                    except Exception:
                        logger.exception("Commit progress failed task=%s", task_id)
                        db.session.rollback()
            if interrupted:
                for plat in valid:
                    if progress.get(plat, {}).get("status") not in ("done", "error"):
                        ent = dict(progress.get(plat) or {})
                        ent["status"] = "error"
                        ent["label"] = "已中断（服务重载或关闭）"
                        progress[plat] = ent
                try:
                    row = db.session.get(CrawlTask, task_id)
                    if row:
                        row.progress_json = json.dumps(
                            progress, ensure_ascii=False, default=str
                        )
                        db.session.commit()
                except Exception:
                    db.session.rollback()
                raise RuntimeError("crawl interrupted by shutdown/reload")
        finally:
            if executor is not None:
                try:
                    executor.shutdown(
                        wait=not interrupted and not _shutdown_event.is_set(),
                        cancel_futures=interrupted or _shutdown_event.is_set(),
                    )
                except TypeError:
                    executor.shutdown(
                        wait=not interrupted and not _shutdown_event.is_set()
                    )
                time.sleep(0.05)

        product_ids = _collect_product_ids_for_task(valid, results)
        product_comparisons = _build_product_comparisons(valid, results, all_winner_meta)
        raw_counts = {plat: int(raw_by_platform.get(plat, 0)) for plat in valid}
        ingested_by_platform = {
            plat: _ingested_rows_from_kept(plat, results.get(plat) or [])
            for plat in valid
        }
        disc_compact = _discarded_summary_compact(all_discarded)
        payload = {
            "counts": {k: len(v) for k, v in results.items()},
            "raw_counts": raw_counts,
            "ingested_by_platform": ingested_by_platform,
            "samples": samples,
            "product_ids": product_ids,
            "product_comparisons": product_comparisons,
            **disc_compact,
        }
        summary_json = json.dumps(payload, ensure_ascii=False, default=str)

        row = db.session.get(CrawlTask, task_id)
        if not row:
            logger.error("CrawlTask %s missing before success write", task_id)
            return

        row.status = "success"
        row.result_summary_json = summary_json
        row.error_message = None
        row.progress_json = json.dumps(progress, ensure_ascii=False, default=str)
        db.session.commit()
        logger.info("CrawlTask %s finished success counts=%s", task_id, payload["counts"])

    except Exception as exc:
        logger.exception("run_crawl_for_task failed task=%s", task_id)
        _mark_task_failed(task_id, str(exc))
    finally:
        _dispose_task_lock(task_id)


def save_product_with_category(
    product_data: dict, price_data: dict | None = None
) -> int | None:
    """保存商品并自动分类（等价于爬虫中的 insert_product[+insert_price_history]）。"""
    pid = product_db.insert_product(product_data)
    if pid and price_data:
        product_db.insert_price_history(pid, price_data)
    return pid
