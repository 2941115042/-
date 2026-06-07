# 智比购 · Flask 后端

Python 包与配置均在本目录 (`backend/`)。在**仓库根目录**运行：

- `python app.py` — 开发服务器（默认 Jinja SSR + API；设置 `EPC_SPA_MODE=1` 时仅 API + `web/static/dist`）
- `python -m flask` — 需先 `set FLASK_APP=app.py` 且 cwd 为根目录

Celery（可选）：

```bat
set PYTHONPATH=%CD%\backend
venv\Scripts\celery.exe -A celery_app worker -l info
```

环境变量见根目录 `.env.example`（`EPC_SPA_MODE`、`EPC_CORS_ORIGINS` 等）。
