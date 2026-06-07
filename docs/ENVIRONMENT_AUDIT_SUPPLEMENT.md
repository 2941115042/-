SIZE: 3762
========================================================================================
# 环境文档 — 最终审查补强（并入主文档时请删除本文件或保留作附录）

> 本文是对 `ENVIRONMENT_AUDIT_AND_RECOVERY.md` 的**增量补强**：驱动、MySQL 服务、Python 锁版本、冷启动验证、风险矩阵。  
> 若主文档已合并以下章节，可删除本文件。

---

## A. Python 版本：建议锁死在 3.11.x

- **生产 / 系统迁移后的恢复环境**：建议统一为 **Python 3.11.x**（例如整团队使用 3.11.8），与「3.10～3.12 均可」不矛盾——后者是**兼容带宽**，前者是**可复现结论**。
- **原因**：`requirements.txt` 大量使用 `>=`；**3.13 / 3.14** 上部分二进制依赖可能尚未就绪，迁移时最省心的做法是 **不要追新 Python，只追锁定的小版本**。

记录命令：

```powershell
python -V
```

写入你的 `pip_freeze_exact.txt` 同目录的 `PYTHON_VERSION.txt` 亦可。

---

## B. 升级后首次跑爬虫前：Selenium / WebDriver（高翻车）

系统或浏览器自动升级后，常见：

- `SessionNotCreatedException`
- `This version of ChromeDriver only supports Chrome version ...`

**推荐在已激活 venv 后执行：**

```powershell
pip uninstall chromedriver-binary chromedriver -y 2>$null
pip install --upgrade selenium webdriver-manager
```

**清理 webdriver-manager 缓存**（Windows，`USERPROFILE` 一般为 `C:\Users\你的用户名`）：

```powershell
Remove-Item -Recurse -Force "$env:USERPROFILE\.wdm" -ErrorAction SilentlyContinue
```

然后再运行 `spider_manager.py` 或后台采集任务。若使用 Edge 专链脚本，仍需按需安装 `msedge-selenium-tools` 并对齐 Edge 本机路径策略。

---

## C. MySQL：Windows 升级后服务未启动

现象示例：

- `(2003, "Can't connect to MySQL server on ...")`

**处理：**

```powershell
# 服务名以本机为准，常见为 MySQL80
net start MySQL80
```

或 `Win+R` → `services.msc` → 找到 MySQL → **启动**，**启动类型**设为 **自动**。

恢复流程中应在 `init_db.py` / `app.py` 之前验证：

```powershell
mysql -u root -p -e "SELECT VERSION();"
```

---

## D. 保险操作：冷启动验证（备份 ≠ 可恢复）

在正式升级 OS **之前**，强烈建议在**同一台机器**上做一次「假装重装」演练：

1. 新建空目录，例如：`D:\test_recovery\eco`
2. 拷贝：**备份代码**、**`.env`**（或脱敏副本）、**`mysqldump` 的 .sql**、**`pip_freeze_exact.txt`**
3. 严格按《恢复指南》在新目录解压代码、建 venv、`pip install -r pip_freeze_exact.txt`、建库、导 SQL
4. 执行：`python -c "from application import create_app; create_app()"` 与 `python app.py`，并任选**一次轻量爬虫**验证驱动

**目的**：证明文档无遗漏步骤、备份文件可用——这是「企业级迁移」里常见的 **dry-run**，成本远低于升级后才发现不可恢复。

---

## E. 风险矩阵（定性）

| 项目 | 在已备份代码 + DB + `.env` 且做过冷启动验证时 |
|------|-----------------------------------------------|
| 代码丢失 | 极低 |
| 业务数据丢失 | 低（取决 dump/还原是否成功） |
| 环境装依赖失败 | 低中（锁 3.11.x + freeze 可降低） |
| **爬虫 / Selenium** | **中**（浏览器与驱动漂移） |
| Web 完全起不来 | 低（多为 MySQL 服务、`.env`、Python 版本） |

---

## F. 主文档「常见错误表」建议追加行

| 现象 | 处理 |
|------|------|
| `SessionNotCreatedException` | 见上文 §B：升级 `selenium`/`webdriver-manager`，删 `.wdm` |
| `(2003) Can't connect to MySQL` | 见上文 §C：启动 MySQL 服务 |

将 §A～§F 合并进 `ENVIRONMENT_AUDIT_AND_RECOVERY.md` 对应节后，本补充文件可删除。


========