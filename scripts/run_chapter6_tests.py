#!/usr/bin/env python3
"""
第六章系统测试复现脚本（功能 + 接口响应时间 + 爬虫效率）。
用法:
  python scripts/run_chapter6_tests.py
  python scripts/run_chapter6_tests.py --skip-crawl
  python scripts/run_chapter6_tests.py --base http://127.0.0.1:5000/api/v1
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
KEYWORD = "机械键盘"
CRAWL_PAGES = 2
BENCH_ROUNDS = 5
POLL_INTERVAL_SEC = 2
POLL_MAX_ITER = 180  # up to ~6 min per task


def _ms_since(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 2)


def main() -> int:
    ap = argparse.ArgumentParser(description="智比购论文第六章测试复现")
    ap.add_argument("--base", default="http://127.0.0.1:5000/api/v1")
    ap.add_argument("--skip-crawl", action="store_true", help="跳过爬虫耗时测试")
    ap.add_argument(
        "--crawl-platforms",
        default="jingdong,suning,pinduoduo,taobao",
        help="逗号分隔平台，默认四平台各单独任务",
    )
    ap.add_argument("--compare", default=str(DOCS / "test_results_real_2026-05-15.json"))
    args = ap.parse_args()
    base = args.base.rstrip("/")
    out_json = DOCS / f"test_results_chapter6_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.json"
    out_txt = DOCS / f"第六章测试结果记录_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.txt"

    s = requests.Session()
    raw_logs: list[dict] = []
    func_cases: list[dict] = []

    def rec(name: str, ok: bool, status=None, ms=None, note: str = "") -> None:
        raw_logs.append(
            {
                "name": name,
                "ok": bool(ok),
                "status": status,
                "ms": ms,
                "note": (note or "")[:500],
            }
        )

    def req(name: str, method: str, path: str, **kwargs):
        t0 = time.perf_counter()
        try:
            r = s.request(method, f"{base}{path}", timeout=180, **kwargs)
            ms = _ms_since(t0)
            rec(name, 200 <= r.status_code < 300, r.status_code, ms)
            return r, ms
        except Exception as e:
            ms = _ms_since(t0)
            rec(name, False, None, ms, f"{type(e).__name__}: {e}")
            return None, ms

    def fcase(code: str, title: str, passed: bool, note: str = "") -> None:
        func_cases.append(
            {"code": code, "title": title, "passed": bool(passed), "note": note[:500]}
        )

    # --- functional ---
    r, _ = req("health", "GET", "/health")
    fcase("TC-01", "服务健康检查", r is not None and r.status_code == 200)

    uname = f"thesis_{uuid.uuid4().hex[:8]}"
    pwd = "12345678"
    r, _ = req("register", "POST", "/auth/register", json={"username": uname, "password": pwd})
    fcase("TC-02", "用户注册", r is not None and r.status_code == 200)

    r, _ = req("logout", "POST", "/auth/logout", json={})
    fcase("TC-03", "用户登出", r is not None and r.status_code == 200)

    r, _ = req("login", "POST", "/auth/login", json={"username": uname, "password": pwd})
    fcase("TC-04", "用户登录(Session)", r is not None and r.status_code == 200)

    r, _ = req("auth_me", "GET", "/auth/me")
    ok_me = False
    if r is not None and r.status_code == 200:
        try:
            ok_me = bool((r.json().get("user") or {}).get("username") == uname)
        except Exception:
            ok_me = False
    fcase("TC-05", "登录态校验", ok_me)

    r, _ = req("search", "GET", "/products/search", params={"keyword": KEYWORD})
    items = []
    if r is not None and r.status_code == 200:
        try:
            items = r.json().get("items") or []
        except Exception:
            items = []
    fcase("TC-06", "商品搜索", len(items) > 0, f"items={len(items)}")

    pid = items[0]["id"] if items else None
    if pid:
        r, _ = req("detail", "GET", f"/products/{pid}/detail", params={"keyword": KEYWORD})
        fcase("TC-07", "商品详情查看", r is not None and r.status_code == 200)

        r, _ = req("forecast", "GET", f"/products/{pid}/forecast", params={"days": 7})
        fcase("TC-08", "价格预测/走势接口", r is not None and r.status_code == 200)

        r, _ = req(
            "subscribe",
            "POST",
            f"/products/{pid}/subscribe",
            json={"keyword": KEYWORD, "target_price": "99.00"},
        )
        fcase("TC-09", "价格订阅创建", r is not None and r.status_code == 200)
    else:
        fcase("TC-07", "商品详情查看", False, "no search items")
        fcase("TC-08", "价格预测/走势接口", False, "no product id")
        fcase("TC-09", "价格订阅创建", False, "no product id")

    r, _ = req("subs", "GET", "/subscriptions")
    subs_n = -1
    if r is not None and r.status_code == 200:
        try:
            subs_n = len(r.json().get("subscriptions") or [])
        except Exception:
            subs_n = -1
    fcase("TC-10", "我的订阅查询", subs_n >= 0, f"subscriptions={subs_n}")

    r, _ = req("analysis", "GET", "/analysis/center", params={"days": 30})
    fcase("TC-11", "数据分析接口", r is not None and r.status_code == 200)

    # --- API benchmark ---
    bench_targets = [
        ("home", "GET", "/home", {}),
        ("search", "GET", "/products/search", {"params": {"keyword": KEYWORD}}),
        ("analysis", "GET", "/analysis/center", {"params": {"days": 30}}),
        ("tasks_list", "GET", "/crawl/tasks", {"params": {"limit": 20}}),
    ]
    if pid:
        bench_targets.append(
            ("detail", "GET", f"/products/{pid}/detail", {"params": {"keyword": KEYWORD}})
        )

    api_benchmark: list[dict] = []
    for name, method, path, kwargs in bench_targets:
        samples: list[float] = []
        for _ in range(BENCH_ROUNDS):
            r, ms = req(f"bench_{name}", method, path, **kwargs)
            if r is not None:
                samples.append(ms)
            time.sleep(0.2)
        if samples:
            ss = sorted(samples)
            p95_idx = min(len(ss) - 1, max(0, int(len(ss) * 0.95) - 1))
            api_benchmark.append(
                {
                    "target": name,
                    "n": len(samples),
                    "avg_ms": round(statistics.mean(samples), 2),
                    "min_ms": round(min(samples), 2),
                    "max_ms": round(max(samples), 2),
                    "p95_ms": round(ss[p95_idx], 2),
                    "rounds_ms": [round(x, 2) for x in samples],
                }
            )

    # --- crawl efficiency ---
    crawl_runs: dict[str, dict] = {}

    def run_crawl_task(platform: str) -> dict:
        r, _ = req(
            f"crawl_create_{platform}",
            "POST",
            "/crawl/tasks",
            json={"keyword": KEYWORD, "platforms": [platform], "max_pages": CRAWL_PAGES},
        )
        task_id = None
        if r is not None and r.status_code in (200, 202):
            try:
                task_id = r.json().get("id")
            except Exception:
                task_id = None
        if not task_id:
            return {"platform": platform, "error": "create_failed"}

        t0 = time.perf_counter()
        status = None
        summary = None
        for i in range(POLL_MAX_ITER):
            rr, _ = req(f"crawl_poll_{platform}_{i}", "GET", f"/crawl/tasks/{task_id}")
            if rr is not None and rr.status_code == 200:
                j = rr.json()
                status = j.get("status")
                if status in ("success", "failed"):
                    summary = j.get("result_summary") or {}
                    break
            time.sleep(POLL_INTERVAL_SEC)

        elapsed = round(time.perf_counter() - t0, 2)
        raw_counts = (summary or {}).get("raw_counts") if summary else None
        counts = (summary or {}).get("counts") if summary else None

        rp, _ = req(f"crawl_products_{platform}", "GET", f"/crawl/tasks/{task_id}/products")
        products_total = -1
        if rp is not None and rp.status_code == 200:
            try:
                products_total = int(rp.json().get("total", -1))
            except Exception:
                products_total = -1

        plat_raw = None
        plat_stored = None
        if isinstance(raw_counts, dict):
            plat_raw = raw_counts.get(platform)
        if isinstance(counts, dict):
            plat_stored = counts.get(platform)

        return {
            "platform": platform,
            "task_id": task_id,
            "status": status,
            "seconds": elapsed,
            "raw_count": plat_raw,
            "counts_after_clean": plat_stored,
            "products_api_total": products_total,
            "avg_sec_per_page": round(elapsed / CRAWL_PAGES, 2) if CRAWL_PAGES else None,
            "error_message": (summary or {}).get("error") if status == "failed" else None,
        }

    if not args.skip_crawl:
        for plat in [p.strip() for p in args.crawl_platforms.split(",") if p.strip()]:
            crawl_runs[plat] = run_crawl_task(plat)
            ok_crawl = crawl_runs[plat].get("status") == "success" and (
                int(crawl_runs[plat].get("raw_count") or 0) > 0
                or int(crawl_runs[plat].get("products_api_total") or 0) > 0
            )
            fcase(
                f"TC-Crawl-{plat}",
                f"爬虫任务({plat},{CRAWL_PAGES}页)",
                ok_crawl,
                json.dumps(
                    {
                        k: crawl_runs[plat].get(k)
                        for k in (
                            "task_id",
                            "status",
                            "seconds",
                            "raw_count",
                            "products_api_total",
                        )
                    },
                    ensure_ascii=False,
                ),
            )

    summary = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "env": {
            "backend": base,
            "keyword": KEYWORD,
            "crawl_pages": CRAWL_PAGES,
            "bench_rounds": BENCH_ROUNDS,
        },
        "accounts": {"test_user": uname},
        "functional_cases": func_cases,
        "functional_passed": sum(1 for x in func_cases if x["passed"]),
        "functional_total": len(func_cases),
        "api_benchmark": api_benchmark,
        "crawl_runs": crawl_runs,
        "raw_request_logs": raw_logs,
    }

    # compare with historical
    compare_path = Path(args.compare)
    if compare_path.is_file():
        try:
            old = json.loads(compare_path.read_text(encoding="utf-8"))
            summary["compare_with"] = str(compare_path.name)
            summary["compare_benchmark_delta"] = _compare_benchmark(
                old.get("api_benchmark") or [], api_benchmark
            )
        except Exception as e:
            summary["compare_error"] = str(e)

    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    _write_txt_report(out_txt, summary, compare_path if compare_path.is_file() else None)

    print(f"WROTE JSON: {out_json}")
    print(f"WROTE TXT:  {out_txt}")
    print(
        f"Functional: {summary['functional_passed']}/{summary['functional_total']} passed"
    )
    return 0 if summary["functional_passed"] == summary["functional_total"] else 1


def _compare_benchmark(old_list: list, new_list: list) -> list[dict]:
    old_map = {x.get("target"): x for x in old_list if x.get("target")}
    rows = []
    for n in new_list:
        t = n.get("target")
        o = old_map.get(t) or {}
        old_avg = o.get("avg_ms")
        new_avg = n.get("avg_ms")
        delta = None
        pct = None
        if old_avg is not None and new_avg is not None:
            delta = round(float(new_avg) - float(old_avg), 2)
            if float(old_avg) > 0:
                pct = round(100.0 * delta / float(old_avg), 1)
        rows.append(
            {
                "target": t,
                "old_avg_ms": old_avg,
                "new_avg_ms": new_avg,
                "delta_ms": delta,
                "delta_pct": pct,
            }
        )
    return rows


def _write_txt_report(path: Path, summary: dict, compare_path: Path | None) -> None:
    lines: list[str] = []
    lines.append("智比购 — 第六章系统测试记录（自动复现）")
    lines.append(f"生成时间: {summary.get('timestamp')}")
    lines.append(f"后端地址: {summary.get('env', {}).get('backend')}")
    lines.append(f"测试关键词: {summary.get('env', {}).get('keyword')}")
    lines.append("")

    lines.append("【一、功能测试】")
    for c in summary.get("functional_cases") or []:
        mark = "通过" if c.get("passed") else "失败"
        lines.append(f"  {c.get('code')} {c.get('title')}: {mark}  ({c.get('note', '')})")
    fp = summary.get("functional_passed")
    ft = summary.get("functional_total")
    lines.append(f"  合计: {fp}/{ft} 通过")
    lines.append("")

    lines.append("【二、接口响应时间】每接口请求5次，单位毫秒")
    lines.append(f"  {'接口':<12} {'平均':>10} {'最小':>10} {'最大':>10} {'P95':>10}")
    for b in summary.get("api_benchmark") or []:
        lines.append(
            f"  {b.get('target',''):<12} {b.get('avg_ms',0):>10.2f} "
            f"{b.get('min_ms',0):>10.2f} {b.get('max_ms',0):>10.2f} {b.get('p95_ms',0):>10.2f}"
        )
    lines.append("")
    lines.append("  【2.1 各接口逐次实测(ms)】")
    for b in summary.get("api_benchmark") or []:
        rounds = b.get("rounds_ms") or []
        if not rounds:
            continue
        parts = [f"第{i + 1}次 {v:.2f}" for i, v in enumerate(rounds)]
        lines.append(f"  {b.get('target', ''):<12} " + "  ".join(parts))
    lines.append("")

    if summary.get("crawl_runs"):
        lines.append("【三、爬虫效率测试】关键词=机械键盘，每平台2页，独立任务")
        lines.append(
            f"  {'平台':<10} {'状态':<8} {'耗时(s)':>8} {'原始条数':>8} "
            f"{'清洗后':>8} {'任务商品total':>14} {'每页均耗(s)':>10}"
        )
        for plat, row in (summary.get("crawl_runs") or {}).items():
            lines.append(
                f"  {plat:<10} {str(row.get('status','')):<8} "
                f"{row.get('seconds') or '-':>8} "
                f"{row.get('raw_count') or '-':>8} "
                f"{row.get('counts_after_clean') or '-':>8} "
                f"{row.get('products_api_total') or '-':>14} "
                f"{row.get('avg_sec_per_page') or '-':>10}"
            )
        lines.append("")

    deltas = summary.get("compare_benchmark_delta") or []
    if deltas:
        lines.append(f"【四、与历史记录对比】文件: {summary.get('compare_with')}")
        lines.append(f"  {'接口':<12} {'历史均值':>10} {'本次均值':>10} {'差值':>10} {'变化%':>8}")
        for d in deltas:
            lines.append(
                f"  {d.get('target',''):<12} "
                f"{d.get('old_avg_ms') or '-':>10} "
                f"{d.get('new_avg_ms') or '-':>10} "
                f"{d.get('delta_ms') or '-':>10} "
                f"{d.get('delta_pct') or '-':>8}"
            )
        lines.append("  说明: 接口耗时随数据库数据量、机器负载波动属正常；数量级接近则数据可信。")
        lines.append("")

    lines.append("【五、测量方法说明】")
    lines.append("  1. 使用 Python requests + time.perf_counter() 记录每次 HTTP 往返毫秒数。")
    lines.append("  2. 响应时间为后端 API 耗时，不含浏览器渲染。")
    lines.append("  3. 爬虫耗时为创建任务至 status=success/failed 的墙钟时间，含爬取+入库+清洗。")
    lines.append("  4. 原始条数来自任务 result_summary.raw_counts；清洗后来自 counts 或任务商品列表 total。")
    lines.append(
        "  5. 接口测试逐次耗时见 api_benchmark[].rounds_ms 或 JSON raw_request_logs 中 bench_* 记录。"
    )

    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
