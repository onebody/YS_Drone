"""Pytest fixtures：临时 SQLite + 测试数据 + 已登录学员客户端。

环境变量必须在导入 app 之前设置（config.py / database.py 在导入时读取并建引擎）。
"""
import os
import tempfile
import time

_TEST_DIR = tempfile.mkdtemp(prefix="ysdrone-test-")
os.environ["DB_PATH"] = os.path.join(_TEST_DIR, "test.db")
os.environ["UPLOAD_DIR"] = os.path.join(_TEST_DIR, "uploads")
os.environ["SECRET_KEY_FILE"] = os.path.join(_TEST_DIR, ".secret_key")

import pytest
from fastapi.testclient import TestClient

import migrate as migrate_mod
from app.database import SessionLocal
from app.main import app
from app.models import TrainingMission, User
from app.security import hash_password
from app.services import heartbeat as hb

# 走真实 Alembic 迁移链为临时空库建表（同时验证「空库→head」路径）
migrate_mod.run()

TEST_STUDENT = "student01"
TEST_PASSWORD = "student12345"
TEST_MISSION_NAME = "悬停-测试科目"


TEST_ADMIN = "admin"
TEST_ADMIN_PASSWORD = "admin12345"


def _seed() -> int:
    """幂等种子：管理员 + 测试学员 + CAAC 悬停科目，返回科目 id。"""
    db = SessionLocal()
    try:
        if not db.query(User).filter(User.username == TEST_ADMIN).first():
            db.add(User(
                username=TEST_ADMIN,
                password_hash=hash_password(TEST_ADMIN_PASSWORD),
                role="admin",
                nickname="测试管理员",
            ))
        if not db.query(User).filter(User.username == TEST_STUDENT).first():
            db.add(User(
                username=TEST_STUDENT,
                password_hash=hash_password(TEST_PASSWORD),
                role="student",
                nickname="测试学员",
            ))
        mission = db.query(TrainingMission).filter(
            TrainingMission.name == TEST_MISSION_NAME).first()
        if not mission:
            mission = TrainingMission(
                name=TEST_MISSION_NAME,
                mission_type="hover",
                difficulty=1,
                description="conftest 种子科目",
                scene={"target": {"x": 0, "y": 0, "z": 1.5}, "hold_sec": 2},
                waypoints=[],
                scoring_rules={"standard_sec": 30},
                time_limit_sec=60,
            )
            db.add(mission)
        db.commit()
        return mission.id
    finally:
        db.close()


_MISSION_ID = _seed()


@pytest.fixture(autouse=True)
def _no_heartbeat_rate_limit(monkeypatch):
    """测试内心跳不做 3s 限速（模拟墙钟用回填，不真实等待）。"""
    monkeypatch.setattr(hb, "HEARTBEAT_MIN_GAP_SEC", 0.0)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def student_headers(client):
    r = client.post("/api/auth/login",
                    json={"username": TEST_STUDENT, "password": TEST_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['data']['token']}"}


@pytest.fixture(scope="session")
def admin_headers(client):
    r = client.post("/api/auth/login",
                    json={"username": TEST_ADMIN, "password": TEST_ADMIN_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['data']['token']}"}


@pytest.fixture()
def mission_id():
    return _MISSION_ID


def login(client, username: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['data']['token']}"}


def start_session(client, headers: dict, mission_id: int, drone_model: str) -> dict:
    """通用辅助：开始一次训练会话并断言成功。"""
    r = client.post("/api/sessions/start",
                    json={"mission_id": mission_id, "drone_model": drone_model},
                    headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["code"] == 0
    return body["data"]


def send_heartbeat(client, headers: dict, sid: int, t: float, *,
                   pos=(0.0, 1.5, 0.0), battery=100.0, collisions=0, off_path=0):
    r = client.post(f"/api/sessions/{sid}/heartbeat", headers=headers, json={
        "t": t,
        "pos": {"x": pos[0], "y": pos[1], "z": pos[2]},
        "battery": battery,
        "collisions": collisions,
        "off_path": off_path,
    })
    return r


def make_tracks(duration: float, pos=(0.0, 1.5, 0.0), *, interval=0.5,
                battery=100.0, collisions=0, off_path=0, yaw=0.0,
                end_pos=None) -> list[dict]:
    """生成与真实前端一致的 0.5s 采样轨迹（静止或匀速到 end_pos）。"""
    points = []
    n = max(1, round(duration / interval))
    for i in range(n + 1):
        t = round(min(duration, i * interval), 2)
        k = 0.0 if n == 0 else i / n
        if end_pos is None:
            x, y, z = pos
        else:
            x = pos[0] + (end_pos[0] - pos[0]) * k
            y = pos[1] + (end_pos[1] - pos[1]) * k
            z = pos[2] + (end_pos[2] - pos[2]) * k
        points.append({"t": t, "x": round(x, 3), "y": round(y, 3), "z": round(z, 3),
                       "yaw": round(yaw, 3), "bat": round(battery, 1),
                       "col": collisions, "op": off_path})
    return points


def warmup(client, headers, sid: int, duration: int, *,
           used_pct=42.0, dev=0.8, collisions=0, off_path=0, frames=6,
           pos=None, target_alt=1.5):
    """模拟一次真实飞行的心跳序列，并回填服务端墙钟跨度。

    - CAAC 悬停：位置取 (dev, 目标高度, 0)，使服务端复算偏差恰为 dev
    - 2D：传 pos 序列（末帧在降落点附近）
    - 电量按 t 线性消耗，末帧剩余 = 100 - used_pct
    """
    for i in range(1, frames + 1):
        t = round(duration * i / frames, 1)
        p = pos if pos is not None else (dev, target_alt, 0.0)
        battery = round(100.0 - used_pct * i / frames, 1)
        r = send_heartbeat(client, headers, sid, t,
                           pos=p, battery=battery,
                           collisions=collisions, off_path=off_path)
        assert r.status_code == 200, r.text

    # 回填首帧接收时间，使活跃墙钟 ≈ duration
    trace = hb.store.get(sid)
    assert trace is not None
    trace.first_recv_ts = time.monotonic() - max(0.0, duration - hb.HEARTBEAT_INTERVAL_SEC)
    trace.last_recv_ts = time.monotonic()
    return trace
