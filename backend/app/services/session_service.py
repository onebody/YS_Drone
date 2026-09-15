"""训练会话业务逻辑：开始 / 提交。"""
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import TrainingMission, TrainingSession, User
from ..schemas import SessionSubmitIn
from .scoring import ScoreInput, calc_score


def start_session(db: Session, user: User, mission_id: int, drone_model: str = "quad") -> TrainingSession:
    mission = db.get(TrainingMission, mission_id)
    if not mission or not mission.is_published:
        raise HTTPException(status_code=404, detail="科目不存在或未发布")

    s = Session = TrainingSession(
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


def submit_session(db: Session, user: User, session_id: int, data: SessionSubmitIn) -> TrainingSession:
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

    if data.aborted:
        s.status = "aborted"
        s.score = 0
    else:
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

    s.duration_sec = data.duration_sec
    s.landing_accuracy_m = data.landing_accuracy_m
    s.collisions = data.collisions
    s.off_path_count = data.off_path_count
    s.battery_used_pct = data.battery_used_pct
    s.waypoints_reached = data.waypoints_reached
    s.waypoints_total = data.waypoints_total or s.waypoints_total
    s.replay = data.replay
    s.finished_at = datetime.utcnow()

    db.commit()
    db.refresh(s)
    return s
