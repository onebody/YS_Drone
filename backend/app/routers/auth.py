"""认证路由。"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, rate_limit_login
from ..models import User
from ..schemas import (
    ApiResp, ChangePasswordIn, LoginIn, LoginOut, UserOut,
)
from ..security import create_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=ApiResp)
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    rate_limit_login(request, payload.username)
    user = db.query(User).filter(User.username == payload.username).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="账号已禁用")

    user.last_login_at = datetime.utcnow()
    db.commit()

    token = create_token(user.id, user.role)
    return ApiResp(data=LoginOut(token=token, user=UserOut.model_validate(user)).model_dump())


@router.get("/me", response_model=ApiResp)
def me(user: User = Depends(get_current_user)):
    return ApiResp(data=UserOut.model_validate(user).model_dump())


@router.post("/change-password", response_model=ApiResp)
def change_password(
    payload: ChangePasswordIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.old_password, user.password_hash):
        raise HTTPException(status_code=400, detail="原密码错误")
    user.password_hash = hash_password(payload.new_password)
    db.commit()
    return ApiResp()
