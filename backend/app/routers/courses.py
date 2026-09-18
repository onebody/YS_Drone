"""课程路由。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_role, get_current_user
from ..models import Course, User
from ..schemas import ApiResp, CourseIn

router = APIRouter(tags=["courses"])


@router.get("/courses", response_model=ApiResp)
def list_courses(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(Course)
    if user.role == "student":
        q = q.filter(Course.is_published == True)  # noqa: E712
    items = q.order_by(Course.sort_order, Course.id.desc()).all()
    return ApiResp(data=[
        {"id": c.id, "title": c.title, "category": c.category, "summary": c.summary,
         "cover_color": c.cover_color, "is_published": c.is_published,
         "updated_at": c.updated_at.isoformat() if c.updated_at else None}
        for c in items
    ])


@router.get("/courses/{cid}", response_model=ApiResp)
def get_course(cid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = db.get(Course, cid)
    if not c:
        raise HTTPException(status_code=404, detail="课程不存在")
    if user.role == "student" and not c.is_published:
        raise HTTPException(status_code=404, detail="课程不存在")
    return ApiResp(data={
        "id": c.id, "title": c.title, "category": c.category, "summary": c.summary,
        "body": c.body, "cover_color": c.cover_color,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    })


@router.post("/admin/courses", response_model=ApiResp)
def create_course(payload: CourseIn, db: Session = Depends(get_db),
                  _: User = Depends(require_role("admin"))):
    c = Course(**payload.model_dump())
    db.add(c)
    db.commit()
    db.refresh(c)
    return ApiResp(data={"id": c.id})


@router.patch("/admin/courses/{cid}", response_model=ApiResp)
def update_course(cid: int, payload: CourseIn, db: Session = Depends(get_db),
                  _: User = Depends(require_role("admin"))):
    c = db.get(Course, cid)
    if not c:
        raise HTTPException(status_code=404, detail="课程不存在")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    db.commit()
    return ApiResp()


@router.delete("/admin/courses/{cid}", response_model=ApiResp)
def delete_course(cid: int, db: Session = Depends(get_db),
                  _: User = Depends(require_role("admin"))):
    c = db.get(Course, cid)
    if not c:
        raise HTTPException(status_code=404, detail="课程不存在")
    db.delete(c)
    db.commit()
    return ApiResp()
