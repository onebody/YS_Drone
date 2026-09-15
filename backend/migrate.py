"""启动前迁移入口：建表 + 种子数据。v1 用 create_all，后续 schema 变更走 Alembic。"""
from app.database import Base, engine
from app import models  # noqa: F401  注册模型


def run():
    Base.metadata.create_all(bind=engine)
    print("[migrate] tables ready")


if __name__ == "__main__":
    run()
