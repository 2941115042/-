# 智比购 (DealHunter) — 项目深度理解 Log

> **最后更新**: 2026-05-05  
> **用途**: 历史上下文压缩后，阅读此文件可快速恢复对项目的完整理解，与用户无缝对接。

---

## 一、项目概览

| 项 | 值 |
|---|---|
| 项目名 | 智比购 (DealHunter) |
| 定位 | 多平台电商比价系统（毕业设计） |
| 技术栈 | Flask 3 + SQLAlchemy 2 + MySQL + Jinja2 + ECharts + Celery/Redis(可选) |
| 启动方式 | `python app.py` → 0.0.0.0:5000 |
| 数据库 | MySQL `ecommerce_price_comparison` |
| 支持平台 | 淘宝、京东、拼多多、苏宁 |
| 前端风格 | 深色毛玻璃 UI 2.0（紫/靛蓝主色调） |

---

## 二、项目目录结构

```
dealhunter/
├── app.py                      # Flask 开发入口
├── wsgi.py                     # 生产 WSGI 入口 (Gunicorn)
├── config.py                   # 配置（从 .env 读取）
├── extensions.py               # Flask 扩展 (db, migrate)
├── celery_app.py               # Celery 异步任务配置
├── spider_manager.py           # 爬虫管理器（统一调度）
├── init_db.py                  # 数据库初始化脚本
├── generate_test_data.py       # 测试数据生成脚本
├── requirements.txt            # Python 依赖
├── .env.example                # 环境变量模板
├── start.bat / start.sh        # 快速启动脚本
│
├── application/                # Flask 应用工厂
│   ├── __init__.py             # create_app() 工厂函数
│   └── routes/
│       ├── api.py              # REST API 蓝图 (/api/v1/*)
│       ├── auth.py             # 认证蓝图 (/login, /register, /logout)
│       └── web.py              # 页面蓝图 (/, /search, /product, /crawler, /compare, /subscriptions)
│
├── models/
│   ├── orm_models.py           # SQLAlchemy ORM 模型（8张表）
│   ├── database.py             # 数据库操作层 (DatabaseManager 单例)
│   └── schema.sql              # 建表 SQL 参考
│
├── spiders/                    # 爬虫（16个文件）
│   ├── __init__.py             # 统一导出
│   ├── taobao_spider.py        # 淘宝 - Chrome 基础版
│   ├── taobao_spider_lite.py   # 淘宝 - Edge 轻量版（默认）
│   ├── taobao_spider_edge.py   # 淘宝 - Edge 增强反爬版
│   ├── taobao_spider_enhanced.py # 淘宝 - Chrome 增强版（Sign+字体）
│   ├── taobao_spider_v3.py     # 淘宝 - V3版（JS注入+API兜底）
│   ├── jingdong_spider.py      # 京东 - Selenium Edge（默认）
│   ├── jingdong_drission_spider.py # 京东 - DrissionPage
│   ├── pinduoduo_spider.py     # 拼多多 - Selenium Edge（默认）
│   ├── pinduoduo_api_spider.py # 拼多多 - 官方API
│   ├── pinduoduo_drission_spider.py # 拼多多 - DrissionPage
│   ├── pdd_spider.py           # 拼多多 - Playwright（async，未集成）
│   ├── suning_spider.py        # 苏宁 - Selenium Edge（默认）
│   ├── suning_spider_edge.py   # 苏宁 - Edge 增强反爬版
│   ├── suning_static_spider.py # 苏宁 - 纯HTTP requests
│   └── manmanbuy_spider.py     # 慢慢买 - 历史价格OCR（独立服务）
│
├── services/
│   ├── auth_service.py         # Session 认证服务
│   ├── crawl_runner.py         # 多平台并行爬取执行器
│   ├── crawl_queue.py          # 任务调度（Celery/线程降级）
│   ├── drission_browser.py     # DrissionPage 浏览器会话管理
│   ├── onebound_client.py      # OneBound API 兜底客户端
│   ├── price_forecast.py       # 线性价格预测
│   ├── price_history_service.py # 外部历史价格服务（慢慢买）
│   └── subscription_service.py # 商品订阅服务
│
├── tasks/
│   └── crawl_tasks.py          # Celery 任务定义
│
├── utils/                      # 反爬工具
│   ├── anti_crawler.py         # 基础反爬（UA/代理/Cookie/鼠标/字体）
│   ├── advanced_anti_crawler.py # 淘宝高级反爬（12大策略）
│   ├── edge_anti_crawler.py    # Edge浏览器反爬（淘宝/苏宁共用）
│   ├── jd_anti_crawler.py      # 京东反爬（Sign/h5st/滑块/泊松延迟）
│   ├── pdd_anti_crawler.py     # 拼多多反爬（Playwright/配额/代理）
│   ├── suning_anti_crawler.py  # 苏宁反爬（SHA256/VMP滑块/联盟API）
│   ├── taobao_sign.py          # 淘宝Sign签名算法
│   ├── woff_parser.py          # WOFF字体解析+OCR数字识别
│   └── stealth.min.js          # Chrome stealth 注入脚本
│
├── web/
│   ├── templates/              # Jinja2 模板（8个页面）
│   │   ├── base.html           # 基础模板（导航栏+Flash+页脚）
│   │   ├── index.html          # 首页（Hero+搜索卡片）
│   │   ├── search.html         # 搜索结果（商品网格）
│   │   ├── detail.html         # 商品详情（对比条+双图表）
│   │   ├── compare.html        # 比价看板（各平台最低价）
│   │   ├── crawler.html        # 爬虫管理（任务创建+进度监控）
│   │   ├── subscriptions.html  # 我的订阅（涨跌表格）
│   │   └── auth/               # 登录/注册
│   └── static/css/style.css    # 全站样式（UI 2.0 深色毛玻璃）
│
└── docs/                       # 文档
    └── 历史价格功能_改动记录.md  # 慢慢买功能改动（已推迟集成）
```

---

## 三、数据库表结构（8张表）

### 核心业务表
| 表名 | 用途 | 关键字段 |
|------|------|---------|
| `products` | 商品基础信息 | id, product_id(平台ID), platform, title, main_image, shop_name, product_url; UK(platform, product_id) |
| `price_history` | 价格历史 | id, product_id(FK→products), price, original_price, discount, sales_volume, good_rate, record_date; UK(product_id, record_date) |
| `crawl_tasks` | 采集任务 | id, keyword, platforms_json, max_pages, status(pending/running/success/failed), progress_json, result_summary_json |
| `users` | 用户 | id, username(UK), password_hash |
| `subscriptions` | 商品订阅 | id, user_id(FK), product_id(FK), keyword, last_price, last_direction(up/down/same), last_check_at; UK(user_id, product_id) |

### 辅助表
| 表名 | 用途 | 关键字段 |
|------|------|---------|
| `cookie_pool` | Cookie池 | id, platform, cookie_text, is_valid |
| `proxy_pool` | 代理池 | id, ip, port, protocol, is_valid, success_count, fail_count |
| `price_history_external` | 外部历史价格(慢慢买) | id, product_id, platform, price, price_date, data_source, is_recommended; UK(product_id, platform, price_date, data_source) |

**注意**: `schema.sql` 中缺少 `users` 和 `subscriptions` 的建表语句，这两张表通过 `init_db.py` 中的 Python 代码创建。`price_history_external` 也需手动创建（见 `docs/历史价格功能_改动记录.md`）。

---

## 四、Flask 应用架构

### 4.1 应用工厂 (`application/__init__.py`)
```
create_app()
  ├── 加载配置 (config.get_config)
  ├── 初始化扩展 (db, migrate)
  ├── 注册 ORM 模型
  ├── 注册蓝图:
  │   ├── auth_bp    → 无前缀
  │   ├── web_bp     → 无前缀
  │   └── api_bp     → /api/v1
  ├── 注入 nav_user 上下文变量
  └── 配置日志
```

### 4.2 路由端点一览

**auth_bp (认证)**:
| 方法 | 路径 | 功能 | 认证 |
|------|------|------|------|
| GET/POST | /login | 登录 | 否 |
| GET/POST | /register | 注册 | 否 |
| GET | /logout | 登出 | 否 |

**web_bp (页面)**:
| 方法 | 路径 | 功能 | 认证 |
|------|------|------|------|
| GET | / | 首页 | 否 |
| GET | /search | 搜索结果 | 否 |
| GET | /product/<id> | 商品详情 | 否 |
| POST | /product/<id>/subscribe | 订阅商品 | 是 |
| GET | /subscriptions | 我的订阅 | 是 |
| POST | /subscriptions/<id>/crawl | 为订阅创建采集任务 | 是 |
| GET | /crawler | 爬虫管理 | 否 |
| GET | /compare | 比价看板 | 否 |
| GET | /api/price_history/<id> | 遗留价格历史JSON | 否 |

**api_bp (REST API, 前缀 /api/v1)**:
| 方法 | 路径 | 功能 | 认证 |
|------|------|------|------|
| GET | /health | 健康检查 | 否 |
| GET | /products/search?q=&platform= | 商品搜索 | 否 |
| POST | /crawl/tasks | 创建采集任务 | 否 |
| GET | /crawl/tasks/<id> | 任务详情 | 否 |
| GET | /crawl/tasks?limit= | 任务列表 | 否 |
| GET | /crawl/tasks/<id>/products | 任务商品数据 | 否 |
| GET | /compare/series?q= | 多平台价格走势 | 否 |
| GET | /products/<id>/forecast | 价格预测(7天) | 否 |

**重要**: 所有 API 端点均无认证和速率限制（P1-4 问题，已决定不修复）。

### 4.3 模板继承树
```
base.html (导航栏 + Flash消息 + 页脚)
  ├── index.html        (首页: Hero + 搜索卡片 + 功能介绍)
  ├── search.html       (搜索结果: 商品网格)
  ├── detail.html       (商品详情: 对比条 + ECharts双图表)
  ├── compare.html      (比价看板: 各平台最低价卡片)
  ├── crawler.html      (爬虫管理: 任务创建 + 进度监控 + 数据弹窗)
  ├── subscriptions.html (我的订阅: 涨跌表格)
  ├── auth/login.html   (登录: 双栏卡片)
  └── auth/register.html (注册: 双栏卡片反向)
```

---

## 五、爬虫体系

### 5.1 SpiderManager (`spider_manager.py`)

**核心类**: `SpiderManager`  
**默认 profile**: `lite` (环境变量 `SPIDER_PROFILE`)

**profile → 爬虫映射**:
| Profile | 淘宝 | 京东 | 拼多多 | 苏宁 |
|---------|------|------|--------|------|
| lite (默认) | TaobaoSpiderLite | JingdongSpider | PinduoduoSpider | SuningSpider |
| basic | TaobaoSpider | JingdongSpider | PinduoduoSpider | SuningSpider |
| edge | TaobaoSpiderEdge | JingdongSpider | PinduoduoSpider | SuningSpider |
| enhanced | TaobaoSpiderEnhanced | JingdongSpider | PinduoduoSpider | SuningSpider |

**环境变量覆盖**:
| 变量 | 值 | 效果 |
|------|---|------|
| JD_ENGINE | drission | 京东用 DrissionPage |
| PDD_ENGINE | api | 拼多多用官方API |
| SUNING_ENGINE | http/static/requests | 苏宁用纯HTTP |

**统一接口**: 所有爬虫都有 `start()`, `close()`, `search_products(keyword, max_pages) -> List[Dict]`

### 5.2 爬虫返回格式（统一）
```python
{
    "platform": str,           # "taobao"/"jingdong"/"pinduoduo"/"suning"
    "product_id": str,         # 平台内部商品ID
    "title": str,              # 商品标题
    "main_image": str,         # 主图URL
    "price": float,            # 当前价格
    "original_price": float|None,  # 原价
    "discount": float|None,    # 优惠金额
    "sales_volume": str,       # 销量/评价数
    "good_rate": str,          # 好评率
    "shop_name": str,          # 店铺名
    "product_url": str,        # 商品链接
}
```

### 5.3 未集成到 SpiderManager 的爬虫
| 文件 | 原因 |
|------|------|
| taobao_spider_v3.py | 未在 __init__.py 导出 |
| pinduoduo_drission_spider.py | 未在 __init__.py 导出 |
| pdd_spider.py | async 异步，与同步 SpiderManager 不兼容 |
| suning_spider_edge.py | 未在 __init__.py 导出 |
| manmanbuy_spider.py | 独立服务，由 price_history_service.py 调用 |

### 5.4 爬虫任务执行流程
```
用户创建任务 (POST /api/v1/crawl/tasks)
  → crawl_queue.enqueue_crawl_task()
    → USE_CELERY=1: Celery 异步 (tasks/crawl_tasks.py → crawl_runner.py)
    → USE_CELERY=0: 后台线程降级
  → crawl_runner.run_crawl_for_task(task_id)
    → ThreadPoolExecutor(4 workers) 并行爬取各平台
    → SpiderManager.search_platform() 逐平台执行
    → 实时更新 progress_json 到数据库
    → 完成后写入 result_summary_json
```

---

## 六、反爬技术体系

### 6.1 各平台反爬对比

| 特性 | 淘宝 | 京东 | 拼多多 | 苏宁 |
|------|------|------|--------|------|
| 默认浏览器 | Edge (lite) | Edge | Edge | Edge |
| Sign算法 | MD5取前16位 | MD5大写 | 无 | SHA256小写64位 |
| 字体反爬 | WOFF+OCR | 无 | 无 | 无 |
| 滑块验证码 | 无 | OpenCV模板匹配 | DrissionPage拖动 | VMP 20块打乱还原 |
| 限流 | 80次/5分钟 | 30次/5分钟 | 20次/小时 | 30次/5分钟 |
| 请求间隔 | 1~8秒随机 | 泊松分布(均值2秒) | 5~12秒 | 泊松分布(均值2秒) |
| Canvas绕过 | 有 | 有 | 有 | 有 |
| XHR拦截 | 有 | 无 | 无 | 无 |
| AES解密 | 有 | 无 | 无 | 无 |
| Cookie加密 | AES-256-GCM | AES-256-GCM | JSON文件 | AES-256-GCM |

### 6.2 工具文件对应关系
| 工具文件 | 主要服务平台 | 被引用 |
|---------|-------------|--------|
| anti_crawler.py | 通用（淘宝基础版） | taobao_spider.py, taobao_spider_enhanced.py |
| edge_anti_crawler.py | 淘宝/苏宁 Edge版 | taobao_spider_edge.py, suning_spider_edge.py, jingdong_spider.py |
| jd_anti_crawler.py | 京东 | jingdong_spider.py |
| pdd_anti_crawler.py | 拼多多 | pdd_spider.py |
| suning_anti_crawler.py | 苏宁 | suning_spider_edge.py |
| taobao_sign.py | 淘宝 | taobao_spider_enhanced.py |
| woff_parser.py | 淘宝 | taobao_spider_enhanced.py |
| advanced_anti_crawler.py | 淘宝（文档参考） | 无直接引用 |

---

## 七、已完成和未完成的改动

### 7.1 已完成
| 编号 | 内容 | 状态 |
|------|------|------|
| P0-1 | 删除 pinduoduo_api_spider.py 的 _enrich_details 方法 | ✅ 已完成 |
| P0-2 | 修复拼多多商品URL生成（使用 pdd.ddk.goods.promotion.url.generate） | ✅ 已完成 |
| P0-3 | 苏宁爬虫添加 sales_volume 和 shop_name 提取 | ✅ 已完成 |
| P1-1 | bare except → except Exception（43处，4个文件） | ⚠️ 用户未应用 |
| 慢慢买功能 | manmanbuy_spider.py + price_history_service.py + PriceHistoryExternal模型 + 建表 | ✅ 代码已写，推迟集成 |

### 7.2 P1-1 涉及文件（用户未应用修改）
| 文件 | 修改数 |
|------|--------|
| spiders/suning_spider_edge.py | 16处 |
| spiders/taobao_spider.py | 14处 |
| spiders/taobao_spider_edge.py | 7处 |
| spiders/taobao_spider_enhanced.py | 6处 |

**修改内容**: 所有 `except:` → `except Exception:`，防止吞掉 KeyboardInterrupt/SystemExit。

### 7.3 已决定跳过
| 编号 | 内容 | 原因 |
|------|------|------|
| P1-2 | 价格预测算法优化 | 等系统完善后 |
| P1-3 | except Exception 过于宽泛（269处） | 本地系统影响不大 |
| P1-4 | API 无认证/速率限制 | 本地系统无安全风险 |
| P1-5 | 无全局错误处理 | 不影响核心功能 |
| P1-6 | 前端 JS 内联 | 代码规范问题，功能正常 |

### 7.4 慢慢买历史价格功能（推迟集成）
- **已创建文件**: spiders/manmanbuy_spider.py, services/price_history_service.py
- **已修改文件**: models/orm_models.py（添加 PriceHistoryExternal 模型）, models/schema.sql（添加建表SQL）
- **数据库**: price_history_external 表用户已手动创建
- **推迟原因**: 等系统其他功能完善后再集成
- **详细记录**: docs/历史价格功能_改动记录.md

---

## 八、关键环境变量 (.env)

```env
# 数据库
DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=123456
DB_NAME=ecommerce_price_comparison

# Flask
SECRET_KEY=dev-change-me-in-production

# 爬虫引擎选择
SPIDER_PROFILE=lite          # lite/basic/edge/enhanced
JD_ENGINE=selenium           # selenium/drission
PDD_ENGINE=selenium          # selenium/api
SUNING_ENGINE=browser        # browser/http/static/requests

# 异步任务
USE_CELERY=0                 # 0=线程降级, 1=Celery
CELERY_BROKER_URL=redis://localhost:6379/0

# 拼多多API (PDD_ENGINE=api时需要)
PDD_API_CLIENT_ID=
PDD_API_CLIENT_SECRET=
PDD_API_PID=

# 浏览器配置
CRAWLER_HEADLESS=false
HEADLESS=false
```

---

## 九、用户环境信息

| 项 | 值 |
|---|---|
| 操作系统 | Windows |
| 数据库 | MySQL, root/123456, localhost:3306 |
| 数据库名 | ecommerce_price_comparison |
| 包管理 | pip (PowerShell) |
| 浏览器 | Edge |
| Python | 3.x |
| 时区 | Asia/Shanghai (UTC+8) |

---

## 十、常见问题备忘

1. **数据库连接失败**: 检查 .env 中 DB_HOST/DB_PORT/DB_USER/DB_PASSWORD/DB_NAME 是否正确
2. **爬虫启动失败**: 确保已安装对应浏览器驱动（Selenium 4.x 自动管理 EdgeDriver）
3. **Celery 不可用**: 系统默认 USE_CELERY=0，会自动降级为后台线程执行
4. **模板变量 nav_user**: 由 application/__init__.py 的上下文处理器注入，所有模板可用
5. **ECharts**: detail.html 和 crawler.html 通过 CDN 引入 ECharts 5.4.3
6. **price_history_external 表**: 需手动创建，schema.sql 和 init_db.py 中未包含
7. **P1-1 修改**: 4个文件的 bare except 修复代码已提供给用户，但用户尚未应用到本地
