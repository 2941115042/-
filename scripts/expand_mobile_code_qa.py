#!/usr/bin/env python3
"""Add 30s conclusion and evidence after 本文件整体串讲 in mobile doc."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / "docs" / "答辩问题代码文件口语解释手机版.md"

EVIDENCE = [
    ("orm_models.py", "models/orm_models.py；数据库表结构定义。"),
    ("database.py", "models/database.py；搜索、入库、详情查询封装。"),
    ("api.py", "application/routes/api.py；REST 接口汇总。"),
    ("crawl_runner.py", "services/crawl_runner.py；任务 142～147 执行与清洗。"),
    ("spider_manager.py", "spider_manager.py；多平台爬虫工厂。"),
    ("spiders/", "backend/spiders/；各平台爬虫实现。"),
    ("api/index.js", "frontend/src/api/index.js；Axios 与 Cookie。"),
    ("Crawler.vue", "views/Crawler.vue；创建任务与轮询。"),
    ("Search.vue", "views/Search.vue；关键词搜索列表。"),
    ("ProductDetail.vue", "views/ProductDetail.vue；详情、走势、订阅。"),
    ("Analysis.vue", "views/Analysis.vue；ECharts 分析页。"),
    ("Subscriptions.vue", "views/Subscriptions.vue；我的订阅。"),
    ("auth_service.py", "auth_service.py + auth 路由；Session 登录。"),
    ("admin.py", "admin 路由 + Admin 页面；商品维护。"),
    ("categorization_service.py", "categorization_service.py；自动分类。"),
    ("search_precision.py", "search_precision.py；搜索相关性过滤。"),
]


def main() -> None:
    text = MD.read_text(encoding="utf-8")
    chunks = text.split("### 本文件整体串讲（必背）")
    if len(chunks) < 2:
        print("No synthesis blocks found")
        return

    out = [chunks[0]]
    for chunk in chunks[1:]:
        if "【30 秒结论】" in chunk.split("##", 1)[0]:
            out.append("### 本文件整体串讲（必背）" + chunk)
            continue
        # chunk starts with \n\ncontent\n\n## ...
        m = re.match(r"\n\n(.+?)\n\n(## )", chunk, re.DOTALL)
        if not m:
            out.append("### 本文件整体串讲（必背）" + chunk)
            continue
        synth, next_h = m.group(1).strip(), m.group(2)
        rest = chunk[m.end() :]
        first = synth.split("。")[0] + "。" if "。" in synth else synth[:100]
        ev = "见项目代码与第六章测试。"
        ctx = chunk[:200]
        for key, evline in EVIDENCE:
            if key in ctx or key in synth:
                ev = evline
                break
        inserted = (
            f"\n\n**【30 秒结论】** {first}\n\n"
            f"**【项目证据】** {ev}\n\n"
            f"{next_h}"
        )
        out.append("### 本文件整体串讲（必背）\n\n" + synth + inserted + rest)

    text = "".join(out)
    note = (
        "> **与 85 题四段式对应**：每个代码文件均含【30 秒结论】【整体串讲】【项目证据】，"
        "与 `毕业答辩常见问题与答案-智比购.md` 同一套背诵逻辑。\n\n"
    )
    if "与 85 题四段式对应" not in text:
        text = text.replace("> **2026-05 修订**：", note + "> **2026-05 修订**：", 1)

    MD.write_text(text, encoding="utf-8")
    print(f"Updated {len(chunks)-1} synthesis blocks in mobile doc")


if __name__ == "__main__":
    main()
