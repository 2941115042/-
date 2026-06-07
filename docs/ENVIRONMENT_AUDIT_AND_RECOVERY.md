SIZE: 14462
========================================================================================
# 电商比价系统（ecommerce_price_comparison）— 环境审计 · 备份 · 恢复 · 版本锁定

> 文档用途：系统升级前备份、重装后恢复、团队协作统一环境。  
> 项目路径示例：`D:\project_new_demo\ecommerce_price_comparison`（请替换为你本机实际路径）。

---

## 第一部分：软件工程环境审计报告

### 1. 项目基础信息

| 项 | 说明 |
|----|------|
| **项目名称** | ecommerce_price_comparison（电商比价 / 智比购 Web） |
| **主要语言** | **Python 3**（应用与爬虫）、**HTML / CSS / Jinja2**（服务端模板）、**JavaScript**（浏览器端图表与爬虫中心 AJAX）、**SQL**（MySQL 脚本与查询） |
| **核心目录** | `application/`：Flask 应用工厂、`routes`（web / api / auth）；`models/`：`database.py`（兼容门面）、`orm_models.py`（SQLAlchemy）、`schema.sql`；`spiders/`：各平台爬虫；`utils/`：反爬、字体、签名等；`services/`：采集队列、订阅、预测等；`tasks/`、`celery_app.py`：可选异步；`web/templates`、`web/static`：前端资源；根目录 `app.py`、`wsgi.py`、`init_db.py`、`spider_manager.py` |

### 2. 运行环境依赖（详细）

#### 2.1 运行时版本

| 组件 | 建议 | 说明 |
|------|------|------|
| **Python** | **3.10～3.12（推荐）**；当前仓库可在 **3.14** 上跑通导入（以本机实测为准） | 使用了 `list[str]`、`str \| None` 等 **3.9+** 类型注解；未声明 `python_requires` |
| **MySQL** | **8.0+ 强烈推荐** | `models/database.py` 中 `search_products` 使用 **`ROW_NUMBER() OVER (...)`**，**低于 8.0 会 SQL 报错** |
| **Node.js** | **非必需** | 无 `package.json`，前端为 CDN ECharts，无前端构建链 |
| **Redis** | **可选** | 仅当 `USE_CELERY=1` 且运行 Celery worker 时需要 |

#### 2.2 Python 依赖库（requirements.txt 声明，版本为下界）

以下为 `requirements.txt` 中列出的包（格式为 `包>=版本`）：

- `scrapy>=2.11.0`
- `selenium>=4.18.0`
- `requests>=2.31.0`
- `beautifulsoup4>=4.12.0`
- `pymysql>=1.1.0`
- `flask>=3.0.0`
- `flask-sqlalchemy>=3.1.0`
- `flask-migrate>=4.0.0`
- `sqlalchemy>=2.0.0`
- `celery[redis]>=5.4.0`
- `redis>=5.0.0`
- `lxml>=5.1.0`
- `pillow>=10.2.0`
- `fake-useragent>=1.4.0`
- `selenium-wire>=5.1.0`
- `webdriver-manager>=4.0.0`
- `python-dotenv>=1.0.0`
- `fonttools>=4.47.0`
- `numpy>=1.26.0`
- `pynput>=1.7.6`
- `pycryptodome>=3.19.0`

**未被 requirements.txt 固定、但代码路径可能用到的包（需按需安装）：**

- 部分脚本引用 **`msedge-selenium-tools`**（如 `taobao_spider_edge.py`、`utils/edge_anti_crawler.py`、`jd_anti_crawler.py` 等），遗漏安装会导致对应爬虫分支导入失败。命令示例：
  ```bash
  pip install msedge-selenium-tools
  ```

#### 2.3 系统级 / 本机组件

| 类型 | 是否依赖 | 说明 |
|------|----------|------|
| **Chrome / Edge 浏览器** | **爬虫强相关** | Selenium / 可选 Edge 工具链；`webdriver-manager` 可拉取 ChromeDriver；Edge 路径依赖本机安装 |
| **ChromeDriver / EdgeDriver** | 间接 | 多数路径由 `webdriver-manager` 或系统浏览器约定；**浏览器大版本升级后驱动可能需更新** |
| **Docker / WSL / GPU** | **不强制** | 无项目内 Dockerfile；GPU 不要求 |
| **Windows 控制台编码** | 注意 | `init_db.py` 已避免 emoji 输出；若自行改回 Unicode 符号，在 **GBK** 终端可能 `UnicodeEncodeError` |

### 3. 本地环境配置

#### 3.1 环境变量（.env，由 `python-dotenv` 加载）

| 变量 | 用途 |
|------|------|
| `DB_HOST` | MySQL 主机，默认 `localhost` |
| `DB_PORT` | 端口，默认 `3306` |
| `DB_USER` | 用户名 |
| `DB_PASSWORD` | 密码 |
| `DB_NAME` | 数据库名，默认 `ecommerce_price_comparison` |
| `DATABASE_URL` | **可选**；若设置则 **优先于** 上述 `DB_*` 拼接 URI（`mysql+pymysql://...`） |
| `SECRET_KEY` | Flask Session / 安全用；**生产必须改为随机长串** |
| `FLASK_ENV` | `development` / `production`（影响 `config.get_config`） |
| `USE_CELERY` | `1` 时用 Celery；否则爬虫任务用后台线程 |
| `CELERY_BROKER_URL` | Redis broker |
| `CELERY_RESULT_BACKEND` | Celery 结果后端 |
| `REQUEST_DELAY_MIN` / `REQUEST_DELAY_MAX` | 爬虫请求间隔（`utils/anti_crawler.py` 等） |
| `PROXY_POOL_URL` | 可选代理服务 |
| `HEADLESS` | Selenium 是否无头 |

**加载行为：** `config.py`、`init_db.py`（指向项目根 `.env`）等会 `load_dotenv()`；**请在项目根目录维护 `.env`**，且勿提交到公共仓库。

#### 3.2 硬编码路径

- 仓库 **根路径**不固定；若在脚本中写死 `D:\...`，换机即失效。  
- 爬虫相关：**未见强制 `D:\` 盘符**；个别增强脚本若手写 Edge 路径需自检。  
- **`init_db.py`**：已通过 `Path(__file__).parent / ".env"` 固定从项目根读配置。

#### 3.3 端口与服务

| 服务 | 默认端口 | 说明 |
|------|----------|------|
| Flask 开发服务器 | **5000** | `app.py`：`host=0.0.0.0`，端口 5000 |
| MySQL | **3306** | 可改 |
| Redis | **6379** | 仅 Celery 模式 |

### 4. 外部依赖

| 类别 | 说明 |
|------|------|
| **数据库** | **MySQL**，连接串由 `DB_*` 或 `DATABASE_URL` 提供；本地或远程均可 |
| **第三方 API** | **无强制商业 API**；爬虫直连各电商站点（受站点 ToS / 反爬限制） |
| **CDN** | 模板引用 **jsDelivr** 加载 **ECharts**；离线内网需改模板或本地化静态文件 |
| **文件存储** | 业务数据在 **MySQL**；无对象存储依赖；Cookie/字体映射若存在则在项目或用户目录（视爬虫实现） |

### 5. 启动方式（从 0 开始）

#### 5.1 准备

1. 安装 **Python 3.10+**、**MySQL 8.0+**。
2. 克隆或复制项目到本机目录，例如：  
   `D:\project_new_demo\ecommerce_price_comparison`

#### 5.2 命令（Windows PowerShell 示例）

```powershell
cd D:\project_new_demo\ecommerce_price_comparison

# 建议虚拟环境
python -m venv venv
.\venv\Scripts\Activate.ps1

pip install -r requirements.txt
# 若使用 Edge 相关爬虫分支：
# pip install msedge-selenium-tools

# 配置环境变量
copy .env.example .env
# 编辑 .env：DB_PASSWORD 等

# 初始化数据库表
python init_db.py

# （可选）测试数据
python generate_test_data.py

# （可选）命令行采集
python spider_manager.py --keyword "iPhone 15"

# 启动 Web
python app.py
```

浏览器访问：`http://127.0.0.1:5000`

#### 5.3 可选：Celery

```powershell
# .env: USE_CELERY=1，并启动 Redis 后
celery -A celery_app.celery_app worker -l info
```

#### 5.4 生产入口（示例）

```text
gunicorn -w 4 -b 0.0.0.0:5000 wsgi:app
```
（需自行 `pip install gunicorn`，Linux 常见。）

### 6. 风险点分析（重点）

| 风险 | 说明 |
|------|------|
| **MySQL 大版本 / 模式变更** | `ROW_NUMBER` 需 **8.0+**；升级 5.x → 8.x 一般要导数据 + 验证 SQL |
| **Python 大版本升级** | 虚拟环境需 **重建**；`pip install -r` 重新安装；部分扩展包对 3.13/3.14 轮可能存在滞后 |
| **Chrome/Edge 自动升级** | 与 **Selenium Driver** 不匹配会导致启动失败；可升级 `selenium`、`webdriver-manager` 或手工对齐驱动 |
| **仅使用 `>=` 的 requirements** | 未来 `pip install` 可能解析到**更新主版本**，引入不兼容；见下文「版本锁定」 |
| **`.env` 丢失** | 数据库、SECRET_KEY、Redis URL 丢失会导致无法启动或安全事故 |
| **未备份的业务库** | 商品与价格历史在 MySQL；重装系统不写盘则 **数据不可恢复** |
| **Redis/Celery 未备份** | 一般仅队列缓存；业务仍以 MySQL 为准 |

---

## 第二部分：系统升级前 — 备份方案

### 1. 必须备份的内容（分类）

| 分类 | 内容 |
|------|------|
| **A. 项目代码** | 整个仓库（含 `application/`、`spiders/`、`web/` 等），**不含**大可重建目录时可排除 `venv/`、`__pycache__/` |
| **B. 配置文件** | 项目根 **`.env`**（**敏感**）、`.env.local`（如有）、`config.py` 若本地修改过 |
| **C. 环境变量** | `.env` 全文；或导出为 `env_backup.txt`（**加密保存**） |
| **D. 数据库** | MySQL 库 `ecommerce_price_comparison`（或你自定义的 `DB_NAME`）全库逻辑备份 |
| **E. 依赖环境** | **锁定文件**：`pip freeze` 输出；虚拟环境路径记录（供参考） |

### 2. 每项操作方法（命令 + 建议路径）

假设备份根目录：`D:\backup\eco_YYYYMMDD\`

```powershell
$BK = "D:\backup\eco_20260501"
New-Item -ItemType Directory -Force -Path $BK
```

#### A. 项目代码

```powershell
# 若无 Git：直接复制项目文件夹
robocopy D:\project_new_demo\ecommerce_price_comparison $BK\code /MIR /XD venv __pycache__ .git

# 若有 Git：同时保留提交历史
cd D:\project_new_demo\ecommerce_price_comparison
git bundle create $BK\repo.bundle --all
```

#### B+C. 配置与环境变量

```powershell
Copy-Item D:\project_new_demo\ecommerce_price_comparison\.env $BK\.env.secret.txt
# 不要将含密码文件上传到云端公开仓库
```

#### D. 数据库（MySQL）

```powershell
# 替换密码与用户；库名与 .env 中 DB_NAME 一致
mysqldump -u root -p --single-transaction --routines --triggers ^
  ecommerce_price_comparison > $BK\ecommerce_price_comparison.sql
```

#### E. 依赖锁定

```powershell
cd D:\project_new_demo\ecommerce_price_comparison
.\venv\Scripts\python.exe -m pip freeze > $BK\pip_freeze_exact.txt
Copy-Item requirements.txt $BK\requirements_from_repo.txt
```

### 3. 最小备份方案（时间紧）

仅需 3 样东西：

1. **`.env`** 复制到 U 盘或加密目录。  
2. **`mysqldump` 一个 SQL 文件**。  
3. **最新代码**：`git push` 或 Zip 项目目录（跳过 `venv`）。

### 4. 完整备份方案（最安全）

在「最小」基础上增加：

- `pip freeze` 完整输出  
- `git bundle` 或完整仓库镜像  
- 备份 **Redis dump**（若用 Celery 且队列中任务不能丢 — 多数场景可忽略）  
- 截屏或文档记录：**Python 精确版本**（`python -V`）、**MySQL 版本**（`SELECT VERSION();`）

### 5. 备份 Checklist（逐条执行）

- [ ] 确认 `DB_NAME` 与 mysqldump 库名一致  
- [ ] 执行 `mysqldump`，检查生成 SQL 文件大小 > 0  
- [ ] 复制 `.env` 到备份介质（加密）  
- [ ] `pip freeze > pip_freeze_exact.txt`  
- [ ] 复制 / 打包源代码（排除 `venv`）或 `git bundle`  
- [ ] 记录 Python / MySQL 版本号  
- [ ] 验证备份介质可读（抽查解压 / `head` SQL 文件）  

---

## 第三部分：系统升级后 — 环境恢复指南（新系统 + 已有项目文件）

以下假设项目已解压到：`D:\project_new_demo\ecommerce_price_comparison`，且已恢复 `.env` 与 `*.sql`。

### 1. 安装运行时

- 安装 **Python 3.10–3.12（推荐）**：从 [python.org](https://www.python.org/downloads/) 安装，勾选 **Add to PATH**。  
- 安装 **MySQL 8.0+**，启动服务，记住 **root 密码**。

验证：

```powershell
python -V
mysql --version
```

### 2. 创建虚拟环境并安装依赖

```powershell
cd D:\project_new_demo\ecommerce_price_comparison
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install --upgrade pip

# 推荐：用备份的冻结文件完全一致还原（若有）
pip install -r D:\backup\eco_xxx\pip_freeze_exact.txt

# 若无冻结文件，则用仓库声明
pip install -r requirements.txt

# Edge 分支需要时
pip install msedge-selenium-tools
```

### 3. 配置环境变量

```powershell
Copy-Item D:\backup\eco_xxx\.env.secret.txt .\.env
# 若 MySQL 主机/端口变化，编辑 .env
```

### 4. 恢复数据库

```powershell
mysql -u root -p -e "CREATE DATABASE IF NOT EXISTS ecommerce_price_comparison CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
mysql -u root -p ecommerce_price_comparison < D:\backup\eco_xxx\ecommerce_price_comparison.sql
```

若无 SQL 备份，可重新：

```powershell
python init_db.py
```

### 5. 启动项目

```powershell
cd D:\project_new_demo\ecommerce_price_comparison
.\venv\Scripts\Activate.ps1
python app.py
```

### 6. 常见错误与处理

| 现象 | 处理 |
|------|------|
| `(1045) Access denied` | 检查 `.env` 中 `DB_USER` / `DB_PASSWORD`；MySQL 用户授权 `localhost` |
| `Unknown database` | 先 `CREATE DATABASE` 再导入或运行 `init_db.py` |
| `ROW_NUMBER` / 语法错误 | MySQL 升级至 **8.0+** 或改写 SQL |
| Selenium / Session 崩溃 | 升级浏览器或重装 `webdriver-manager` 驱动缓存 |
| `ModuleNotFoundError: msedge...` | `pip install msedge-selenium-tools` 或改用不依赖 Edge 的爬虫脚本 |
| 端口 5000 占用 | 改 `app.py` 端口或结束占用进程 |

---

## 第四部分：环境快照与版本锁定（长期保存）

### 1. 依赖版本锁定方案

**现状：** `requirements.txt` 大量使用 **`>=`**，可复现性**弱**。

**推荐做法：**

```powershell
.\venv\Scripts\Activate.ps1
pip freeze > requirements.lock.txt
```

- **提交到私有仓库或备份介质**：`requirements.lock.txt`  
- **生产/重装**：`pip install -r requirements.lock.txt`  
- **定期**（发版前、升级前）刷新 lock 文件。

可选：**pip-tools**

```powershell
pip install pip-tools
# 手写 requirements.in（高层依赖），生成锁定文件
pip-compile requirements.in -o requirements.lock.txt
```

### 2. 校验与一致性

- **校验 lock 是否装全**：在新 venv 执行  
  `pip install -r requirements.lock.txt` 后  
  `pip check`  
- **对比**：`pip freeze` 与 `requirements.lock.txt` 应用 `diff`（人力或 CI）。

### 3. 避免「在我电脑能跑」

建议团队约定：

1. **锁定文件** `requirements.lock.txt` 为单一事实来源（或 `pip compile` 输出）。  
2. **文档化** Python 小版本（如 3.11.8）与 MySQL 8.0.x。  
3. **CI**（可选）：`python -m compileall`、导入 `create_app`、跑简单测试。  
4. **`.env.example` 无密钥**；真密钥仅本地 `.env`。

### 4. 与本项目相关的快速命令备忘

```powershell
python -V
pip freeze > requirements.lock.txt
mysqldump -u root -p ecommerce_price_comparison > backup.sql
python init_db.py
python -c "from application import create_app; create_app()"
```

---

**文档结束。** 请将 `.env` 与数据库备份保存在**安全离线或加密存储**中。


========