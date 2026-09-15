#!/usr/bin/env bash
# 部署脚本：本地构建 → 备份 SQLite → 拉新代码 → 重建容器 → 健康检查
set -euo pipefail

cd "$(dirname "$0")/.."
APP_NAME="ys-drone"

echo "==> [1/5] 备份数据库"
if [ -f backend/data/trainer.db ]; then
    mkdir -p backend/.backups
    BK="backend/.backups/trainer_$(date +%Y%m%d_%H%M%S).db"
    sqlite3 backend/data/trainer.db ".backup '$BK'"
    echo "    备份到 $BK"
else
    echo "    （首次部署，无数据库）"
fi

echo "==> [2/5] 构建镜像"
docker compose build

echo "==> [3/5] 停止旧容器"
docker compose down || true

echo "==> [4/5] 启动新容器"
docker compose up -d

echo "==> [5/5] 健康检查"
for i in $(seq 1 30); do
    if curl -sf http://localhost:9100/api/health > /dev/null; then
        echo "    ✅ 服务已就绪"
        docker compose ps
        exit 0
    fi
    sleep 2
done
echo "    ❌ 健康检查超时"
docker compose logs --tail=50
exit 1
