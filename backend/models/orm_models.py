"""SQLAlchemy models (Flask-SQLAlchemy)."""
from __future__ import annotations

import json

from sqlalchemy.dialects.mysql import LONGTEXT

from extensions import db


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    external_product_id = db.Column("product_id", db.String(100), nullable=False)
    platform = db.Column(db.String(50), nullable=False)
    title = db.Column(db.String(500), nullable=False)
    main_image = db.Column(db.String(500))
    shop_name = db.Column(db.String(200))
    product_url = db.Column(db.String(1000), nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.text("CURRENT_TIMESTAMP"))
    updated_at = db.Column(
        db.DateTime,
        server_default=db.text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
    )

    price_rows = db.relationship(
        "PriceHistory",
        backref="product",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )
    category_assignments = db.relationship(
        "ProductCategory",
        back_populates="product",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    def to_dict(self):
        return {
            "id": self.id,
            "product_id": self.external_product_id,
            "platform": self.platform,
            "title": self.title,
            "main_image": self.main_image,
            "shop_name": self.shop_name,
            "product_url": self.product_url,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class PriceHistory(db.Model):
    __tablename__ = "price_history"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    product_id = db.Column(
        db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    price = db.Column(db.Numeric(10, 2), nullable=False)
    original_price = db.Column(db.Numeric(10, 2))
    discount = db.Column(db.Numeric(10, 2))
    sales_volume = db.Column(db.String(100))
    good_rate = db.Column(db.String(50))
    record_date = db.Column(db.Date, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.text("CURRENT_TIMESTAMP"))

    __table_args__ = (
        db.UniqueConstraint("product_id", "record_date", name="uk_product_date"),
    )


class CookiePoolEntry(db.Model):
    __tablename__ = "cookie_pool"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    platform = db.Column(db.String(50), nullable=False)
    cookie_text = db.Column(db.Text, nullable=False)
    is_valid = db.Column(db.Boolean, default=True)
    last_used = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, server_default=db.text("CURRENT_TIMESTAMP"))


class ProxyPoolEntry(db.Model):
    __tablename__ = "proxy_pool"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    ip = db.Column(db.String(50), nullable=False)
    port = db.Column(db.Integer, nullable=False)
    protocol = db.Column(db.String(20), default="http")
    is_valid = db.Column(db.Boolean, default=True)
    success_count = db.Column(db.Integer, default=0)
    fail_count = db.Column(db.Integer, default=0)
    last_used = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, server_default=db.text("CURRENT_TIMESTAMP"))


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.text("CURRENT_TIMESTAMP"))

    subscriptions = db.relationship(
        "Subscription", backref="user", lazy="dynamic", cascade="all, delete-orphan"
    )


class Subscription(db.Model):
    __tablename__ = "subscriptions"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    keyword = db.Column(db.String(500), nullable=False)
    last_price = db.Column(db.Numeric(10, 2))
    last_notified_price = db.Column(db.Numeric(10, 2))
    last_direction = db.Column(db.String(16))
    last_check_at = db.Column(db.DateTime)
    target_price = db.Column(db.Numeric(10, 2), nullable=True)
    notify_on_target = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, server_default=db.text("CURRENT_TIMESTAMP"))

    __table_args__ = (
        db.UniqueConstraint("user_id", "product_id", name="uk_user_product_sub"),
    )

    product = db.relationship("Product", backref="subscriptions")


class BrowseHistory(db.Model):
    """登录用户商品浏览记录（用于热门排序与猜你喜欢）。"""

    __tablename__ = "browse_history"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    viewed_at = db.Column(db.DateTime, server_default=db.text("CURRENT_TIMESTAMP"))

    __table_args__ = (db.Index("idx_browse_user_time", "user_id", "viewed_at"),)


class Category(db.Model):
    """三级分类树（parent_id=0 为一级）。"""

    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    parent_id = db.Column(db.Integer, nullable=False, default=0, index=True)
    level = db.Column(db.SmallInteger, nullable=False)
    name = db.Column(db.String(50), nullable=False)
    # 上架域：fresh_produce / book / gaming 等，列表与自动分类统一用 category_domain_policy 消费
    listing_domain = db.Column(db.String(32))
    keywords = db.Column(db.Text)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, server_default=db.text("CURRENT_TIMESTAMP"))


class ProductCategory(db.Model):
    """商品与分类（通常为匹配到的三级类）。"""

    __tablename__ = "product_categories"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    product_id = db.Column(
        db.Integer, db.ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="CASCADE"), nullable=False, index=True
    )
    match_score = db.Column(db.Numeric(5, 2), nullable=False, default=1.0)
    created_at = db.Column(db.DateTime, server_default=db.text("CURRENT_TIMESTAMP"))

    __table_args__ = (db.UniqueConstraint("product_id", "category_id", name="uk_product_category"),)

    product = db.relationship("Product", back_populates="category_assignments")


class PriceHistoryExternal(db.Model):
    """外部来源的历史价格数据（如慢慢买），支持多平台"""
    __tablename__ = "price_history_external"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    # 关联商品ID（可以是京东/苏宁/拼多多等平台的商品ID）
    product_id = db.Column(db.String(100), nullable=False, index=True)
    # 商品来源平台（jingdong/suning/pinduoduo/taobao/tmall/douyin 等）
    platform = db.Column(db.String(50), nullable=False, default="jingdong", index=True)
    # 商品名称（原始搜索名称）
    product_name = db.Column(db.String(500))
    # 慢慢买上匹配到的商品名称（可能和原始名称不同）
    matched_name = db.Column(db.String(500))
    # 是否为推荐商品（慢慢买未找到精确匹配时使用推荐商品）
    is_recommended = db.Column(db.Boolean, default=False)
    # 推荐说明文字
    recommended_note = db.Column(db.Text)
    # 原始商品URL
    source_url = db.Column(db.String(1000))
    # 慢慢买商品详情页URL
    mmb_detail_url = db.Column(db.String(1000))
    # 价格
    price = db.Column(db.Numeric(10, 2), nullable=False)
    # 价格日期
    price_date = db.Column(db.Date, nullable=False, index=True)
    # 数据来源（manmanbuy等）
    data_source = db.Column(db.String(50), nullable=False, default="manmanbuy")
    # 原始数据JSON（存储完整的原始响应）
    raw_data_json = db.Column(db.Text)
    created_at = db.Column(db.DateTime, server_default=db.text("CURRENT_TIMESTAMP"))

    __table_args__ = (
        db.UniqueConstraint("product_id", "platform", "price_date", "data_source", name="uk_product_platform_date_source"),
    )

    def to_dict(self):
        return {
            "id": self.id,
            "product_id": self.product_id,
            "platform": self.platform,
            "product_name": self.product_name,
            "matched_name": self.matched_name,
            "is_recommended": self.is_recommended,
            "recommended_note": self.recommended_note,
            "source_url": self.source_url,
            "mmb_detail_url": self.mmb_detail_url,
            "price": float(self.price) if self.price else None,
            "price_date": self.price_date.isoformat() if self.price_date else None,
            "data_source": self.data_source,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class CrawlTask(db.Model):
    __tablename__ = "crawl_tasks"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    keyword = db.Column(db.String(500), nullable=False)
    platforms_json = db.Column(db.Text, nullable=False)
    max_pages = db.Column(db.Integer, nullable=False, default=2)
    status = db.Column(db.String(32), nullable=False, default="pending")
    error_message = db.Column(db.Text)
    result_summary_json = db.Column(db.Text().with_variant(LONGTEXT(), "mysql"))
    progress_json = db.Column(db.Text().with_variant(LONGTEXT(), "mysql"))
    celery_task_id = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, server_default=db.text("CURRENT_TIMESTAMP"))
    updated_at = db.Column(
        db.DateTime,
        server_default=db.text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
    )

    def platforms_list(self) -> list[str]:
        try:
            return json.loads(self.platforms_json or "[]")
        except json.JSONDecodeError:
            return []

    def set_platforms(self, platforms: list[str]) -> None:
        self.platforms_json = json.dumps(platforms, ensure_ascii=False)


def crawl_task_to_dict(t: CrawlTask) -> dict:
    summary = None
    if t.result_summary_json:
        try:
            summary = json.loads(t.result_summary_json)
        except json.JSONDecodeError:
            summary = t.result_summary_json
    progress = None
    if t.progress_json:
        try:
            progress = json.loads(t.progress_json)
        except json.JSONDecodeError:
            progress = t.progress_json
    return {
        "id": t.id,
        "keyword": t.keyword,
        "platforms": t.platforms_list(),
        "max_pages": t.max_pages,
        "status": t.status,
        "error_message": t.error_message,
        "result_summary": summary,
        "progress": progress,
        "celery_task_id": t.celery_task_id,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }

