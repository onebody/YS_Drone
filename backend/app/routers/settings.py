"""用户个人设置：遥控器通道映射等。"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import User, UserSetting
from ..schemas import ApiResp, RemoteConfigIn

router = APIRouter(prefix="/settings", tags=["settings"])


# 默认遥控器配置（普通 Mode2 遥控器：左摇杆=油门+偏航，右摇杆=俯仰+横滚）
DEFAULT_REMOTE = {
    "enabled": False,
    "device_name": "",
    "keyboard_fallback": True,
    "channels": {
        "throttle": {"type": "axis", "index": 1, "invert": True, "deadzone": 0.08},
        "pitch":    {"type": "axis", "index": 3, "invert": True, "deadzone": 0.08},
        "roll":     {"type": "axis", "index": 2, "invert": False, "deadzone": 0.08},
        "yaw":      {"type": "axis", "index": 0, "invert": False, "deadzone": 0.08},
        "deliver":  {"type": "button", "index": 0, "invert": False, "deadzone": 0},
    },
}


def _normalize(cfg: dict) -> dict:
    """合并默认值，保证字段完整。"""
    out = dict(DEFAULT_REMOTE)
    out.update(cfg or {})
    ch = dict(DEFAULT_REMOTE["channels"])
    ch.update((cfg or {}).get("channels") or {})
    out["channels"] = ch
    return out


@router.get("/remote", response_model=ApiResp)
def get_remote(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    s = db.query(UserSetting).filter(UserSetting.user_id == user.id).first()
    return ApiResp(data=_normalize(s.remote_config if s else {}))


@router.put("/remote", response_model=ApiResp)
def put_remote(payload: RemoteConfigIn, db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    cfg = _normalize(payload.model_dump())
    s = db.query(UserSetting).filter(UserSetting.user_id == user.id).first()
    if not s:
        s = UserSetting(user_id=user.id, remote_config=cfg)
        db.add(s)
    else:
        s.remote_config = cfg
    db.commit()
    return ApiResp(data=cfg)
