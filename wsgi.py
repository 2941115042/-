"""生产入口，例如 ``gunicorn -w 4 -b 0.0.0.0:5000 wsgi:app``（在仓库根目录执行）。"""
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
