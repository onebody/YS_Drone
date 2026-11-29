"""成绩防作弊 + 会话心跳测试。

覆盖：
- submit 七条硬校验规则与软异常 flags
- 心跳限速 / 鉴权 / 状态机
- sendBeacon 场景的 body token 中止
- 超时会话懒清理
"""
from datetime import timedelta

import pytest

from app.database import SessionLocal
from app.models import TrainingMission, TrainingSession, User, utcnow
from app.security import hash_password
from app.services import heartbeat as hb
from tests.conftest import login, make_tracks, send_heartbeat, start_session, warmup


# ---------- 工厂 ----------

def _make_mission(mission_type="hover", **kw) -> int:
    db = SessionLocal()
    try:
        m = TrainingMission(
            name=kw.pop("name", f"科目-{mission_type}-{utcnow().timestamp()}"),
            mission_type=mission_type,
            difficulty=1,
            scene=kw.pop("scene", {"target": {"x": 0, "y": 0, "z": 1.5}, "hold_sec": 2}),
            waypoints=kw.pop("waypoints", []),
            scoring_rules={"standard_sec": 30},
            time_limit_sec=kw.pop("time_limit_sec", 60),
        )
        for k, v in kw.items():
            setattr(m, k, v)
        db.add(m)
        db.commit()
        return m.id
    finally:
        db.close()


def caac_payload(model="octo", duration=30, *, acc=0.8, collisions=0, off_path=0,
                 battery=42, aborted=False, replay_model=None, waypoints_total=0,
                 waypoints_reached=0, tracks=None, replay_extra=None):
    replay = {"model": replay_model or model, "avg_dev": acc}
    if tracks is not False:
        replay["tracks"] = tracks if tracks is not None else make_tracks(
            duration, (acc, 1.5, 0.0))
    if replay_extra:
        replay.update(replay_extra)
    return {
        "duration_sec": duration,
        "landing_accuracy_m": acc,
        "collisions": collisions,
        "off_path_count": off_path,
        "battery_used_pct": battery,
        "waypoints_reached": waypoints_reached,
        "waypoints_total": waypoints_total,
        "replay": replay,
        "aborted": aborted,
    }


def submit(client, headers, sid, payload):
    return client.post(f"/api/sessions/{sid}/submit", json=payload, headers=headers)


@pytest.fixture()
def hover_mission():
    return _make_mission("hover", scene={"target": {"x": 0, "y": 0, "z": 1.5},
                                         "hold_sec": 2})


@pytest.fixture()
def long_hover_mission():
    return _make_mission("hover", scene={"target": {"x": 0, "y": 0, "z": 1.5},
                                         "hold_sec": 60})


@pytest.fixture()
def route_mission():
    return _make_mission(
        "route_navigation",
        waypoints=[{"x": 100, "y": 100, "alt": 3, "radius": 10, "action": "land"}],
        scene={"width": 400, "height": 400, "start": {"x": 0, "y": 0, "alt": 0}},
    )


# ---------- 正常基线 ----------

def test_clean_octo_submission_passes(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    r = submit(client, student_headers, sid, caac_payload(battery=42))
    assert r.status_code == 200, r.text
    row = r.json()["data"]
    assert row["status"] == "completed"
    assert row["flags"] is None
    assert row["heartbeat_count"] == 6
    assert row["server_duration_sec"] is not None and row["server_duration_sec"] >= 0


# ---------- 规则 1：基础范围 ----------

def test_zero_duration_rejected(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    r = submit(client, student_headers, sid, caac_payload(duration=0))
    assert r.status_code == 400


def test_over_limit_duration_rejected(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    r = submit(client, student_headers, sid, caac_payload(duration=999))
    assert r.status_code == 400


# ---------- 规则 2/3：过程证据 ----------

def test_submit_without_any_heartbeat_rejected(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    r = submit(client, student_headers, sid, caac_payload())
    assert r.status_code == 400
    assert "过程数据" in r.json()["msg"]


def test_wall_clock_mismatch_rejected(client, student_headers, hover_mission):
    """6 帧全部瞬时到达（活跃墙钟≈6s），却上报 30s。"""
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    for i in range(1, 7):
        r = send_heartbeat(client, student_headers, sid, t=5 * i,
                           pos=(0.8, 1.5, 0), battery=100 - 7 * i)
        assert r.status_code == 200
    # 不回填墙钟
    r = submit(client, student_headers, sid, caac_payload())
    assert r.status_code == 400
    assert "时长" in r.json()["msg"]


def test_too_few_heartbeats_rejected(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    # 仅 2 帧但回填成 30s 跨度：帧数不足（要求 ≥4）
    for i in (15, 30):
        send_heartbeat(client, student_headers, sid, t=i,
                       pos=(0.8, 1.5, 0), battery=100 - 21 * (i // 15))
    trace = hb.store.get(sid)
    import time
    trace.first_recv_ts = time.monotonic() - 25
    trace.last_recv_ts = time.monotonic()
    r = submit(client, student_headers, sid, caac_payload())
    assert r.status_code == 400
    assert "过程数据不完整" in r.json()["msg"]


def test_caac_impossible_fast_completion_rejected(client, student_headers, long_hover_mission):
    """悬停科目要求保持 60s，30s 完成在物理上不可能。"""
    sid = start_session(client, student_headers, long_hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.4)
    r = submit(client, student_headers, sid,
               caac_payload(duration=30, acc=0.4, battery=42))
    assert r.status_code == 400
    assert "飞行要求" in r.json()["msg"]


# ---------- 规则 4：碰撞/越线少报 ----------

def test_collision_underreport_rejected(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8, collisions=2)
    r = submit(client, student_headers, sid, caac_payload(collisions=0))
    assert r.status_code == 400
    assert "碰撞" in r.json()["msg"]


def test_offpath_underreport_rejected(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8, off_path=3)
    r = submit(client, student_headers, sid, caac_payload(off_path=1))
    assert r.status_code == 400
    assert "越线" in r.json()["msg"]


# ---------- 规则 5：偏差复算 ----------

def test_caac_accuracy_fabricated_rejected(client, student_headers, hover_mission):
    """全程在 5m 外，却上报 0.8m 平均偏差。"""
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=5.0)
    r = submit(client, student_headers, sid, caac_payload(acc=0.8))
    assert r.status_code == 400
    assert "落点精度" in r.json()["msg"]


def test_caac_accuracy_soft_discrepancy_flagged(client, student_headers, hover_mission):
    """差值落在 0.5~0.75 软区间：接受但打 acc_soft 标记。"""
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=1.4)
    r = submit(client, student_headers, sid, caac_payload(acc=0.8))
    assert r.status_code == 200, r.text
    flags = r.json()["data"]["flags"]
    assert flags and "acc_soft" in flags["rules"]


def test_2d_landing_fabricated_rejected(client, student_headers, route_mission):
    """2D 科目：末帧在起点(0,0)，上报落在降落点(100,100)偏差 0。"""
    sid = start_session(client, student_headers, route_mission, "quad")["id"]
    warmup(client, student_headers, sid, 30, used_pct=30,
           pos=(0.0, 3.0, 0.0))
    payload = caac_payload(model="quad", duration=30, acc=0.0, battery=30,
                           waypoints_total=1, waypoints_reached=1)
    r = submit(client, student_headers, sid, payload)
    assert r.status_code == 400
    assert "落点精度" in r.json()["msg"]


# ---------- 规则 6：电量 ----------

def test_battery_implausible_rejected(client, student_headers, hover_mission):
    """octo 飞 30s 至少耗电 38.25%，只报 5%。"""
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    r = submit(client, student_headers, sid, caac_payload(battery=5))
    assert r.status_code == 400
    assert "电量" in r.json()["msg"]


def test_battery_soft_discrepancy_flagged(client, student_headers, hover_mission):
    """上报耗电与末帧观测相差 >15%：接受但打 battery_soft。"""
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    # 心跳末帧电量 90（观测耗电 10%），汇总上报 42%
    warmup(client, student_headers, sid, 30, used_pct=10, dev=0.8)
    r = submit(client, student_headers, sid, caac_payload(battery=42))
    assert r.status_code == 200, r.text
    flags = r.json()["data"]["flags"]
    assert flags and "battery_soft" in flags["rules"]


# ---------- 规则 7：replay 机型 ----------

def test_replay_model_mismatch_rejected(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    r = submit(client, student_headers, sid, caac_payload(replay_model="quad"))
    assert r.status_code == 400
    assert "训练记录" in r.json()["msg"]


def test_empty_replay_rejected(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    payload = caac_payload()
    payload["replay"] = {}
    r = submit(client, student_headers, sid, payload)
    assert r.status_code == 400


# ---------- abort 路径 ----------

def test_abort_submit_needs_no_heartbeat(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    r = submit(client, student_headers, sid, caac_payload(aborted=True, duration=5))
    assert r.status_code == 200
    assert r.json()["data"]["status"] == "aborted"
    assert r.json()["data"]["score"] == 0


# ---------- 心跳接口 ----------

def test_heartbeat_rate_limited(client, student_headers, hover_mission, monkeypatch):
    monkeypatch.setattr(hb, "HEARTBEAT_MIN_GAP_SEC", 3.0)
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    assert send_heartbeat(client, student_headers, sid, t=1).status_code == 200
    r = send_heartbeat(client, student_headers, sid, t=2)
    assert r.status_code == 429


def test_heartbeat_other_user_forbidden(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    db = SessionLocal()
    try:
        if not db.query(User).filter(User.username == "student02").first():
            db.add(User(username="student02", password_hash=hash_password("student12345"),
                        role="student", nickname="学员2"))
            db.commit()
    finally:
        db.close()
    other = login(client, "student02", "student12345")
    r = send_heartbeat(client, other, sid, t=1)
    assert r.status_code == 403


def test_heartbeat_after_finish_rejected(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    assert submit(client, student_headers, sid, caac_payload()).status_code == 200
    r = send_heartbeat(client, student_headers, sid, t=35)
    assert r.status_code == 400


def test_abort_endpoint_with_body_token(client, student_headers, hover_mission):
    """模拟 navigator.sendBeacon：无 Authorization 头，token 放 JSON body。"""
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    token = student_headers["Authorization"].split(" ", 1)[1]
    r = client.post(f"/api/sessions/{sid}/abort", json={"token": token, "reason": "page_close"})
    assert r.status_code == 200, r.text
    detail = client.get(f"/api/sessions/{sid}", headers=student_headers)
    assert detail.json()["data"]["status"] == "aborted"


def test_abort_without_token_unauthorized(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    r = client.post(f"/api/sessions/{sid}/abort", json={})
    assert r.status_code == 401


# ---------- 懒超时清理 ----------

def test_stale_heartbeat_session_auto_aborted(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    send_heartbeat(client, student_headers, sid, t=1)
    db = SessionLocal()
    try:
        s = db.get(TrainingSession, sid)
        s.last_heartbeat_at = utcnow() - timedelta(seconds=40)
        db.commit()
    finally:
        db.close()
    r = client.get(f"/api/sessions/{sid}", headers=student_headers)
    assert r.json()["data"]["status"] == "aborted"


def test_long_idle_without_heartbeat_auto_aborted(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    db = SessionLocal()
    try:
        s = db.get(TrainingSession, sid)
        s.started_at = utcnow() - timedelta(seconds=601)
        db.commit()
    finally:
        db.close()
    r = client.get(f"/api/sessions/{sid}", headers=student_headers)
    assert r.json()["data"]["status"] == "aborted"


def test_recent_session_without_heartbeat_stays_open(client, student_headers, hover_mission):
    """选机等待等短时间无心跳不应被误杀。"""
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    r = client.get(f"/api/sessions/{sid}", headers=student_headers)
    assert r.json()["data"]["status"] == "in_progress"


# ---------- 规则 8：回放轨迹 ----------

def test_missing_tracks_rejected(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    r = submit(client, student_headers, sid, caac_payload(tracks=False))
    assert r.status_code == 400
    assert "轨迹" in r.json()["msg"]


def test_tracks_non_monotonic_rejected(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    bad = make_tracks(30, (0.8, 1.5, 0))
    bad[10]["t"], bad[11]["t"] = bad[11]["t"], bad[10]["t"]  # 制造时间倒挂
    r = submit(client, student_headers, sid, caac_payload(tracks=bad))
    assert r.status_code == 400
    assert "轨迹时间" in r.json()["msg"]


def test_tracks_end_time_mismatch_rejected(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    # 轨迹只录到 15s，却提交 30s 的成绩
    short = make_tracks(15, (0.8, 1.5, 0))
    r = submit(client, student_headers, sid, caac_payload(tracks=short))
    assert r.status_code == 400
    assert "结束时间" in r.json()["msg"]


def test_tracks_far_from_heartbeats_rejected(client, student_headers, hover_mission):
    """轨迹整体停在 10m 外，与心跳证据完全对不上。"""
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    # 轨迹 hover 在 (0.8,1.5,0) 但整体平移 z=8
    shifted = make_tracks(30, (0.8, 1.5, 8.0))
    payload = caac_payload(tracks=shifted, acc=0.8)
    # 服务端复算偏差按心跳仍为 0.8（规则5过），规则8抽查拦截
    r = submit(client, student_headers, sid, payload)
    assert r.status_code == 400
    assert "轨迹" in r.json()["msg"]


def test_tracks_minor_drift_flagged(client, student_headers, hover_mission):
    """轨迹与心跳相差 2m（硬阈值内、软阈值外）：接受但打 track_soft。"""
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    drifted = make_tracks(30, (2.8, 1.5, 0.0))  # x 偏 2m
    r = submit(client, student_headers, sid,
               caac_payload(tracks=drifted, acc=0.8))
    # 规则5：心跳复算偏差 0.8，上报 0.8 → 通过；轨迹软标记
    assert r.status_code == 200, r.text
    assert "track_soft" in r.json()["data"]["flags"]["rules"]


def test_valid_tracks_roundtrip_in_replay(client, student_headers, hover_mission):
    sid = start_session(client, student_headers, hover_mission, "octo")["id"]
    tracks = make_tracks(30, (0.8, 1.5, 0.0))
    warmup(client, student_headers, sid, 30, used_pct=42, dev=0.8)
    r = submit(client, student_headers, sid, caac_payload(tracks=tracks))
    assert r.status_code == 200, r.text
    # 列表/提交响应剥离轨迹点，仅打标记；详情接口返回完整轨迹
    assert "tracks" not in r.json()["data"]["replay"]
    assert r.json()["data"]["replay"]["has_track"] is True
    d = client.get(f"/api/sessions/{sid}", headers=student_headers).json()["data"]
    saved = d["replay"]["tracks"]
    assert len(saved) == len(tracks)
    assert saved[0]["t"] == 0
    assert saved[-1]["t"] == 30
