"""训练科目路由。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_role
from ..models import TrainingMission, TrainingSession, User
from ..schemas import ApiResp, MissionIn

router = APIRouter(tags=["missions"])


def _to_dict(m: TrainingMission) -> dict:
    return {
        "id": m.id, "name": m.name, "mission_type": m.mission_type,
        "difficulty": m.difficulty, "description": m.description,
        "scene": m.scene, "waypoints": m.waypoints,
        "scoring_rules": m.scoring_rules, "time_limit_sec": m.time_limit_sec,
        "cargo_capacity_kg": m.cargo_capacity_kg, "is_published": m.is_published,
    }


@router.get("/missions", response_model=ApiResp)
def list_missions(
    mission_type: str | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(TrainingMission)
    if user.role == "student":
        q = q.filter(TrainingMission.is_published == True)  # noqa: E712
    if mission_type:
        q = q.filter(TrainingMission.mission_type == mission_type)
    items = q.order_by(TrainingMission.difficulty, TrainingMission.id.desc()).all()
    return ApiResp(data=[
        {"id": m.id, "name": m.name, "mission_type": m.mission_type,
         "difficulty": m.difficulty, "description": m.description,
         "time_limit_sec": m.time_limit_sec,
         "cargo_capacity_kg": m.cargo_capacity_kg,
         "waypoints_count": len(m.waypoints or [])}
        for m in items
    ])


@router.get("/missions/{mid}", response_model=ApiResp)
def get_mission(mid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    m = db.get(TrainingMission, mid)
    if not m:
        raise HTTPException(status_code=404, detail="科目不存在")
    if user.role == "student" and not m.is_published:
        raise HTTPException(status_code=404, detail="科目不存在")
    return ApiResp(data=_to_dict(m))


@router.post("/admin/missions", response_model=ApiResp)
def create_mission(payload: MissionIn, db: Session = Depends(get_db),
                   _: User = Depends(require_role("admin"))):
    m = TrainingMission(**payload.model_dump())
    db.add(m)
    db.commit()
    db.refresh(m)
    return ApiResp(data={"id": m.id})


@router.patch("/admin/missions/{mid}", response_model=ApiResp)
def update_mission(mid: int, payload: MissionIn, db: Session = Depends(get_db),
                   _: User = Depends(require_role("admin"))):
    m = db.get(TrainingMission, mid)
    if not m:
        raise HTTPException(status_code=404, detail="科目不存在")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(m, k, v)
    db.commit()
    return ApiResp()


@router.delete("/admin/missions/{mid}", response_model=ApiResp)
def delete_mission(mid: int, db: Session = Depends(get_db),
                   _: User = Depends(require_role("admin"))):
    m = db.get(TrainingMission, mid)
    if not m:
        raise HTTPException(status_code=404, detail="科目不存在")
    used = (db.query(func.count(TrainingSession.id))
            .filter(TrainingSession.mission_id == mid).scalar())
    if used:
        raise HTTPException(status_code=409,
                            detail=f"该科目已有 {used} 条训练记录，请改为下架而非删除")
    db.delete(m)
    db.commit()
    return ApiResp()
