"""兼容入口：实际脚本在 backend/init_db.py。"""
from __future__ import annotations

import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parent / "backend" / "init_db.py"), run_name="__main__")
