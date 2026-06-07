# DealHunter（电商比价系统）— 项目深度分析文档

> 本文档记录对 dealhunter 项目源代码的完整分析，防止上下文丢失。
> 生成时间：2026-05-02
> 源文件：ecommerce_price_comparison_FULL_SOURCE.txt（42021 行，73 个源代码文件）

---

## 一、项目概述

### 1.1 项目定位
- **名称**：电商比价系统（DealHunter / 智比购 Web）
- **性质**：计算机专业毕业设计项目
- **核心功能**：从淘宝、京东、拼多多、苏宁四大电商平台爬取商品信息和价格数据，实现跨平台价格对比、价格历史追踪、价格趋势预测

### 1.2 技术栈
| 层级 | 技术 |
|------|------|
| Web 框架 | Flask 3.x + Jinja2 模板 |
| ORM | Flask-SQLAlchemy 3.x + SQLAlchemy 2.x |
| 数据库 | MySQL 8.0+（ROW_NUMBER() 窗口函数） |
| 爬虫引擎 | Selenium（Chrome/Edge）+ DrissionPage（Edge）+ Requests（静态） |
| 反爬虫 | 贝塞尔曲线鼠标轨迹、Sign 签名、WOFF 字体解析、AES Cookie 加密、Canvas 指纹绕过、限流控制 |
| 异步任务 | Celery + Redis（可选，默认后台线程） |
| 前端 | HTML + CSS + JavaScript + ECharts 5.x（CDN） |
| 新增依赖 | DrissionPage >= 4.0.0（京东/拼多多 DrissionPage 爬虫） |

### 1.3 运行环境
- Python 3.10~3.12（推荐 3.11.x，3.14 需测试兼容性）
- MySQL 8.0+
- Edge 浏览器（Selenium 驱动 + DrissionPage）
- Redis（可选，仅 Celery 模式需要）

---

## 二、项目架构

### 2.1 分层架构
```
用户交互层 (Presentation)
  ├── index.html          首页（搜索入口）
  ├── search.html         搜索结果页
  ├── detail.html         商品详情页（价格走势图）
  ├── compare.html        多平台比价页
  ├── crawler.html        爬虫管理中心
  ├── subscriptions.html  我的订阅
  ├── auth/login.html     登录
  └── auth/register.html  注册
       │
Web 服务层 (Flask Routes)
  ├── web_bp      服务端渲染路由
  ├── api_bp      REST API（/api/v1）
  └── auth_bp     认证路由
       │
业务逻辑层 (Services)
  ├── auth_service.py          用户认证
  ├── crawl_queue.py           采集任务调度
  ├── crawl_runner.py          采集执行器（ThreadPoolExecutor 并行）
  ├── subscription_service.py  商品订阅与价格刷新
  ├── price_forecast.py        线性价格预测
  ├── drission_browser.py      DrissionPage 浏览器会话管理 [新增]
  └── onebound_client.py       OneBound API 兜底客户端 [新增]
       │
爬虫执行层 (Spiders) — 11 个爬虫实现
  ├── 淘宝: taobao_spider.py / taobao_spider_edge.py / taobao_spider_enhanced.py / taobao_spider_v3.py [新增]
  ├── 京东: jingdong_spider.py / jingdong_drission_spider.py [新增]
  ├── 拼多多: pinduoduo_spider.py / pdd_spider.py / pinduoduo_drission_spider.py [新增]
  └── 苏宁: suning_spider.py / suning_spider_edge.py / suning_static_spider.py [新增]
       │
反爬工具层 (Utils) — 8 个模块
  ├── anti_crawler.py          通用反爬工具
  ├── advanced_anti_crawler.py 高级反爬工具集
  ├── edge_anti_crawler.py     淘宝 Edge 反爬
  ├── jd_anti_crawler.py       京东反爬
  ├── suning_anti_crawler.py   苏宁反爬
  ├── pdd_anti_crawler.py      拼多多反爬
  ├── taobao_sign.py           淘宝 Sign 签名
  └── woff_parser.py           WOFF 字体解析
       │
数据访问层 (Models)
  ├── database.py      DatabaseManager 兼容门面
  ├── orm_models.py    SQLAlchemy ORM 模型（7个）
  └── schema.sql       建表 SQL
       │
数据存储层 (MySQL)
  ├── products / price_history / users / subscriptions
  ├── crawl_tasks / cookie_pool / proxy_pool
```

---

## 三、核心变更（相比上一版本）

### 3.1 多引擎爬虫架构

新版引入了**每个平台独立引擎选择**机制，通过环境变量控制：

| 平台 | 环境变量 | 可选引擎 | 默认 |
|------|---------|---------|------|
| 淘宝 | `TAOBAO_ENGINE` | `profile`（跟随SPIDER_PROFILE）/ `v3`（Edge+JS注入） | `profile` |
| 京东 | `JD_ENGINE` | `auto` / `drission` / `selenium` | `auto` |
| 拼多多 | `PDD_ENGINE` | `selenium` / `drission` / `auto` | `selenium` |
| 苏宁 | `SUNING_ENGINE` | `browser`（Edge）/ `http`（静态Requests） | `browser` |

### 3.2 新增爬虫实现

| 爬虫 | 文件 | 引擎 | 来源 | 说明 |
|------|------|------|------|------|
| `TaobaoSpiderV3` | taobao_spider_v3.py | Selenium Edge | project0124 | 支持 debugger 连接 + OneBound API 兜底 |
| `JingdongDrissionSpider` | jingdong_drission_spider.py | DrissionPage | project0124 | 访客模式搜索，遇登录页自动跳过 |
| `PinduoduoDrissionSpider` | pinduoduo_drission_spider.py | DrissionPage | project0124 | 模拟搜索输入+滑块验证 |
| `SuningStaticSpider` | suning_static_spider.py | Requests | project0124 | 无浏览器依赖，纯 HTTP 抓取 |

### 3.3 新增服务

| 服务 | 文件 | 功能 |
|------|------|------|
| `DrissionBrowserSession` | services/drission_browser.py | DrissionPage 会话管理、Cookie 持久化、人类行为模拟 |
| `OneBoundClient` | services/onebound_client.py | OneBound API 兜底（浏览器失败时回退） |

### 3.4 spider_manager.py 引擎工厂

```python
_make_jingdong_spider()  # JD_ENGINE: auto → drission → selenium
_make_suning_spider()    # SUNING_ENGINE: browser → http
build_platform_spiders() # 综合所有平台引擎选择
```

---

## 四、环境变量完整清单

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `DB_HOST` | localhost | MySQL 主机 |
| `DB_PORT` | 3306 | MySQL 端口 |
| `DB_USER` | root | MySQL 用户 |
| `DB_PASSWORD` | (空) | MySQL 密码 |
| `DB_NAME` | ecommerce_price_comparison | 数据库名 |
| `DATABASE_URL` | (空) | 完整连接串（优先） |
| `SECRET_KEY` | dev-change-me | Flask Session 密钥 |
| `FLASK_ENV` | development | 环境 |
| `USE_CELERY` | 0 | Celery 开关 |
| `CELERY_BROKER_URL` | redis://localhost:6379/0 | Celery broker |
| `SPIDER_PROFILE` | basic | 爬虫档位（basic/enhanced/edge） |
| `TAOBAO_ENGINE` | profile | 淘宝引擎（profile/v3） |
| `TAOBAO_USE_DEBUGGER` | (注释) | v3 模式 debugger 连接 |
| `TAOBAO_DEBUGGER_ADDRESS` | (注释) | Edge debugger 地址 |
| `JD_ENGINE` | auto | 京东引擎（auto/drission/selenium） |
| `PDD_ENGINE` | selenium | 拼多多引擎（selenium/drission/auto） |
| `SUNING_ENGINE` | browser | 苏宁引擎（browser/http） |
| `CRAWLER_HEADLESS` | (注释) | 通用无头模式 |
| `CRAWLER_REQUIRE_LOGIN` | 0 | 遇登录页是否等待 |
| `CRAWLER_ALLOW_COOKIE_REUSE` | 0 | Cookie 复用 |
| `ONEBOUND_API_URL` | (注释) | OneBound API 地址 |
| `ONEBOUND_API_KEY` | (注释) | OneBound API 密钥 |
| `ONEBOUND_API_SECRET` | (注释) | OneBound API 密钥 |
| `REQUEST_DELAY_MIN` | 1 | 爬虫最小延迟 |
| `REQUEST_DELAY_MAX` | 8 | 爬虫最大延迟 |
| `HEADLESS` | false | Selenium 无头模式 |
| `JD_EDGE_VISIBLE` | (注释) | 京东 Edge 可见 |
| `SUNING_EDGE_VISIBLE` | (注释) | 苏宁 Edge 可见 |
| `EDGE_DRIVER_PATH` | (注释) | EdgeDriver 路径 |

---

## 五、文件清单（73 个源代码文件）

### 根目录（17）
`.env.example` `.gitignore` `README.md` `app.py` `celery_app.py` `config.py` `extensions.py` `generate_test_data.py` `init_db.py` `requirements.txt` `spider_manager.py` `start.bat` `start.sh` `test_anti_crawler.py` `wsgi.py`

### application/（5）
`__init__.py` `routes/__init__.py` `routes/api.py` `routes/auth.py` `routes/web.py`

### models/（3）
`database.py` `orm_models.py` `schema.sql`

### services/（8）
`__init__.py` `auth_service.py` `crawl_queue.py` `crawl_runner.py` `drission_browser.py` `onebound_client.py` `price_forecast.py` `subscription_service.py`

### spiders/（13）
`__init__.py` `jingdong_drission_spider.py` `jingdong_spider.py` `pdd_spider.py` `pinduoduo_drission_spider.py` `pinduoduo_spider.py` `suning_spider.py` `suning_spider_edge.py` `suning_static_spider.py` `taobao_spider.py` `taobao_spider_edge.py` `taobao_spider_enhanced.py` `taobao_spider_v3.py`

### tasks/（2）
`__init__.py` `crawl_tasks.py`

### utils/（8）
`advanced_anti_crawler.py` `anti_crawler.py` `edge_anti_crawler.py` `jd_anti_crawler.py` `pdd_anti_crawler.py` `suning_anti_crawler.py` `taobao_sign.py` `woff_parser.py`

### web/（10）
`static/css/style.css` `templates/base.html` `templates/compare.html` `templates/crawler.html` `templates/detail.html` `templates/index.html` `templates/search.html` `templates/subscriptions.html` `templates/auth/login.html` `templates/auth/register.html`

### docs/（7）
`advanced_anti_crawler.md` `anti_crawler_technical.md` `COMPARISON_PROJECT0124.md` `ENVIRONMENT_AUDIT_AND_RECOVERY.md` `ENVIRONMENT_AUDIT_SUPPLEMENT.md` `project_technical_analysis.md` `requirement_checklist.md`

### scripts/（2）
`backup_before_upgrade.ps1` `export_full_project_txt.py`

---

## 六、数据模型（7 个 ORM 模型）

| 模型 | 表名 | 关键字段 |
|------|------|---------|
| Product | products | id, external_product_id(→product_id), platform, title, main_image, shop_name, product_url |
| PriceHistory | price_history | id, product_id(FK), price, original_price, discount, sales_volume, good_rate, record_date |
| User | users | id, username, password_hash |
| Subscription | subscriptions | id, user_id(FK), product_id(FK), keyword, last_price, last_direction, last_check_at |
| CrawlTask | crawl_tasks | id, keyword, platforms_json, max_pages, status, error_message, result_summary_json, progress_json, celery_task_id |
| CookiePoolEntry | cookie_pool | id, platform, cookie_text, is_valid, last_used |
| ProxyPoolEntry | proxy_pool | id, ip, port, protocol, is_valid, success_count, fail_count |

---

## 七、HTTP 路由一览

### web_bp（无前缀）
`/` `/search` `/product/<id>` `/product/<id>/subscribe` `/subscriptions` `/subscriptions/<id>/crawl` `/crawler` `/compare` `/api/price_history/<id>`

### api_bp（/api/v1）
`/health` `/products/search` `/crawl/tasks` (POST/GET) `/crawl/tasks/<id>` `/compare/series` `/products/<id>/forecast`

### auth_bp
`/login` `/register` `/logout`
