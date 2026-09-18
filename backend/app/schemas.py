"""Pydantic 请求/响应模型。"""
from datetime import datetime
from typing import Optional, Any

from pydantic import BaseModel, Field


# ---------- Auth ----------
class LoginIn(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=6, max_length=128)


class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    id: int
    username: str
    role: str
    nickname: str
    phone: str
    is_active: bool
    created_at: Optional[datetime] = None
    last_login_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class LoginOut(BaseModel):
    token: str
    user: UserOut


# ---------- User admin ----------
class UserCreateIn(BaseModel):
    username: str = Field(min_length=2, max_length=64, pattern=r"^[A-Za-z0-9_]+$")
    password: str = Field(min_length=8, max_length=128)
    role: str = Field(default="student", pattern=r"^(admin|coach|student)$")
    nickname: str = ""
    phone: str = ""


class UserUpdateIn(BaseModel):
    role: Optional[str] = None
    nickname: Optional[str] = None
    phone: Optional[str] = None
    is_active: Optional[bool] = None


class ResetPasswordIn(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)


# ---------- Course ----------
class CourseIn(BaseModel):
    title: str = Field(min_length=1, max_length=128)
    category: str = "general"
    summary: str = ""
    body: str = ""
    cover_color: str = "#4A90D9"
    sort_order: int = 0
    is_published: bool = True


# ---------- Mission ----------
class MissionIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    mission_type: str = Field(pattern=r"^(basic_takeoff|basic_hover|route_navigation|cargo_delivery|emergency_gps_loss|emergency_wind|hover|spin|figure8_hold|figure8)$")
    difficulty: int = Field(default=1, ge=1, le=5)
    description: str = ""
    scene: dict[str, Any] = {}
    waypoints: list[dict[str, Any]] = []
    scoring_rules: dict[str, Any] = {}
    time_limit_sec: int = 300
    cargo_capacity_kg: float = 0.0
    is_published: bool = True


# ---------- Session ----------
class SessionStartIn(BaseModel):
    mission_id: int
    drone_model: str = Field(default="quad", pattern=r"^(quad|hexa|octo)$")


class SessionSubmitIn(BaseModel):
    duration_sec: int = Field(ge=0)
    landing_accuracy_m: float = 0.0
    collisions: int = 0
    off_path_count: int = 0
    battery_used_pct: float = 0.0
    waypoints_reached: int = 0
    waypoints_total: int = 0
    replay: dict[str, Any] = {}
    aborted: bool = False


class FeedbackIn(BaseModel):
    feedback: str = Field(max_length=2000)


# ---------- 遥控器设置 ----------
class ChannelMapping(BaseModel):
    type: str = Field(pattern=r"^(axis|button)$")
    index: int = Field(ge=0, le=20)
    invert: bool = False
    deadzone: float = Field(default=0.08, ge=0, le=0.5)


class RemoteConfigIn(BaseModel):
    enabled: bool = True
    device_name: str = ""
    keyboard_fallback: bool = True
    channels: dict[str, ChannelMapping] = Field(default_factory=dict)


# ---------- 统一响应 ----------
class ApiResp(BaseModel):
    code: int = 0
    msg: str = "ok"
    data: Any = None
