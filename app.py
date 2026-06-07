"""Flask 应用入口（仓库根目录执行 python app.py）。"""
from __future__ import annotations

import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.join(_ROOT, "backend")
for _p in (_BACKEND, _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from application import create_app

app = create_app()

if __name__ == "__main__":
    _ur = os.environ.get("FLASK_USE_RELOADER", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    app.run(host="0.0.0.0", port=5000, debug=True, use_reloader=_ur)
