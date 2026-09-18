"""管理端写操作测试：科目删除保护、PATCH 局部更新语义、错误响应结构。

这几处是本轮加固引入的行为变更，用测试锁定以免回退：
- 有训练记录的科目不可删除（外键开启时会变 500），应返回 409 且数据保留
- PATCH 只应用请求体里出现的字段，未传字段不得被默认值覆盖
- 业务错误统一走 {code, msg, data} 信封，且不泄漏内部异常文本
"""
import pytest
from fastapi.testclient import TestClient

from tests.conftest import start_session


def create_mission(client, admin_headers, name, **over) -> int:
    payload = {"name": name, "mission_type": "hover",
               "time_limit_sec": 60, "scoring_rules": {"standard_sec": 30}}
    payload.update(over)
    r = client.post("/api/admin/missions", json=payload, headers=admin_headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]["id"]


# ---------- 删除保护 ----------

def test_delete_unused_mission_succeeds(client, admin_headers):
    mid = create_mission(client, admin_headers, "待删除-空科目")
    r = client.delete(f"/api/admin/missions/{mid}", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert client.get(f"/api/missions/{mid}", headers=admin_headers).status_code == 404


def test_delete_mission_with_records_returns_409(client, admin_headers, student_headers):
    """训练记录是成绩档案，删科目必须失败而不是级联删或 500。"""
    mid = create_mission(client, admin_headers, "待删除-有记录科目")
    start_session(client, student_headers, mid, "quad")

    r = client.delete(f"/api/admin/missions/{mid}", headers=admin_headers)
    assert r.status_code == 409
    assert "训练记录" in r.json()["msg"]
    # 关键：科目仍在，成绩没被牵连
    assert client.get(f"/api/missions/{mid}", headers=admin_headers).status_code == 200


def test_delete_mission_requires_admin(client, student_headers):
    r = client.delete("/api/admin/missions/1", headers=student_headers)
    assert r.status_code == 403


# ---------- PATCH 局部更新 ----------

def test_patch_mission_keeps_unsent_fields(client, admin_headers):
    """漏传 is_published 曾会被 Pydantic 默认值静默反发布。"""
    mid = create_mission(client, admin_headers, "局部更新科目",
                         is_published=False, difficulty=4)
    r = client.patch(f"/api/admin/missions/{mid}",
                     json={"name": "局部更新科目", "mission_type": "hover",
                           "description": "只改描述"},
                     headers=admin_headers)
    assert r.status_code == 200, r.text

    m = client.get(f"/api/missions/{mid}", headers=admin_headers).json()["data"]
    assert m["is_published"] is False, "未传字段被默认值覆盖"
    assert m["difficulty"] == 4, "未传字段被默认值覆盖"
    assert m["description"] == "只改描述"


# ---------- 错误响应信封 ----------

def test_business_error_uses_envelope(client, student_headers):
    """404/403 等应返回 {code, msg}，前端才能显示中文原因而非"错误 404"。"""
    r = client.get("/api/missions/999999", headers=student_headers)
    assert r.status_code == 404
    body = r.json()
    assert body["code"] == 404
    assert body["msg"] == "科目不存在"


def test_server_error_does_not_leak_internals(admin_headers):
    """500 的响应体不得带出异常文本（可能含 SQL 片段或绝对路径）。"""
    from app.main import app

    @app.get("/api/__boom")
    def _boom():
        raise ValueError("SELECT * FROM users WHERE backend/app/secret.py")

    # raise_server_exceptions=False 才会走异常处理器，而不是把异常抛给测试进程
    quiet = TestClient(app, raise_server_exceptions=False)
    try:
        r = quiet.get("/api/__boom", headers=admin_headers)
        assert r.status_code == 500
        assert r.json()["msg"] == "服务器内部错误"
        assert "SELECT" not in r.text
        assert "secret" not in r.text
    finally:
        app.router.routes = [rt for rt in app.router.routes
                             if getattr(rt, "path", "") != "/api/__boom"]


@pytest.mark.parametrize("bad_model", ["foo", "", "OCTO"])
def test_invalid_model_rejected_at_schema_layer(client, student_headers,
                                                mission_id, bad_model):
    r = client.post("/api/sessions/start",
                    json={"mission_id": mission_id, "drone_model": bad_model},
                    headers=student_headers)
    assert r.status_code == 422
