"""生成演示数据（调用 backend/generate_test_data.py）。"""
from __future__ import annotations

import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).resolve().parent / "backend" / "generate_test_data.py"), run_name="__main__")
