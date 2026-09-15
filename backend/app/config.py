"""全局配置：所有环境变量在此收口。"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/


def _load_dotenv() -> None:
    """轻量 .env 加载（不依赖 python-dotenv）。"""
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()


class Settings:
    # 基础
    APP_NAME: str = "YS_Drone Trainer"
    HOST: str = os.getenv("HOST", "0.0.0.0")
    PORT: int = int(os.getenv("PORT", "8000"))

    # 数据库
    DB_PATH: str = os.getenv("DB_PATH", str(BASE_DIR / "data" / "trainer.db"))

    # JWT
    JWT_ALG: str = "HS256"
    JWT_EXPIRE_DAYS: int = int(os.getenv("JWT_EXPIRE_DAYS", "7"))

    # 安全：密钥文件
    SECRET_KEY_FILE: str = os.getenv("SECRET_KEY_FILE", str(BASE_DIR / ".secret_key"))

    # 上传（预留）
    UPLOAD_DIR: str = os.getenv("UPLOAD_DIR", str(BASE_DIR / "data" / "uploads"))
    MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", "5"))

    # CORS：逗号分隔白名单，空表示仅同源
    CORS_ORIGINS: str = os.getenv("CORS_ORIGINS", "")

    # 前端静态目录
    FRONTEND_DIR: str = os.getenv(
        "FRONTEND_DIR", str(BASE_DIR.parent / "frontend")
    )

    # 启动默认管理员（仅首次 seed 时使用）
    DEFAULT_ADMIN_USER: str = os.getenv("DEFAULT_ADMIN_USER", "admin")
    DEFAULT_ADMIN_PASS: str = os.getenv("DEFAULT_ADMIN_PASS", "admin12345")

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.DB_PATH}"

    @property
    def cors_origin_list(self) -> list[str]:
        if not self.CORS_ORIGINS:
            return []
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


settings = Settings()

# 确保数据目录存在
Path(settings.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
