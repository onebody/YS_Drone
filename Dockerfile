FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends sqlite3 \
    && rm -rf /var/lib/apt/lists/*

# Python 依赖
COPY backend/requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt

# 代码
COPY backend /app/backend
COPY frontend /app/frontend

WORKDIR /app/backend

# 数据目录
RUN mkdir -p /app/backend/data/uploads

# 非 root 用户
RUN useradd -m appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

CMD ["sh", "-c", "python migrate.py && python seed.py && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
