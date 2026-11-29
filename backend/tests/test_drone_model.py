"""drone_model 机型字段测试：重点覆盖八旋翼（octo）与六旋翼（hexa）对称用例。

- Schema 层：校验 quad/hexa/octo 白名单、默认值、非法值拒绝
- API 层：octo/hexa 对称覆盖——会话创建、查询、提交计分、replay 货重透传、重复提交拦截
"""
import pytest
from pydantic import ValidationError

from app.schemas import SessionStartIn
from tests.conftest import make_tracks, start_session, warmup

# 前端 MODEL_SPECS 满时限耗电：octo 85% / hexa 72%
# 30s / 60s 满时限 → octo 42.5（前端取整 42） / hexa 36
_TRACKS = make_tracks(30, (0.8, 1.5, 0.0))

HEXA_SUBMIT = {
    "duration_sec": 30,
    "landing_accuracy_m": 0.8,
    "collisions": 0,
    "off_path_count": 0,
    "battery_used_pct": 36,
    "waypoints_reached": 0,
    "waypoints_total": 0,
    "replay": {"model": "hexa", "cargo_kg": 5,
               "avg_dev": 0.42, "max_dev": 0.9, "timeout": False,
               "tracks": _TRACKS},
    "aborted": False,
}

OCTO_SUBMIT = {
    "duration_sec": 30,
    "landing_accuracy_m": 0.8,
    "collisions": 0,
    "off_path_count": 0,
    "battery_used_pct": 42,
    "waypoints_reached": 0,
    "waypoints_total": 0,
    "replay": {"model": "octo", "cargo_kg": 10,
               "avg_dev": 0.42, "max_dev": 0.9, "timeout": False,
               "tracks": _TRACKS},
    "aborted": False,
}

# (机型, 提交报文, 期望货重kg, 期望电量%)
MODEL_CASES = [
    ("hexa", HEXA_SUBMIT, 5, 36),
    ("octo", OCTO_SUBMIT, 10, 42),
]


# ---------- Schema 层 ----------

@pytest.mark.parametrize("model", ["quad", "hexa", "octo"])
def test_schema_accepts_known_models(model):
    assert SessionStartIn(mission_id=1, drone_model=model).drone_model == model


def test_schema_defaults_to_quad():
    assert SessionStartIn(mission_id=1).drone_model == "quad"


@pytest.mark.parametrize("model", [
    "foo",        # 未知机型
    "",           # 空串
    "OCTO",       # 大写（pattern 大小写敏感）
    "Quad",       # 混合大小写
    "octo ",      # 尾随空格
    "octo8",      # 数字后缀
    None,         # 显式 None
])
def test_schema_rejects_unknown_models(model):
    with pytest.raises(ValidationError):
        SessionStartIn(mission_id=1, drone_model=model)


# ---------- API 层（octo / hexa 对称） ----------

@pytest.mark.parametrize("model,payload,cargo_kg,battery", MODEL_CASES)
def test_start_session_with_model(client, student_headers, mission_id, model,
                                  payload, cargo_kg, battery):
    data = start_session(client, student_headers, mission_id, model)
    assert data["drone_model"] == model
    assert data["status"] == "in_progress"
    assert data["score"] == 0


@pytest.mark.parametrize("model,payload,cargo_kg,battery", MODEL_CASES)
def test_session_visible_in_mine(client, student_headers, mission_id, model,
                                 payload, cargo_kg, battery):
    data = start_session(client, student_headers, mission_id, model)
    r = client.get("/api/sessions/mine", headers=student_headers)
    assert r.status_code == 200
    mine = {s["id"]: s for s in r.json()["data"]}
    assert mine[data["id"]]["drone_model"] == model


@pytest.mark.parametrize("model,payload,cargo_kg,battery", MODEL_CASES)
def test_session_detail_keeps_model(client, student_headers, mission_id, model,
                                    payload, cargo_kg, battery):
    data = start_session(client, student_headers, mission_id, model)
    r = client.get(f"/api/sessions/{data['id']}", headers=student_headers)
    assert r.status_code == 200
    assert r.json()["data"]["drone_model"] == model


@pytest.mark.parametrize("model,payload,cargo_kg,battery", MODEL_CASES)
def test_submit_session_scores_and_keeps_model(
        client, student_headers, mission_id, model, payload, cargo_kg, battery):
    data = start_session(client, student_headers, mission_id, model)
    warmup(client, student_headers, data["id"], 30,
           used_pct=battery, dev=payload["landing_accuracy_m"])
    r = client.post(f"/api/sessions/{data['id']}/submit",
                    json=payload, headers=student_headers)
    assert r.status_code == 200, r.text
    row = r.json()["data"]
    assert row["drone_model"] == model
    assert row["status"] == "completed"
    assert 0 <= row["score"] <= 100
    assert row["battery_used_pct"] == pytest.approx(battery)
    assert row["finished_at"] is not None


@pytest.mark.parametrize("model,payload,cargo_kg,battery", MODEL_CASES)
def test_submit_replay_cargo_roundtrip(client, student_headers, mission_id, model,
                                       payload, cargo_kg, battery):
    """replay 中机型与货重应原样透传存档（hexa 5kg / octo 10kg）。"""
    data = start_session(client, student_headers, mission_id, model)
    warmup(client, student_headers, data["id"], 30,
           used_pct=battery, dev=payload["landing_accuracy_m"])
    r = client.post(f"/api/sessions/{data['id']}/submit",
                    json=payload, headers=student_headers)
    row = r.json()["data"]
    assert row["replay"]["model"] == model
    assert row["replay"]["cargo_kg"] == cargo_kg
    assert row["replay"]["avg_dev"] == pytest.approx(0.42)


@pytest.mark.parametrize("model,payload,cargo_kg,battery", MODEL_CASES)
def test_session_cannot_resubmit(client, student_headers, mission_id, model,
                                 payload, cargo_kg, battery):
    data = start_session(client, student_headers, mission_id, model)
    warmup(client, student_headers, data["id"], 30,
           used_pct=battery, dev=payload["landing_accuracy_m"])
    url = f"/api/sessions/{data['id']}/submit"
    assert client.post(url, json=payload, headers=student_headers).status_code == 200
    assert client.post(url, json=payload, headers=student_headers).status_code == 400


def test_start_session_rejects_invalid_model(client, student_headers, mission_id):
    r = client.post("/api/sessions/start",
                    json={"mission_id": mission_id, "drone_model": "foo"},
                    headers=student_headers)
    assert r.status_code == 422


def test_start_session_without_model_defaults_quad(client, student_headers, mission_id):
    """不传 drone_model 时兼容旧行为：默认 quad。"""
    r = client.post("/api/sessions/start",
                    json={"mission_id": mission_id}, headers=student_headers)
    assert r.status_code == 200
    assert r.json()["data"]["drone_model"] == "quad"
