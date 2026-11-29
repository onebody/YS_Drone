"""启动前迁移入口（容器 CMD 与本地开发均执行此脚本）。

三种数据库形态：
1. 全新空库：alembic upgrade head，由 baseline 建全部表
2. Alembic 纳管前的老库（有业务表、无 alembic_version）：幂等补齐历史欠列后 stamp head
3. 已纳管库：alembic upgrade head 应用增量迁移
"""
import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.config import settings
from app.database import engine
from app import models  # noqa: F401  注册模型，供未来 autogenerate 使用

_BASE_DIR = Path(__file__).resolve().parent

# 纳管前靠手工 ALTER 补过的列（仅用于把老库补到 baseline 等价状态，新迁移不再加这里）
_LEGACY_SESSION_COLUMNS = [
    ("last_heartbeat_at", "DATETIME"),
    ("heartbeat_count", "INTEGER DEFAULT 0"),
    ("server_duration_sec", "INTEGER"),
    ("flags", "JSON"),
]


def _alembic_cfg() -> Config:
    cfg = Config(str(_BASE_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BASE_DIR / "alembic"))
    return cfg


def _table_names() -> set[str]:
    return set(inspect(engine).get_table_names())


def _ensure_legacy_columns(tables: set[str]) -> None:
    """把纳管前的老库补到 baseline 等价状态。"""
    if "training_sessions" not in tables:
        return
    existing = {c["name"] for c in inspect(engine).get_columns("training_sessions")}
    missing = [(n, ddl) for n, ddl in _LEGACY_SESSION_COLUMNS if n not in existing]
    if not missing:
        return
    conn = sqlite3.connect(settings.DB_PATH)
    try:
        for name, ddl in missing:
            conn.execute(f"ALTER TABLE training_sessions ADD COLUMN {name} {ddl}")
        conn.commit()
        print(f"[migrate] legacy columns added: {[n for n, _ in missing]}")
    finally:
        conn.close()


def run() -> None:
    tables = _table_names()

    if not tables:
        # 形态 1：全新空库 → 迁移链建表（连接 SQLite 时自动创建库文件）
        command.upgrade(_alembic_cfg(), "head")
        print("[migrate] fresh database upgraded to head")
    elif "alembic_version" not in tables:
        # 形态 2：纳管前的老库 → 补齐欠列后盖章，自本次起由 Alembic 接管
        _ensure_legacy_columns(tables)
        command.stamp(_alembic_cfg(), "head")
        print("[migrate] legacy database stamped at head")
    else:
        # 形态 3：已纳管 → 增量升级
        command.upgrade(_alembic_cfg(), "head")
        print("[migrate] upgraded to head")


if __name__ == "__main__":
    run()
