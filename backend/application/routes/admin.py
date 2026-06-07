"""
Admin routes for management backend.
"""
from __future__ import annotations

import logging
from functools import wraps
from typing import Any, Dict

from flask import Blueprint, jsonify, request

from sqlalchemy import text

from services.auth_service import current_user
from extensions import db as sa_db
from models.database import db
from models.orm_models import Category

logger = logging.getLogger(__name__)

admin_bp = Blueprint("admin", __name__)


def api_login_required(view):
    """API login guard: return JSON 401 instead of 302 redirect."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            return jsonify({"error": "unauthorized", "message": "请先登录"}), 401
        return view(*args, **kwargs)

    return wrapped


@admin_bp.route("/products", methods=["GET"])
@api_login_required
def admin_list_products():
    """
    管理端商品列表
    
    Query参数:
    - keyword: 关键词搜索
    - platform: 平台筛选 (taobao/jingdong/pinduoduo/suning)
    - category_id: 分类ID筛选
    - has_price: 是否有价格 (true/false)
    - sort_field: 排序字段 (created_at/price/title)
    - sort_order: 排序方向 (asc/desc)
    - page: 页码 (默认1)
    - page_size: 每页条数 (默认20, 最大100)
    """
    try:
        keyword = request.args.get("keyword", "").strip() or None
        platform = request.args.get("platform", "").strip() or None
        category_id = request.args.get("category_id", type=int)
        has_price_str = request.args.get("has_price", "").lower()
        has_price = None
        if has_price_str == "true":
            has_price = True
        elif has_price_str == "false":
            has_price = False
        
        sort_field = request.args.get("sort_field", "created_at").strip()
        sort_order = request.args.get("sort_order", "desc").strip()
        page = max(1, request.args.get("page", 1, type=int))
        page_size = min(100, max(1, request.args.get("page_size", 20, type=int)))
        
        items, total = db.admin_list_products(
            keyword=keyword,
            platform=platform,
            category_id=category_id,
            has_price=has_price,
            sort_field=sort_field,
            sort_order=sort_order,
            page=page,
            page_size=page_size,
        )
        
        return jsonify({
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
        })
    except Exception as exc:
        logger.exception("admin_list_products failed: %s", exc)
        return jsonify({"error": "查询失败", "message": str(exc)}), 500


@admin_bp.route("/products/<int:product_id>", methods=["GET"])
@api_login_required
def admin_get_product(product_id: int):
    """获取商品详情"""
    try:
        product = db.admin_get_product_detail(product_id)
        if not product:
            return jsonify({"error": "商品不存在"}), 404
        return jsonify(product)
    except Exception as exc:
        logger.exception("admin_get_product failed: %s", exc)
        return jsonify({"error": "查询失败", "message": str(exc)}), 500


@admin_bp.route("/products/<int:product_id>", methods=["DELETE"])
@api_login_required
def admin_delete_product(product_id: int):
    """删除商品"""
    try:
        success = db.admin_delete_product(product_id)
        if success:
            return jsonify({"message": "删除成功"})
        return jsonify({"error": "商品不存在或删除失败"}), 404
    except Exception as exc:
        logger.exception("admin_delete_product failed: %s", exc)
        return jsonify({"error": "删除失败", "message": str(exc)}), 500


@admin_bp.route("/products/<int:product_id>/category", methods=["PATCH"])
@api_login_required
def admin_update_product_category(product_id: int):
    """
    修改商品分类
    
    Body: {"category_id": 123} 或 {"category_id": null} 取消分类
    """
    try:
        data = request.get_json() or {}
        category_id = data.get("category_id")
        
        # 验证商品是否存在
        product = db.admin_get_product_detail(product_id)
        if not product:
            return jsonify({"error": "商品不存在"}), 404
        
        # 如果指定了分类ID，验证分类是否存在
        if category_id is not None:
            cat = sa_db.session.get(Category, category_id)
            if not cat:
                return jsonify({"error": "分类不存在"}), 400
        
        success = db.admin_update_product_category(product_id, category_id)
        if success:
            return jsonify({"message": "分类更新成功"})
        return jsonify({"error": "更新失败"}), 500
    except Exception as exc:
        logger.exception("admin_update_product_category failed: %s", exc)
        return jsonify({"error": "更新失败", "message": str(exc)}), 500


@admin_bp.route("/products/<int:product_id>/prices", methods=["GET"])
@api_login_required
def admin_get_product_prices(product_id: int):
    """获取商品价格历史"""
    try:
        page = max(1, request.args.get("page", 1, type=int))
        page_size = min(100, max(1, request.args.get("page_size", 20, type=int)))
        
        items, total = db.admin_get_price_history(
            product_id=product_id,
            page=page,
            page_size=page_size,
        )
        
        return jsonify({
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
        })
    except Exception as exc:
        logger.exception("admin_get_product_prices failed: %s", exc)
        return jsonify({"error": "查询失败", "message": str(exc)}), 500


@admin_bp.route("/categories/tree", methods=["GET"])
@api_login_required
def admin_get_categories_tree():
    """获取分类树（用于级联选择器）"""
    try:
        tree = db.get_category_nav_tree()
        # 转换为 el-cascader 需要的格式 {value, label, children}
        def transform(node: Dict[str, Any]) -> Dict[str, Any]:
            return {
                "value": node["id"],
                "label": node["name"],
                "level": node.get("level", 1),
                "children": [transform(c) for c in node.get("children", [])],
            }
        
        transformed = [transform(n) for n in tree]
        return jsonify(transformed)
    except Exception as exc:
        logger.exception("admin_get_categories_tree failed: %s", exc)
        return jsonify({"error": "查询失败", "message": str(exc)}), 500


@admin_bp.route("/stats", methods=["GET"])
@api_login_required
def admin_get_stats():
    """管理端统计数据"""
    try:
        # 复用现有的统计方法
        home_stats = db.get_home_stats()
        platform_stats = db.get_platform_stats()
        
        # 计算今日新增商品数
        from datetime import date
        today = date.today().isoformat()
        today_products = sa_db.session.execute(
            text("SELECT COUNT(*) FROM products WHERE DATE(created_at) = :today"),
            {"today": today},
        ).scalar() or 0
        
        return jsonify({
            "total_products": home_stats.get("product_count", 0),
            "total_price_records": home_stats.get("price_records", 0),
            "platform_count": home_stats.get("platform_count", 0),
            "today_records": home_stats.get("today_records", 0),
            "today_products": today_products,
            "platform_breakdown": platform_stats,
        })
    except Exception as exc:
        logger.exception("admin_get_stats failed: %s", exc)
        return jsonify({"error": "查询失败", "message": str(exc)}), 500