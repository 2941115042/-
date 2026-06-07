"""Session-based authentication helpers."""
from __future__ import annotations

from typing import TYPE_CHECKING

from flask import session
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from models.orm_models import User

if TYPE_CHECKING:
    pass


def register_user(username: str, password: str) -> tuple[User | None, str | None]:
    username = (username or "").strip()
    if len(username) < 3:
        return None, "用户名至少 3 个字符"
    if len(password) < 6:
        return None, "密码至少 6 位"
    if User.query.filter_by(username=username).first():
        return None, "用户名已存在"
    user = User(username=username, password_hash=generate_password_hash(password))
    db.session.add(user)
    db.session.commit()
    return user, None


def verify_login(username: str, password: str) -> User | None:
    user = User.query.filter_by(username=(username or "").strip()).first()
    if user and check_password_hash(user.password_hash, password):
        return user
    return None


def login_session(user: User) -> None:
    session["user_id"] = user.id
    session["username"] = user.username


def logout_session() -> None:
    session.pop("user_id", None)
    session.pop("username", None)


def current_user() -> User | None:
    uid = session.get("user_id")
    if not uid:
        return None
    return db.session.get(User, int(uid))

