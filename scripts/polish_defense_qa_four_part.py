#!/usr/bin/env python3
"""Polish four-part Q&A: fix separators, evidence, duplicate ---."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / "docs" / "毕业答辩常见问题与答案-智比购.md"

# Fix wrong evidence lines by question id (from ### title)
EVIDENCE_MAP = {
    "3": "auth_service.py、Session 登录；TC-04/05 功能测试。",
    "4": "orm_models.py、schema.sql；第六节表一览。",
    "5": "frontend/src/api/index.js、routes/api.py；axios 调 /api/v1。",
    "6": "POST /auth/login、GET /auth/me；Flask Session + Cookie。",
    "7": "crawl_queue.py；十秒内重复任务返回已有 task_id。",
    "9": "Git 仓库目录 backend/、frontend/、docs/。",
    "10": "商品表主键、价格历史外键、平台+外部编号唯一约束。",
    "11": "第六章 TXT：搜索接口均值约 189ms（数据量增大）；索引与分页。",
    "13": "同第 3 题；管理端 401。",
    "14": "同第 11 题；products 表索引。",
    "15": "api 返回 4xx/5xx JSON；前端 axios 拦截器。",
    "16": "router beforeEach、requiresAuth；公开搜索不需登录。",
    "17": "注册长度校验、创建任务缺关键词 400、价格为正才入库。",
    "18": "crawl_tasks 状态机；商品/价格唯一约束；线程池采集。",
    "20": "Flask CORS 或 Vite proxy；生产 Nginx 同源。",
    "21": "商品 main_image 存 URL，非本地上传。",
    "22": "任务表 error_message；前端 Element 消息提示。",
    "23": "同第 6、16 题。",
    "24": "database.py + SQLAlchemy；爬虫写 products/price_history。",
    "27": "logging 配置；crawl_tasks.progress_json / error_message。",
    "29": "Vue views + Flask routes + database 分层。",
    "30": "MySQL 8 + ecommerce_price_comparison 库。",
    "32": "GET /products/search?keyword=；LIKE 标题模糊。",
    "35": "第六章 TXT + test_results_chapter6 JSON（五接口 rounds_ms）。",
    "40": "浏览器访问 Vue；Flask 提供 API，典型 B/S。",
}

FUNC_EVIDENCE = {
    "1": "Login.vue、/auth/login；TC-04。",
    "2": "未实现图形验证码；淘宝人工/9222 登录。",
    "3": "注册接口、users 表；TC-02。",
    "6": "Analysis.vue、ECharts、/analysis/center。",
    "8": "Search.vue、/products/search；表 6-4 搜索五次 ms。",
    "14": "未实现支付。",
    "27": "crawl_runner 清洗；附录采集流程。",
    "38": "crawl_queue Celery 或线程。",
    "43": "浏览器 F12 + crawl_tasks 表 + 单 Flask 进程。",
    "44": "npm run dev + Flask 5000；淘宝 9222 Edge。",
    "45": "前后端分离；api_bp 前缀 /api/v1。",
}

SUPP_EVIDENCE = {
    "1": "架构图答辩讲解 图 4.1；五层两条主线。",
    "15": "第六章 TXT 第一节 15/15；第二节五接口各 5 次。",
}

TABLE_EVIDENCE = "orm_models.py；第六节表补 1～12。"


def qid_from_header(block: str) -> str | None:
    m = re.search(r"^###\s+(\d+)\.", block, re.M)
    if m:
        return m.group(1)
    m = re.search(r"^###\s+功能(\d+)", block, re.M)
    if m:
        return f"功能{m.group(1)}"
    m = re.search(r"^###\s+补(\d+)", block, re.M)
    if m:
        return f"补{m.group(1)}"
    m = re.search(r"^###\s+表补(\d+)", block, re.M)
    if m:
        return f"表补{m.group(1)}"
    return None


def main() -> None:
    text = MD.read_text(encoding="utf-8")
    # Collapse multiple --- 
    text = re.sub(r"(---\s*\n\s*){2,}", "---\n\n", text)

    parts = re.split(r"(###[^\n]+\n)", text)
    out = [parts[0]]
    i = 1
    while i < len(parts):
        if i + 1 >= len(parts):
            out.append(parts[i])
            break
        header = parts[i]
        body = parts[i + 1]
        qid = qid_from_header(header)
        if qid and "**【项目证据】**" in body:
            new_ev = None
            if qid in EVIDENCE_MAP:
                new_ev = EVIDENCE_MAP[qid]
            elif qid.startswith("功能") and qid.replace("功能", "") in FUNC_EVIDENCE:
                new_ev = FUNC_EVIDENCE[qid.replace("功能", "")]
            elif qid.startswith("补") and qid.replace("补", "") in SUPP_EVIDENCE:
                new_ev = SUPP_EVIDENCE[qid.replace("补", "")]
            elif qid.startswith("表补"):
                new_ev = TABLE_EVIDENCE
            elif "未实现" in body:
                new_ev = "本系统未实现；答辩如实说明，可述扩展方向。"
            if new_ev:
                body = re.sub(
                    r"\*\*【项目证据】\*\*[^\n]+",
                    f"**【项目证据】** {new_ev}",
                    body,
                    count=1,
                )
        out.append(header)
        out.append(body)
        i += 2

    text = "".join(out)
    text = re.sub(r"(---\s*\n\s*){2,}", "---\n\n", text)
    MD.write_text(text, encoding="utf-8")
    print("Polished", MD)


if __name__ == "__main__":
    main()
