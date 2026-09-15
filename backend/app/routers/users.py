"""用户管理（admin）。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_role
from ..models import User
from ..schemas import ApiResp, UserCreateIn, UserOut, UserUpdateIn, ResetPasswordIn
from ..security import hash_password

router = APIRouter(prefix="/admin/users", tags=["users"])


@router.get("", response_model=ApiResp)
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    users = db.query(User).order_by(User.id.desc()).all()
    return ApiResp(data=[UserOut.model_validate(u).model_dump() for u in users])


@router.post("", response_model=ApiResp)
def create_user(
    payload: UserCreateIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    if db.query(User).filter(User.username == payload.username).first():
        raise HTTPException(status_code=400, detail="用户名已存在")
    u = User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=payload.role,
        nickname=payload.nickname or payload.username,
        phone=payload.phone,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return ApiResp(data=UserOut.model_validate(u).model_dump())


@router.patch("/{uid}", response_model=ApiResp)
def update_user(
    uid: int,
    payload: UserUpdateIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(status_code=404, detail="用户不存在")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(u, k, v)
    db.commit()
    db.refresh(u)
    return ApiResp(data=UserOut.model_validate(u).model_dump())


@router.post("/{uid}/reset-password", response_model=ApiResp)
def reset_password(
    uid: int,
    payload: ResetPasswordIn,
    db: Session = Depends(get_db),
    _: User = Depends(require_role("admin")),
):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(status_code=404, detail="用户不存在")
    u.password_hash = hash_password(payload.new_password)
    db.commit()
    return ApiResp()
