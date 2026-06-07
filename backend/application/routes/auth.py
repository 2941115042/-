"""Authentication views."""
from __future__ import annotations

from functools import wraps

from flask import Blueprint, flash, redirect, render_template, request, url_for

from services.auth_service import (
    current_user,
    login_session,
    logout_session,
    register_user,
    verify_login,
)
from services.subscription_service import refresh_subscriptions_for_user

auth_bp = Blueprint("auth", __name__, url_prefix="")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def _safe_next_url(target: str | None) -> str | None:
    if not target or not target.startswith("/") or target.startswith("//"):
        return None
    return target


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("web.index"))
    err = None
    if request.method == "POST":
        user = verify_login(request.form.get("username", ""), request.form.get("password", ""))
        if user:
            login_session(user)
            refresh_subscriptions_for_user(user.id)
            nxt = _safe_next_url(request.args.get("next")) or url_for("web.index")
            flash("登录成功，已根据库中最新报价更新订阅涨跌状态。", "success")
            return redirect(nxt)
        err = "用户名或密码错误"
    return render_template("auth/login.html", error=err)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user():
        return redirect(url_for("web.index"))
    err = None
    if request.method == "POST":
        user, err = register_user(
            request.form.get("username", ""),
            request.form.get("password", ""),
        )
        if user:
            login_session(user)
            flash("注册成功，欢迎！", "success")
            return redirect(url_for("web.index"))
    return render_template("auth/register.html", error=err)


@auth_bp.route("/logout")
def logout():
    logout_session()
    flash("已退出登录", "info")
    return redirect(url_for("web.index"))

