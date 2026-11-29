"""SQLAlchemy 模型。"""
from datetime import UTC, datetime

from sqlalchemy import (
    Column, Integer, String, Float, DateTime, ForeignKey, Boolean, Text, JSON,
)
from sqlalchemy.orm import relationship

from .database import Base


def utcnow() -> datetime:
    """UTC 当前时间。

    返回 naive UTC：SQLite 既存数据与 DateTime 列均为 naive，统一口径可避免
    aware/naive datetime 直接相减抛 TypeError。
    """
    return datetime.now(UTC).replace(tzinfo=None)


def _now() -> datetime:
    return utcnow()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(16), nullable=False, default="student")  # admin/coach/student
    nickname = Column(String(64), default="")
    phone = Column(String(32), default="")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=_now)
    last_login_at = Column(DateTime, nullable=True)

    sessions = relationship("TrainingSession", back_populates="user")


class Course(Base):
    __tablename__ = "courses"

    id = Column(Integer, primary_key=True)
    title = Column(String(128), nullable=False)
    category = Column(String(64), default="general")
    summary = Column(String(255), default="")
    body = Column(Text, default="")  # Markdown
    cover_color = Column(String(16), default="#4A90D9")
    sort_order = Column(Integer, default=0)
    is_published = Column(Boolean, default=True)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class TrainingMission(Base):
    __tablename__ = "training_missions"

    id = Column(Integer, primary_key=True)
    name = Column(String(128), nullable=False)
    mission_type = Column(String(32), nullable=False)
    difficulty = Column(Integer, default=1)
    description = Column(String(500), default="")
    scene = Column(JSON, default=dict)       # {width,height,obstacles,wind:{x,y},time_of_day}
    waypoints = Column(JSON, default=list)    # [{x,y,alt,radius,action}]
    scoring_rules = Column(JSON, default=dict)
    time_limit_sec = Column(Integer, default=300)
    cargo_capacity_kg = Column(Float, default=0.0)
    is_published = Column(Boolean, default=True)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)

    sessions = relationship("TrainingSession", back_populates="mission")


class TrainingSession(Base):
    __tablename__ = "training_sessions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    mission_id = Column(Integer, ForeignKey("training_missions.id"), nullable=False, index=True)
    status = Column(String(16), default="in_progress")  # in_progress/completed/aborted
    drone_model = Column(String(16), default="quad")   # quad(4轴) / hexa(6轴) / octo(8轴)

    score = Column(Integer, default=0)
    duration_sec = Column(Integer, default=0)
    landing_accuracy_m = Column(Float, default=0.0)
    collisions = Column(Integer, default=0)
    off_path_count = Column(Integer, default=0)
    battery_used_pct = Column(Float, default=0.0)
    waypoints_reached = Column(Integer, default=0)
    waypoints_total = Column(Integer, default=0)

    feedback = Column(Text, default="")
    replay = Column(JSON, default=dict)

    # 防作弊证据链：心跳活跃时间、心跳次数、服务端墙钟用时、软异常标记
    last_heartbeat_at = Column(DateTime, nullable=True)
    heartbeat_count = Column(Integer, default=0)
    server_duration_sec = Column(Integer, nullable=True)
    flags = Column(JSON, nullable=True)

    started_at = Column(DateTime, default=_now)
    finished_at = Column(DateTime, nullable=True)

    user = relationship("User", back_populates="sessions")
    mission = relationship("TrainingMission", back_populates="sessions")


class UserSetting(Base):
    """每用户的遥控器/偏好设置。"""
    __tablename__ = "user_settings"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    # 结构见 REQUIREMENTS：{enabled, device_name, channels:{...}, keyboard_fallback}
    remote_config = Column(JSON, default=dict)
    updated_at = Column(DateTime, default=_now, onupdate=_now)
