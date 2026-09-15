"""训练会话路由。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_role
from ..models import TrainingSession, User
from ..schemas import ApiResp, FeedbackIn, SessionStartIn, SessionSubmitIn
from ..services.session_service import start_session, submit_session

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _row(s: TrainingSession) -> dict:
    return {
        "id": s.id,
        "user_id": s.user_id,
        "username": s.user.username if s.user else "",
        "nickname": s.user.nickname if s.user else "",
        "mission_id": s.mission_id,
        "mission_name": s.mission.name if s.mission else "",
        "mission_type": s.mission.mission_type if s.mission else "",
        "status": s.status,
        "drone_model": s.drone_model,
        "score": s.score,
        "duration_sec": s.duration_sec,
        "landing_accuracy_m": s.landing_accuracy_m,
        "collisions": s.collisions,
        "off_path_count": s.off_path_count,
        "battery_used_pct": s.battery_used_pct,
        "waypoints_reached": s.waypoints_reached,
        "waypoints_total": s.waypoints_total,
        "feedback": s.feedback,
        "replay": s.replay,
        "started_at": s.started_at.isoformat() if s.started_at else None,
        "finished_at": s.finished_at.isoformat() if s.finished_at else None,
    }


@router.post("/start", response_model=ApiResp)
def start(payload: SessionStartIn, db: Session = Depends(get_db),
          user: User = Depends(get_current_user)):
    s = start_session(db, user, payload.mission_id, payload.drone_model)
    return ApiResp(data=_row(s))


@router.post("/{sid}/submit", response_model=ApiResp)
def submit(sid: int, payload: SessionSubmitIn, db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    s = submit_session(db, user, sid, payload)
    return ApiResp(data=_row(s))


@router.get("/mine", response_model=ApiResp)
def my_sessions(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    items = (db.query(TrainingSession)
             .filter(TrainingSession.user_id == user.id)
             .order_by(TrainingSession.id.desc()).limit(100).all())
    return ApiResp(data=[_row(s) for s in items])


@router.get("", response_model=ApiResp)
def list_all(
    user_id: int | None = None,
    mission_id: int | None = None,
    db: Session = Depends(get_db),
    _: User = Depends(require_role("admin", "coach")),
):
    q = db.query(TrainingSession)
    if user_id:
        q = q.filter(TrainingSession.user_id == user_id)
    if mission_id:
        q = q.filter(TrainingSession.mission_id == mission_id)
    items = q.order_by(TrainingSession.id.desc()).limit(200).all()
    return ApiResp(data=[_row(s) for s in items])


@router.get("/{sid}", response_model=ApiResp)
def detail(sid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    s = db.get(TrainingSession, sid)
    if not s:
        raise HTTPException(status_code=404, detail="记录不存在")
    if user.role == "student" and s.user_id != user.id:
        raise HTTPException(status_code=403, detail="只能查看自己的记录")
    return ApiResp(data=_row(s))


@router.post("/{sid}/feedback", response_model=ApiResp)
def feedback(sid: int, payload: FeedbackIn, db: Session = Depends(get_db),
             _: User = Depends(require_role("admin", "coach"))):
    s = db.get(TrainingSession, sid)
    if not s:
        raise HTTPException(status_code=404, detail="记录不存在")
    s.feedback = payload.feedback
    db.commit()
    return ApiResp()
