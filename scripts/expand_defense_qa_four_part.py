#!/usr/bin/env python3
"""Expand 毕业答辩常见问题与答案 to four-part format per question."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MD = ROOT / "docs" / "毕业答辩常见问题与答案-智比购.md"

# Per-question overrides: (conclusion, points rows as list of [aspect, detail], evidence)
OVERRIDES: dict[str, tuple[str, list[list[str]], str]] = {
    "2": (
        "用了分层、策略、工厂、装饰器等模式，目的是加平台、改模块互不影响。",
        [
            ["MVC/分层", "路由接 HTTP，services 写业务，database/ORM 访问库"],
            ["策略模式", "各平台爬虫接口统一，SpiderManager 选具体实现"],
            ["装饰器", "login_required 统一管理端鉴权"],
            ["模板方法", "爬取流程骨架相同，各平台只改解析"],
        ],
        "见 spider_manager.py、crawl_runner.py、routes/api.py。",
    ),
    "8": (
        "以手工端到端为主，脚本复现功能与接口压测；pytest 可补单元测试。",
        [
            ["功能测试", "15/15，见第六章 TXT 第一节"],
            ["接口测试", "五接口各 5 次毫秒，TXT 第二节"],
            ["爬虫测试", "四平台 2 页，任务 142～147，TXT 第三节"],
            ["单元/集成", "可对解析、签名写 pytest；Flask 测试客户端打 API"],
        ],
        "docs/第六章测试结果记录_2026-05-23_004821.txt",
    ),
    "12": (
        "难点在多平台反爬、解析差异和环境；用分平台爬虫、签名/字体、9222 登录等解决。",
        [
            ["淘宝", "签名、字体价、9222 Edge 登录；任务 147 对齐后约 94 条"],
            ["京东", "动态页，DrissionPage/Selenium 备用"],
            ["环境", "单 Flask 进程；错误翻页参数已修"],
            ["业务", "跨平台比价靠标题与比价接口；分类用规则+BERT"],
        ],
        "test_results_taobao_aligned_2026-05-23_010634.json",
    ),
}

EVIDENCE_DEFAULT = "见项目 `backend/`、`frontend/` 与 `docs/第六章测试结果记录_2026-05-23_004821.txt`。"
EVIDENCE_CRAWL = "采集任务 142～147；附录采集入库全流程。"
EVIDENCE_DB = "orm_models.py、schema.sql；第六节表补。"
EVIDENCE_NOT_IMPL = "本系统未实现该功能，答辩如实说明并可述扩展方向。"


def guess_evidence(title: str, body: str) -> str:
    t = title + body
    if "未实现" in body or "**未实现**" in body:
        return EVIDENCE_NOT_IMPL
    if any(x in t for x in ("爬虫", "采集", "淘宝", "京东", "苏宁", "拼多多")):
        return EVIDENCE_CRAWL
    if any(x in t for x in ("表", "数据库", "ER", "主键", "外键", "完整性")):
        return EVIDENCE_DB
    if any(x in t for x in ("测试", "表 6", "第六章")):
        return "docs/第六章测试结果记录_2026-05-23_004821.txt"
    return EVIDENCE_DEFAULT


def first_sentence(text: str, max_len: int = 120) -> str:
    text = re.sub(r"\*\*", "", text)
    for sep in ("。", "；", ";"):
        if sep in text:
            s = text.split(sep)[0].strip() + "。"
            if len(s) <= max_len:
                return s
    return text[:max_len].strip() + ("…" if len(text) > max_len else "")


def split_points(body: str, n: int = 4) -> list[list[str]]:
    body = re.sub(r"\*\*", "", body)
    # Try numbered or semicolon splits
    parts = re.split(r"[；;。]\s*", body)
    parts = [p.strip() for p in parts if len(p.strip()) > 4]
    if len(parts) < 2:
        parts = [body]
    rows = []
    for i, p in enumerate(parts[:n]):
        if "：" in p[:20]:
            a, b = p.split("：", 1)
            rows.append([a.strip()[:12], b.strip()[:80]])
        else:
            rows.append([f"要点{i+1}", p.strip()[:90]])
    while len(rows) < 2:
        rows.append(["补充", "与上文一致，见整体串讲。"])
    return rows[:n]


def qid_from_title(title: str) -> str | None:
    m = re.match(r"^###\s+(\d+)\.", title)
    if m:
        return m.group(1)
    m = re.match(r"^###\s+功能(\d+)", title)
    if m:
        return f"功能{m.group(1)}"
    m = re.match(r"^###\s+补(\d+)", title)
    if m:
        return f"补{m.group(1)}"
    m = re.match(r"^###\s+表补(\d+)", title)
    if m:
        return f"表补{m.group(1)}"
    return None


def format_four_part(title: str, body: str, qid: str | None) -> str:
    if qid and qid in OVERRIDES:
        conclusion, points, evidence = OVERRIDES[qid]
    else:
        conclusion = first_sentence(body)
        points = split_points(body)
        evidence = guess_evidence(title, body)

    lines = [
        f"**【30 秒结论】** {conclusion}",
        "",
        "**【分点展开】**",
        "",
        "| 要点 | 说明 |",
        "|------|------|",
    ]
    for row in points:
        lines.append(f"| {row[0]} | {row[1]} |")
    lines.extend(
        [
            "",
            f"**【整体串讲】** {body.strip()}",
            "",
            f"**【项目证据】** {evidence}",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    text = MD.read_text(encoding="utf-8")
    # Skip Q1 already formatted
    pattern = re.compile(
        r"(###[^\n]+\n\n)(?:\*\*【30 秒结论】\*\*.*?\n\n---\n\n|\*\*答\*\*[：:]\s*)(.+?)(?=\n\n---\n\n###|\n\n---\n\n## |\Z)",
        re.DOTALL,
    )

    def repl(m: re.Match) -> str:
        header = m.group(1)
        body = m.group(2).strip()
        if "【30 秒结论】" in body:
            return m.group(0)  # already done
        if body.startswith("【30 秒结论】"):
            return m.group(0)
        # strip old 答 prefix if captured wrongly
        body = re.sub(r"^\*\*答\*\*[：:]\s*", "", body)
        qid = qid_from_title(header)
        if header.strip().startswith("### 1."):
            return m.group(0)
        formatted = format_four_part(header, body, qid)
        return header + formatted + "\n---\n\n"

    new_text = pattern.sub(repl, text)
    # Second pass for remaining **答** only blocks
    pattern2 = re.compile(
        r"(###[^\n]+\n\n)\*\*答\*\*[：:]\s*(.+?)(?=\n\n---)",
        re.DOTALL,
    )

    def repl2(m: re.Match) -> str:
        header = m.group(1)
        body = m.group(2).strip()
        if "【30 秒结论】" in m.group(0):
            return m.group(0)
        if header.strip().startswith("### 1."):
            return m.group(0)
        qid = qid_from_title(header)
        formatted = format_four_part(header, body, qid)
        return header + formatted + "\n\n---"

    new_text = pattern2.sub(repl2, new_text)

    note = (
        "> **四段式说明**：每题含【30 秒结论】【分点展开】【整体串讲】【项目证据】；"
        "第 1 题为手工示范，其余由脚本辅助生成，请结合代码核对后背诵。\n\n"
    )
    if "四段式说明" not in new_text:
        new_text = new_text.replace(
            "> **配套文档**：",
            note + "> **配套文档**：",
        )

    MD.write_text(new_text, encoding="utf-8")
    print(f"Updated {MD}")


if __name__ == "__main__":
    main()
