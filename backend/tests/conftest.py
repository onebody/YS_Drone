"""Pytest fixtures：临时 SQLite + 测试数据 + 已登录学员客户端。

环境变量必须在导入 app 之前设置（config.py / database.py 在导入时读取并建引擎）。
"""
import os
import tempfile

_TEST_DIR = tempfile.mkdtemp(prefix="ysdrone-test-")
os.environ["DB_PATH"] = os.path.join(_TEST_DIR, "test.db")
os.environ["UPLOAD_DIR"] = os.path.join(_TEST_DIR, "uploads")
os.environ["SECRET_KEY_FILE"] = os.path.join(_TEST_DIR, ".secret_key")

import pytest
from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine
from app.main import app  # noqa: F401  导入时 create_all 建表
from app.models import TrainingMission, User
from app.security import hash_password

TEST_STUDENT = "student01"
TEST_PASSWORD = "student12345"
TEST_ADMIN = "admin01"
TEST_ADMIN_PASSWORD = "admin123456"
TEST_MISSION_NAME = "悬停-测试科目"


def _seed() -> int:
    """幂等种子：测试学员 + 管理员 + CAAC 悬停科目，返回科目 id。"""
    db = SessionLocal()
    try:
        if not db.query(User).filter(User.username == TEST_STUDENT).first():
            db.add(User(
                username=TEST_STUDENT,
                password_hash=hash_password(TEST_PASSWORD),
                role="student",
                nickname="测试学员",
            ))
        if not db.query(User).filter(User.username == TEST_ADMIN).first():
            db.add(User(
                username=TEST_ADMIN,
                password_hash=hash_password(TEST_ADMIN_PASSWORD),
                role="admin",
                nickname="测试管理员",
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


def start_session(client, headers: dict, mission_id: int, drone_model: str) -> dict:
    """通用辅助：开始一次训练会话并断言成功。"""
    r = client.post("/api/sessions/start",
                    json={"mission_id": mission_id, "drone_model": drone_model},
                    headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["code"] == 0
    return body["data"]
