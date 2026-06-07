# DealHunter — 改进记录

> 本文件记录所有对 dealhunter 项目的改进、优化、Bug 修复等操作。
> 创建时间：2026-05-02

---

## 改进记录格式

每条记录包含：日期、类别、范围、描述、状态

---

## 待改进项清单

### P0 — 高优先级

| # | 日期 | 类别 | 范围 | 描述 | 状态 |
|---|------|------|------|------|------|
| 1 | | 安全加固 | config.py, .env.example | SECRET_KEY 默认值不安全 | 待实施 |
| 2 | | Bug 修复 | spiders/__init__.py | TaobaoSpiderV3 和 PinduoduoDrissionSpider 未在 __init__.py 导出 | 待实施 |
| 3 | | 依赖风险 | requirements.txt | DrissionPage>=4.0.0 在 Python 3.14 上需测试兼容性 | 待验证 |

### P1 — 中优先级

| # | 日期 | 类别 | 范围 | 描述 | 状态 |
|---|------|------|------|------|------|
| 4 | | 代码质量 | spiders/*.py | 大量 try/except pass 静默吞异常 | 待实施 |
| 5 | | 安全加固 | application/routes/*.py | Flask 表单缺少 CSRF 保护 | 待实施 |
| 6 | | 代码质量 | requirements.txt | 所有依赖使用 >= 版本约束 | 待实施 |
| 7 | | 功能增强 | application/routes/web.py | 搜索关键词和页数缺少输入验证 | 待实施 |
| 8 | | 重构 | utils/*_anti_crawler.py | 四平台反爬模块大量重复代码 | 待实施 |

### P2 — 低优先级

| # | 日期 | 类别 | 范围 | 描述 | 状态 |
|---|------|------|------|------|------|
| 9 | | 功能增强 | services/price_forecast.py | 线性预测过于简单 | 待实施 |
| 10 | | 功能增强 | application/routes/api.py | API 缺少分页参数 | 待实施 |
| 11 | | 功能增强 | services/subscription_service.py | 订阅缺少价格提醒通知 | 待实施 |

---

## 已执行的改进记录

（暂无，等待后续操作填充）

---

## 版本变更日志

### 2026-05-02 — dealhunter 项目初始化

**操作**：从 ecommerce_price_comparison_FULL_SOURCE.txt 还原项目到 /workspace/dealhunter

**文件统计**：73 个源代码文件（排除 __pycache__、图片、.env、.pyc）

**相比上一版本（ecommerce_price_comparison）的核心变更**：

| 维度 | 旧版 | 新版 (dealhunter) |
|------|------|-------------------|
| 爬虫数量 | 8 个 | 11 个（+3） |
| 爬虫引擎 | 仅 Selenium | Selenium + DrissionPage + Requests 静态 |
| 引擎切换 | SPIDER_PROFILE | + JD_ENGINE + SUNING_ENGINE + PDD_ENGINE + TAOBAO_ENGINE |
| 新增服务 | 无 | DrissionBrowserSession、OneBoundClient |
| 依赖包 | 22 个 | 23 个（+DrissionPage） |
| 环境变量 | ~10 个 | ~25 个 |

**新增文件（7个）**：
- `spiders/jingdong_drission_spider.py` — 京东 DrissionPage 爬虫
- `spiders/pinduoduo_drission_spider.py` — 拼多多 DrissionPage 爬虫
- `spiders/suning_static_spider.py` — 苏宁 Requests 静态爬虫
- `spiders/taobao_spider_v3.py` — 淘宝 V3（Edge+JS注入+OneBound兜底）
- `services/drission_browser.py` — DrissionPage 会话管理
- `services/onebound_client.py` — OneBound API 兜底客户端
- `docs/COMPARISON_PROJECT0124.md` — project0124 对照文档

**关键架构改进**：
- `spider_manager.py` 新增 `_make_jingdong_spider()` 和 `_make_suning_spider()` 工厂函数
- 每个平台支持独立引擎选择，自动降级
- DrissionPage 爬虫支持 Cookie 持久化和人类行为模拟
