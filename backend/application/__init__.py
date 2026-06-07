"""Flask application factory."""
from __future__ import annotations

import logging
import os
from decimal import Decimal

from flask import Flask, abort, send_from_directory
from flask.json.provider import DefaultJSONProvider

from config import get_config
from extensions import db, migrate


class EPCJSONProvider(DefaultJSONProvider):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        from datetime import date, datetime

        if isinstance(obj, (date, datetime)):
            return obj.isoformat()
        return super().default(obj)


def create_app(config_name: str | None = None) -> Flask:
    basedir = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))
    app = Flask(
        __name__,
        template_folder=os.path.join(basedir, "web", "templates"),
        static_folder=os.path.join(basedir, "web", "static"),
    )
    app.config.from_object(get_config(config_name))
    app.json = EPCJSONProvider(app)

    db.init_app(app)
    migrate.init_app(app, db)

    from models import orm_models  # noqa: F401

    _configure_cors(app)

    from application.routes.api import api_bp

    app.register_blueprint(api_bp, url_prefix="/api/v1")

    from application.routes.admin import admin_bp
    app.register_blueprint(admin_bp, url_prefix="/api/v1/admin")

    spa = app.config.get("SPA_MODE", False)
    if not spa:
        from application.routes.auth import auth_bp
        from application.routes.web import web_bp

        app.register_blueprint(auth_bp)
        app.register_blueprint(web_bp)

        @app.template_filter("fnum")
        def template_fnum(value):
            if value is None:
                return 0.0
            try:
                return float(value)
            except (TypeError, ValueError):
                return 0.0

        @app.context_processor
        def inject_nav_user():
            from services.auth_service import current_user
            from services.subscription_service import count_subscription_price_alerts

            u = current_user()
            alert_n = 0
            alert_disp = ""
            if u is not None:
                try:
                    alert_n = count_subscription_price_alerts(u.id)
                except Exception:
                    alert_n = 0
                alert_disp = "99+" if alert_n > 99 else (str(alert_n) if alert_n else "")

            return {
                "nav_user": u,
                "subscription_alerts_count": alert_n,
                "subscription_alerts_display": alert_disp,
            }
    else:
        dist = os.path.join(basedir, "web", "static", "dist")

        @app.get("/", defaults={"subpath": ""})
        @app.get("/<path:subpath>")
        def spa_fallback(subpath: str = ""):
            if subpath.startswith("api/"):
                abort(404)
            if subpath:
                fp = os.path.join(dist, subpath)
                if os.path.isfile(fp):
                    return send_from_directory(dist, subpath)
            ix = os.path.join(dist, "index.html")
            if os.path.isfile(ix):
                return send_from_directory(dist, "index.html")
            abort(
                503,
                description="前端未构建：在 frontend 目录执行 npm run build，输出到 web/static/dist",
            )

    _configure_logging(app)
    return app


def _configure_cors(app: Flask) -> None:
    raw = os.getenv(
        "EPC_CORS_ORIGINS",
        "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:5000,http://localhost:5000",
    ).strip()
    if not raw:
        return
    try:
        from flask_cors import CORS
    except ImportError:
        logging.getLogger(__name__).warning("flask-cors 未安装，已跳过 CORS（pip install flask-cors）")
        return
    origins = [o.strip() for o in raw.split(",") if o.strip()]
    CORS(
        app,
        supports_credentials=True,
        resources={r"/api/v1/*": {"origins": origins}},
    )


def _configure_logging(app: Flask) -> None:
    level = logging.DEBUG if app.debug else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
