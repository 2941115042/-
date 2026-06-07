SIZE: 4028
========================================================================================
# project0124 与 ecommerce_price_comparison（本项目）对照与升级说明

本文档说明 **`D:\project0124`** 与 **`D:\project_new_demo\ecommerce_price_comparison`** 的能力边界，以及本项目作为「在 0124 能力之上的升级版」时的设计取舍。

## 1. 产品画像差异（你的预期）

| 维度 | project0124 | 本项目 |
|------|----------------|--------|
| 定位 | 偏「完整论文/中大型后端」：JWT、多级品类（SKU/SPU）、推荐、分析路由、Mongo 原始仓等 | **毕业设计可用的单体比价站**：Flask + Jinja、会话登录、订阅、ECharts、爬虫任务与进度、环境/备份文档 |
| 技术栈 | 前后端分离（Vue 等）+ 重量级分类与数据处理管线 | **服务端渲染为主**，反爬工具模块集中（`utils/*`、多档蜘蛛） |
| 依赖心态 | 调度器强绑定 `app.services.*` 与 ORM | **蜘蛛可通过 `models.database.db` 入库**，与 Web 共用同一套 `Product` / `PriceHistory` |

结论：**功能广度**上 0124 更大；**与你描述的目标画像**（可视化比价站 + 可扩展反爬 + 文档清晰）更贴近的是**本项目**。升级方向是：**在保留本项目画像的前提下，把 0124 里已验证的爬虫链路吃进来**。

## 2. 爬虫与调度对照

| 平台 | project0124（`crawler_dispatcher`） | 本项目（升级后） |
|------|----------------------------------------|------------------|
| 淘宝 | `TaobaoCrawlerV3`：debugger / 独立 Edge + JS 抽卡、OneBound 兜底 | **`TAOBAO_ENGINE=v3`**：`TaobaoSpiderV3`；**`profile`**（默认）则随 `SPIDER_PROFILE` 使用 Enhanced / Edge / 基础 Selenium |
| 京东 | **`JdCrawlerDP`（DrissionPage）** | **`JD_ENGINE=auto`**：`JingdongDrissionSpider` 或 `JingdongSpider` |
| 苏宁 | `SuningStaticCrawler`（默认）或 `SuningCrawlerService`（Edge） | **`SUNING_ENGINE=browser`**：`SuningSpider`；**`http`**：`SuningStaticSpider` |
| 拼多多 | **`PddCrawlerDP`（DrissionPage）** | **`PDD_ENGINE=drission` 或 `auto`**：`PinduoduoDrissionSpider`；默认 **`selenium`** |

## 3. 0124 有而本项目原本偏弱、现已补齐的点

1. **京东 DrissionPage 链路**：已迁移为 `services/drission_browser.py` + `spiders/jingdong_drission_spider.py`，行为对齐 `jd_crawler_dp`（访客 URL、翻页规则、多选择器抽卡、反爬等待）。
2. **苏宁静态兜底**：`spiders/suning_static_spider.py`，对应 `suning_crawler_static`，通过 `SUNING_ENGINE=http` 启用。
3. **淘宝 V3 + 拼多多 Drission**：`spiders/taobao_spider_v3.py`（`TAOBAO_ENGINE=v3`）、`spiders/pinduoduo_drission_spider.py`（`PDD_ENGINE=drission|auto`）；可选 **`services/onebound_client.py`** 作淘宝 API 兜底。
4. **依赖**：`requirements.txt` 含 **`DrissionPage`**。

## 4. 0124 有更多、本项目刻意不一次性搬来的部分

- **JWT 用户体系 / SKU·SPU·三级品类 / 推荐 / 独立前端工程**：与当前「会话 + 简 ORM」画像不一致。
- **完整原始数据管道（Mongo）**：未并入 MySQL 主链路。

注：淘宝/拼多多 0124 能力已通过 **V3 / Drission** 蜘蛛接入 `spider_manager`，不再单独依赖 0124 仓库。

## 5. 环境变量速查（升级相关）

| 变量 | 含义 |
|------|------|
| `SPIDER_PROFILE` | `basic` / `enhanced` / `edge`（在 `TAOBAO_ENGINE=profile` 时作用于淘宝） |
| `TAOBAO_ENGINE` | `profile` / `v3` |
| `PDD_ENGINE` | `selenium` / `drission` / `auto` |
| `JD_ENGINE` | `auto` / `drission` / `selenium` |
| `SUNING_ENGINE` | `browser` / `http` |
| `CRAWLER_ALLOW_COOKIE_REUSE` | Drission 是否写 `cookies/` 下 JSON |
| `CRAWLER_REQUIRE_LOGIN` | 是否等待人工登录（京东/拼多多等） |


## 6. 合规与预期管理

两个项目均面向「**公开搜索结果页、毕业设计/研究**」场景。**未登录可抓**取决于平台当时策略；反爬与法律风险需自行评估。代码层只能提高**可运行性与可切换兜底**，无法承诺永久不被封禁。


========