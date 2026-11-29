"""训练会话业务逻辑：开始 / 心跳 / 提交 / 中止。"""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import TrainingMission, TrainingSession, User, utcnow
from ..schemas import HeartbeatIn, SessionSubmitIn
from . import heartbeat as hb
from .anti_cheat import validate_submission
from .scoring import ScoreInput, calc_score

# 无任何心跳的会话绝对超时（覆盖选机等待等页面停留）
_NO_HEARTBEAT_TIMEOUT_SEC = 600


def start_session(db: Session, user: User, mission_id: int, drone_model: str = "quad") -> TrainingSession:
    mission = db.get(TrainingMission, mission_id)
    if not mission or not mission.is_published:
        raise HTTPException(status_code=404, detail="科目不存在或未发布")

    s = TrainingSession(
        user_id=user.id,
        mission_id=mission.id,
        drone_model=drone_model or "quad",
        status="in_progress",
        waypoints_total=len(mission.waypoints or []),
    )
    db.add(s)
    db.commit()
    db.refresh(s)
    return s


def record_heartbeat(db: Session, user: User, session_id: int, data: HeartbeatIn) -> dict:
    s = db.get(TrainingSession, session_id)
    if not s:
        raise HTTPException(status_code=404, detail="记录不存在")
    if s.user_id != user.id:
        raise HTTPException(status_code=403, detail="只能上报自己的训练记录")
    if s.status != "in_progress":
        raise HTTPException(status_code=400, detail="该训练已结束")

    frame = hb.Frame(
        t=data.t,
        x=data.pos.x, y=data.pos.y, z=data.pos.z,
        battery=data.battery,
        collisions=data.collisions,
        off_path=data.off_path,
        recv_ts=hb.now_monotonic(),
    )
    if not hb.store.add(session_id, frame):
        raise HTTPException(status_code=429, detail="心跳过于频繁")

    s.last_heartbeat_at = utcnow()
    s.heartbeat_count = (s.heartbeat_count or 0) + 1
    db.commit()
    return {"count": s.heartbeat_count, "t": data.t}


def abort_session(db: Session, user: User, session_id: int) -> None:
    s = db.get(TrainingSession, session_id)
    if not s:
        raise HTTPException(status_code=404, detail="记录不存在")
    if s.user_id != user.id:
        raise HTTPException(status_code=403, detail="只能中止自己的训练记录")
    if s.status == "in_progress":
        s.status = "aborted"
        s.finished_at = utcnow()
        db.commit()
    hb.store.drop(session_id)


def close_stale_sessions(db: Session) -> int:
    """懒清理：查询/提交时把超时无心跳的进行中会话置为 aborted。返回关闭条数。"""
    now = utcnow()
    stale_ids = []
    rows = db.query(TrainingSession).filter(TrainingSession.status == "in_progress").all()
    for s in rows:
        last = s.last_heartbeat_at
        if last:
            timeout = (now - last).total_seconds() > hb.HEARTBEAT_TIMEOUT_SEC
        else:
            timeout = (now - s.started_at).total_seconds() > _NO_HEARTBEAT_TIMEOUT_SEC
        if timeout:
            s.status = "aborted"
            s.finished_at = now
            stale_ids.append(s.id)
    if stale_ids:
        db.commit()
    return len(stale_ids)


def submit_session(db: Session, user: User, session_id: int, data: SessionSubmitIn) -> TrainingSession:
    close_stale_sessions(db)

    s = db.get(TrainingSession, session_id)
    if not s:
        raise HTTPException(status_code=404, detail="记录不存在")
    if s.user_id != user.id and user.role == "student":
        raise HTTPException(status_code=403, detail="只能提交自己的记录")
    if s.status != "in_progress":
        raise HTTPException(status_code=400, detail="该记录已结束，不能重复提交")

    mission = db.get(TrainingMission, s.mission_id)
    rules = mission.scoring_rules or {}
    standard_sec = int(rules.get("standard_sec", max(60, mission.time_limit_sec // 2)))

    s.duration_sec = data.duration_sec
    s.landing_accuracy_m = data.landing_accuracy_m
    s.collisions = data.collisions
    s.off_path_count = data.off_path_count
    s.battery_used_pct = data.battery_used_pct
    s.waypoints_reached = data.waypoints_reached
    s.waypoints_total = data.waypoints_total or s.waypoints_total
    s.replay = data.replay
    s.finished_at = utcnow()
    s.server_duration_sec = max(
        0, int((s.finished_at - s.started_at).total_seconds())
    )

    if data.aborted:
        s.status = "aborted"
        s.score = 0
    else:
        trace = hb.store.get(session_id)
        result_check = validate_submission(
            mission, s, data, trace, wall_now=hb.now_monotonic()
        )
        result = calc_score(ScoreInput(
            duration_sec=data.duration_sec,
            time_limit_sec=mission.time_limit_sec,
            standard_sec=standard_sec,
            landing_accuracy_m=data.landing_accuracy_m,
            collisions=data.collisions,
            off_path_count=data.off_path_count,
            battery_used_pct=data.battery_used_pct,
            waypoints_reached=data.waypoints_reached,
            waypoints_total=data.waypoints_total or len(mission.waypoints or []),
        ))
        s.status = "completed"
        s.score = result.score
        s.flags = {"rules": result_check.flags, "detail": result_check.detail} \
            if result_check.flags else None

    db.commit()
    hb.store.drop(session_id)
    db.refresh(s)
    return s
