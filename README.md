# 电商比价系统

> 基于Python、Selenium、Flask的多平台电商商品价格监控与比价系统

## 📋 项目简介

这是一个完整的电商比价系统，支持淘宝、京东、拼多多、苏宁四大电商平台的商品数据采集、价格历史记录和多平台比价功能。

### 主要功能

- **多平台数据采集**：支持淘宝、京东、拼多多、苏宁
- **智能反爬策略**：随机延迟、代理池、Cookie池、模拟鼠标操作
- **价格历史记录**：按日期存储商品价格，支持历史价格查询
- **价格趋势图表**：使用ECharts可视化展示价格走势
- **最低价高亮**：自动识别并突出展示历史最低价
- **Web查询界面**：美观的搜索、比价和详情页面
- **数据库存储**：使用MySQL存储所有商品和价格数据

## 🛠 技术栈

- **后端框架**：Flask
- **爬虫框架**：Selenium (用于动态页面)
- **数据库**：MySQL
- **数据可视化**：ECharts 5.x
- **其他依赖**：
  - `pymysql` - MySQL数据库连接
  - `python-dotenv` - 环境变量管理
  - `fake-useragent` - User-Agent随机生成
  - `DrissionPage`（可选，京东推荐；未安装时京东回退 Selenium）

## 与 project0124 的关系

在保留「单体 Flask 比价站 + 完整反爬工具链」这一画像的前提下，本项目已合并 **0124 中已验证的京东 DrissionPage 链路**与**苏宁静态 HTTP 兜底**，并在各蜘蛛上保留/增强 Enhanced、Edge 等能力。逐项对照见 **`docs/COMPARISON_PROJECT0124.md`**。

## 📁 项目结构

```
ecommerce_price_comparison/
├── app.py                      # Flask Web应用主入口
├── spider_manager.py           # 爬虫统一管理入口
├── init_db.py                  # 数据库初始化脚本
├── requirements.txt            # Python依赖包
├── .env.example                # 环境变量配置示例
├── models/                     # 数据库模型
│   ├── database.py            # 数据库操作封装
│   └── schema.sql             # 建表SQL
├── spiders/                    # 各平台爬虫
│   ├── __init__.py
│   ├── taobao_spider.py       # 淘宝爬虫
│   ├── jingdong_spider.py     # 京东爬虫
│   ├── pinduoduo_spider.py    # 拼多多爬虫
│   └── suning_spider.py       # 苏宁爬虫
├── utils/                      # 工具模块
│   └── anti_crawler.py        # 反爬策略工具
└── web/                        # Web相关文件
    ├── templates/             # HTML模板
    │   ├── index.html         # 首页
    │   ├── search.html        # 搜索结果页
    │   ├── detail.html        # 商品详情页
    │   └── compare.html       # 比价页
    └── static/
        └── css/style.css      # 样式文件
```

## 🚀 快速开始

### 1. 环境要求

- Python 3.8+
- MySQL 5.7+
- Chrome浏览器（Selenium会自动驱动）
- Git（可选）

### 2. 安装步骤

#### (1) 克隆或下载项目

```bash
cd /path/to/ecommerce_price_comparison
```

#### (2) 创建虚拟环境（推荐）

```bash
# Windows
python -m venv venv
venv\Scripts\activate

# Linux/Mac
python3 -m venv venv
source venv/bin/activate
```

#### (3) 安装Python依赖

```bash
pip install -r requirements.txt
```

#### (4) 配置环境变量

```bash
# 复制环境变量配置文件
cp .env.example .env
```

编辑 `.env` 文件，填入你的MySQL数据库信息：

```env
DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your_password_here
DB_NAME=ecommerce_price_comparison

REQUEST_DELAY_MIN=1
REQUEST_DELAY_MAX=8
HEADLESS=false
```

#### (5) 初始化数据库

首先确保MySQL服务已启动，然后运行：

```bash
python init_db.py
```

这将创建数据库和所有需要的表。

### 3. 运行项目

#### (1) 运行爬虫采集数据

在开始使用Web界面之前，需要先运行爬虫采集一些数据。

采集所有平台的商品：

```bash
python spider_manager.py --keyword "iPhone 15" --pages 2
```

只采集特定平台：

```bash
python spider_manager.py --keyword "iPhone 15" --platform taobao
```

#### (2) 启动Web应用

```bash
python app.py
```

然后在浏览器打开：http://localhost:5000

## 📖 使用说明

### 爬虫使用

**命令行参数**：

```bash
python spider_manager.py [选项]

选项：
  --keyword TEXT    搜索关键词 (默认: "iPhone 15")
  --platform TEXT   指定平台 (taobao/jingdong/pinduoduo/suning/all，默认: all)
  --pages INTEGER   每个平台最大页数 (默认: 2)
```

**示例**：

```bash
# 采集所有平台的 iPhone 15 商品
python spider_manager.py --keyword "iPhone 15"

# 只采集京东和淘宝
python spider_manager.py --keyword "MacBook" --platform taobao --platform jingdong

# 采集更多页面
python spider_manager.py --keyword "AirPods" --pages 5
```

### Web界面使用

1. **首页搜索**：在首页输入关键词搜索商品
2. **平台筛选**：可以选择只在特定平台搜索
3. **查看详情**：点击商品卡片查看详情和价格历史
4. **多平台比价**：点击"平台比价"查看各平台价格对比

## 🔧 核心功能详解

### 反爬策略

**1. 随机延迟**
```python
# 在 anti_crawler.py 中配置
REQUEST_DELAY_MIN=1  # 最小延迟1秒
REQUEST_DELAY_MAX=8  # 最大延迟8秒
```

**2. 随机User-Agent**
- 使用 `fake-useragent` 自动生成随机浏览器标识

**3. 模拟鼠标操作**
```python
# 随机鼠标移动
anti_crawler.random_mouse_movement(driver)

# 随机滚动页面
anti_crawler.random_scroll(driver)
```

**4. 代理池**（可选）
- 支持代理IP池，避免单一IP被封
- 在 `models/proxy_pool` 表中配置代理

**5. Cookie池**（可选）
- 支持多个Cookie轮换
- 在 `models/cookie_pool` 表中配置

### 淘宝反爬特殊处理（已完整实现）

由于淘宝反爬最严格，本系统已完整实现以下功能：

#### 1. Sign签名算法（Python完整实现）

淘宝H5接口使用sign参数验证请求合法性，签名算法如下：

```python
from utils.taobao_sign import TaobaoSignGenerator

# 创建签名生成器
generator = TaobaoSignGenerator()

# 从Cookie中提取Token
generator.set_token_from_cookie(cookie_string)

# 或直接设置Token
generator.set_token("your_m_h5_tk_token")

# 生成签名
params = {"keyword": "iPhone 15", "pageNo": "1"}
sign, timestamp = generator.generate_sign(params)
```

**签名算法原理**：
- 公式：`sign = MD5(token + "&" + timestamp + "&" + appKey + "&" + data)`
- token: 从Cookie的`_m_h5_tk`中提取
- timestamp: 毫秒级时间戳
- appKey: 固定值 `12574478`
- data: 请求参数拼接字符串

#### 2. WOFF字体解析（Python完整实现）

淘宝使用自定义字体混淆价格数字，解析方法：

```python
from utils.woff_parser import WOFFParser, TaobaoFontAntiCrawler

# 方法1：从URL解析字体
parser = WOFFParser()
parser.parse_from_url("https://xxx.woff")

# 方法2：从base64解析
parser.parse_from_base64("base64编码的字体数据")

# 方法3：自动从HTML提取
anti_crawler = TaobaoFontAntiCrawler()
parser = anti_crawler.get_parser_for_page(html_content)

# 解码价格
price = parser.decode_price("¥\ue605\ue609\ue609")
```

**字体解析原理**：
1. 从页面CSS中提取字体URL或base64数据
2. 使用fonttools解析WOFF字体文件
3. 提取每个字形的轮廓信息
4. 通过OCR或轮廓比对识别真实数字
5. 建立字符编码与真实数字的映射表

#### 3. 增强版爬虫使用

```python
from spiders.taobao_spider_enhanced import TaobaoSpiderEnhanced

# 创建增强版爬虫（已集成Sign和字体解析）
spider = TaobaoSpiderEnhanced()
spider.start()

# 搜索商品（自动处理签名和字体）
products = spider.search_products("iPhone 15")

spider.close()
```

#### 4. 其他反爬功能

- **动态渲染处理**：使用Selenium完整加载页面
- **登录检测**：遇到登录页时会暂停等待手动登录
- **智能重试**：请求失败自动重试

> ✅ 注意：Sign加密和字体解析已完整实现Python版本，可直接用于毕业设计答辩演示。

### 价格历史记录

系统会自动记录每天的商品价格：

- 首次采集：创建商品记录 + 价格记录
- 重复采集：更新价格记录（相同日期则覆盖）
- 趋势查询：查询某商品的所有历史价格

## 📊 数据库表结构

### products（商品表）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | INT | 主键 |
| product_id | VARCHAR(100) | 平台商品ID |
| platform | VARCHAR(50) | 平台标识 |
| title | VARCHAR(500) | 商品标题 |
| main_image | VARCHAR(500) | 主图URL |
| shop_name | VARCHAR(200) | 店铺名 |
| product_url | VARCHAR(1000) | 商品链接 |
| created_at | TIMESTAMP | 创建时间 |
| updated_at | TIMESTAMP | 更新时间 |

### price_history（价格历史表）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | BIGINT | 主键 |
| product_id | INT | 关联商品ID |
| price | DECIMAL(10,2) | 现价 |
| original_price | DECIMAL(10,2) | 原价 |
| discount | DECIMAL(10,2) | 优惠 |
| sales_volume | VARCHAR(100) | 销量 |
| good_rate | VARCHAR(50) | 好评率 |
| record_date | DATE | 记录日期 |

## 💡 毕业设计答辩要点

### 项目创新点

1. **多平台统一架构**：一个系统支持四大电商平台，架构统一易扩展
2. **反爬策略综合应用**：随机延迟、模拟操作、代理池/Cookie池等多重策略
3. **价格历史可视化**：ECharts图表直观展示价格走势
4. **智能最低价识别**：自动高亮历史最低价，辅助购买决策

### 技术难点与解决方案

**难点1：淘宝反爬**
- 问题：动态渲染、字体反爬、sign加密
- 方案：Selenium模拟真实浏览器，预留字体映射和sign生成接口

**难点2：平台页面结构差异**
- 问题：各平台页面结构、CSS选择器完全不同
- 方案：独立的Spider类，统一接口，平台分离实现

**难点3：数据量与性能**
- 问题：多页面采集耗时，数据库查询优化
- 方案：异步架构预留，数据库索引优化，日期分区

### 扩展方向

1. **价格提醒功能**：价格低于预期时发送邮件/短信通知
2. **数据分析**：价格走势预测，历史最低价周期分析
3. **移动端适配**：微信小程序或App版本
4. **更多平台**：扩展至当当、唯品会、考拉等平台
5. **数据导出**：支持Excel/PDF格式导出比价报告

## 🐛 常见问题

### Q: 爬虫运行时提示ChromeDriver错误？

A: 这是Selenium自动管理ChromeDriver，首次运行会自动下载。如果失败，可以：
1. 手动下载对应Chrome版本的ChromeDriver
2. 或使用较新版本的 `webdriver-manager` 包

### Q: 淘宝需要登录怎么办？

A: 代码中已添加检测，当需要登录时：
1. 在弹出的浏览器中手动登录淘宝
2. 登录成功后，爬虫会自动继续运行

### Q: 数据库连接失败？

A: 请检查：
1. MySQL服务是否已启动
2. .env文件中的数据库配置是否正确
3. 用户是否有相应数据库权限

### Q: 采集的数据太少？

A: 可以：
1. 增加 `--pages` 参数值，采集更多页面
2. 运行多次不同关键词的搜索
3. 手动添加商品URL进行采集

## Vue 3 + Vite 前端（智比购 SPA）

| 路径 | 说明 |
|------|------|
| `backend/` | Flask 应用（原单体中的 Python 代码已迁入此目录） |
| `frontend/` | Vue 3 + Vite + Pinia + Element Plus |
| `app.py`（根目录） | 启动入口：自动把 `backend/` 加入 `sys.path` |

开发联调：`python app.py` 与 `cd frontend && npm run dev` 同时运行；生产可先 `npm run build`，再设置 `EPC_SPA_MODE=1` 由 Flask 托管 `web/static/dist`。

## 📄 许可证

本项目仅供学习交流使用，请勿用于商业用途。

## 👨‍💻 作者

电商比价系统 - 毕业设计项目

## 📞 联系方式

如有问题，欢迎交流！

---

**祝毕设顺利！** 🎓

> 2026年6月7日：正式纳入 Git 版本管理。

