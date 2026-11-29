"""训练会话路由。"""
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_role
from ..models import TrainingSession, User
from ..schemas import (
    AbortIn, ApiResp, FeedbackIn, HeartbeatIn, SessionStartIn, SessionSubmitIn,
)
from ..security import decode_token
from ..services.session_service import (
    abort_session, close_stale_sessions, record_heartbeat, start_session,
    submit_session,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _row(s: TrainingSession, full: bool = False) -> dict:
    # 列表/提交响应中剥离体积较大的轨迹点，仅保留 has_track 标记；详情接口返回完整轨迹
    replay = s.replay if isinstance(s.replay, dict) else {}
    if not full and isinstance(replay.get("tracks"), list):
        replay = {k: v for k, v in replay.items() if k != "tracks"}
        replay["has_track"] = True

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
        "replay": replay,
        "heartbeat_count": s.heartbeat_count or 0,
        "server_duration_sec": s.server_duration_sec,
        "flags": s.flags,
        "started_at": s.started_at.isoformat() if s.started_at else None,
        "finished_at": s.finished_at.isoformat() if s.finished_at else None,
    }


def _user_from_header_or_body(
    payload: AbortIn,
    authorization: str | None,
    db: Session,
) -> User:
    """sendBeacon 无法带 Authorization 头时，允许 token 放在 JSON body。"""
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token and payload.token:
        token = payload.token.strip()
    if not token:
        raise HTTPException(status_code=401, detail="未登录")
    claims = decode_token(token)
    if not claims:
        raise HTTPException(status_code=401, detail="登录已过期，请重新训练")
    user = db.get(User, int(claims.get("sub", 0)))
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="账号不存在或已禁用")
    return user


@router.post("/start", response_model=ApiResp)
def start(payload: SessionStartIn, db: Session = Depends(get_db),
          user: User = Depends(get_current_user)):
    s = start_session(db, user, payload.mission_id, payload.drone_model)
    return ApiResp(data=_row(s))


@router.post("/{sid}/heartbeat", response_model=ApiResp)
def heartbeat(sid: int, payload: HeartbeatIn, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    data = record_heartbeat(db, user, sid, payload)
    return ApiResp(data=data)


@router.post("/{sid}/abort", response_model=ApiResp)
def abort(sid: int, payload: AbortIn = AbortIn(),
          authorization: str | None = Header(default=None),
          db: Session = Depends(get_db)):
    user = _user_from_header_or_body(payload, authorization, db)
    abort_session(db, user, sid)
    return ApiResp()


@router.post("/{sid}/submit", response_model=ApiResp)
def submit(sid: int, payload: SessionSubmitIn, db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    s = submit_session(db, user, sid, payload)
    return ApiResp(data=_row(s))


@router.get("/mine", response_model=ApiResp)
def my_sessions(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    close_stale_sessions(db)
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
    close_stale_sessions(db)
    q = db.query(TrainingSession)
    if user_id:
        q = q.filter(TrainingSession.user_id == user_id)
    if mission_id:
        q = q.filter(TrainingSession.mission_id == mission_id)
    items = q.order_by(TrainingSession.id.desc()).limit(200).all()
    return ApiResp(data=[_row(s) for s in items])


@router.get("/{sid}", response_model=ApiResp)
def detail(sid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    close_stale_sessions(db)
    s = db.get(TrainingSession, sid)
    if not s:
        raise HTTPException(status_code=404, detail="记录不存在")
    if user.role == "student" and s.user_id != user.id:
        raise HTTPException(status_code=403, detail="只能查看自己的记录")
    return ApiResp(data=_row(s, full=True))


@router.post("/{sid}/feedback", response_model=ApiResp)
def feedback(sid: int, payload: FeedbackIn, db: Session = Depends(get_db),
             _: User = Depends(require_role("admin", "coach"))):
    s = db.get(TrainingSession, sid)
    if not s:
        raise HTTPException(status_code=404, detail="记录不存在")
    s.feedback = payload.feedback
    db.commit()
    return ApiResp()
