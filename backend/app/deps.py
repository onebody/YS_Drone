"""FastAPI 依赖：当前用户、角色校验、登录限流。"""
from collections import defaultdict, deque
from time import time
from typing import Callable

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from .database import get_db
from .models import User
from .security import decode_token

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    cred: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if cred is None or not cred.credentials:
        raise HTTPException(status_code=401, detail="未登录")
    payload = decode_token(cred.credentials)
    if not payload:
        raise HTTPException(status_code=401, detail="登录已过期，请重新登录")
    user = db.get(User, int(payload.get("sub", 0)))
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="账号不存在或已禁用")
    return user


def require_role(*roles: str) -> Callable:
    def _check(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="权限不足")
        return user
    return _check


# ---------- 登录限流（内存令牌桶） ----------
_WINDOW_SEC = 60
_PER_ACCOUNT = 10   # 同一 IP + 同一用户名
_PER_IP = 60        # 同一 IP 总量，防用户名轰炸绕过

_hits: dict[str, deque] = defaultdict(deque)


def _allow(key: str, limit: int, now: float) -> bool:
    q = _hits[key]
    while q and now - q[0] > _WINDOW_SEC:
        q.popleft()
    if len(q) >= limit:
        return False
    q.append(now)
    return True


def _prune(now: float) -> None:
    stale = [k for k, q in _hits.items() if not q or now - q[-1] > _WINDOW_SEC]
    for k in stale:
        del _hits[k]


def rate_limit_login(request: Request, username: str) -> None:
    ip = request.client.host if request.client else "unknown"
    now = time()
    if len(_hits) > 5000:
        _prune(now)
    account_ok = _allow(f"a|{ip}|{username}", _PER_ACCOUNT, now)
    ip_ok = _allow(f"i|{ip}", _PER_IP, now)
    if not (account_ok and ip_ok):
        raise HTTPException(status_code=429, detail="尝试过于频繁，请 1 分钟后再试")
