"""Application configuration from environment variables."""
import os
from urllib.parse import quote_plus

from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def _database_uri() -> str:
    user = os.getenv("DB_USER", "root")
    password = os.getenv("DB_PASSWORD", "")
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "3306")
    name = os.getenv("DB_NAME", "ecommerce_price_comparison")
    return (
        f"mysql+pymysql://{quote_plus(user)}:{quote_plus(password)}"
        f"@{host}:{port}/{name}?charset=utf8mb4"
    )


class BaseConfig:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-change-me-in-production")
    JSON_SORT_KEYS = False
    #: 为 1 时不注册 Jinja 页面蓝图，仅 API + SPA 静态资源（/web/static/dist）
    SPA_MODE = os.getenv("EPC_SPA_MODE", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    # 设为 0/false/no 时首页不展示「分类导航」（商品仍可按分类 URL 访问）
    SHOW_CATEGORY_NAV = os.getenv("EPC_SHOW_CATEGORY_NAV", "1").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL") or _database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }
    CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
    CELERY_RESULT_BACKEND = os.getenv(
        "CELERY_RESULT_BACKEND",
        os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0"),
    )
    # 已废弃：详情页慢慢买改为用户点击「获取慢慢买数据」触发，不再读取此项
    AUTO_FETCH_MANMANBUY_ON_DETAIL = os.getenv(
        "EPC_AUTO_FETCH_MANMANBUY_ON_DETAIL", "0"
    ).strip().lower() in ("1", "true", "yes", "on")


class DevelopmentConfig(BaseConfig):
    DEBUG = True


class ProductionConfig(BaseConfig):
    DEBUG = False


def get_config(name: str | None = None):
    env = (name or os.getenv("FLASK_ENV", "development")).lower()
    if env == "production":
        return ProductionConfig
    return DevelopmentConfig

