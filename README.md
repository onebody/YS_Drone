# YS_Drone — 物流无人机飞手训练模拟器

面向物流无人机飞手的 **实践飞行 + 作业飞行** Web 训练系统。浏览器内完成飞行模拟、自动评分、成绩归档，教练/管理员可后台管理。

## 技术栈

| 层 | 选型 |
|----|------|
| 后端 | FastAPI + SQLAlchemy + Pydantic v2 |
| 数据库 | SQLite（WAL 模式） |
| 前端 | Vue3 CDN 风格原生 JS + Canvas 2D 飞行模拟 |
| 认证 | PBKDF2 密码哈希 + JWT(HS256) |
| 部署 | Docker + docker compose |

## 快速启动（本地开发）

```bash
cd backend
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python migrate.py && python seed.py
uvicorn app.main:app --host 0.0.0.0 --port 9211 --reload
```

打开 <http://127.0.0.1:9211/>

## Docker 部署

```bash
docker compose up -d --build
# 访问 http://<服务器IP>:9100/
```

生产部署：`bash scripts/deploy.sh`（自动备份 SQLite → 重建 → 健康检查）

## 默认账号

| 角色 | 用户名 | 密码 |
|------|--------|------|
| 管理员 | admin | admin12345 |
| 学员 | student01 | student123 |

> ⚠️ 首次部署到公网请立即修改默认密码：登录后点右上角头像 → 修改密码，或用 admin 登录后台"用户管理"重置。

## 页面入口

- **学员端** <http://host:9211/> — 登录 → 理论课程 / 训练科目 / 我的成绩
- **管理后台** <http://host:9211/admin/> — 仪表盘 / 用户 / 课程 / 科目 / 成绩批注
- **飞行模拟器** 从学员端"训练科目"点"开始训练"进入（`/simulator.html?mission_id=X`）
- **API 文档** <http://host:9211/docs>（Swagger UI，生产可关）

## 飞行模拟器操作

### 遥控器控制（推荐）

学员端 → **遥控器设置** tab：

1. 用 USB 或蓝牙把遥控器连到电脑（绝大多数 USB 遥控器会被识别为"游戏手柄"，免驱动）
2. 点"连接遥控器"激活 Gamepad API，状态变绿
3. 勾选"启用遥控器控制"
4. 在通道映射表点"识别"，把对应摇杆/拨杆推到最大 1.5 秒，系统自动捕获；或手动选类型/通道号
5. 调死区（建议 0.08~0.15）、方向反向开关
6. 保存后进入训练科目，HUD 右侧显示 🎮 已连接

默认按 Mode2 遥控器预设：左摇杆 = 油门 + 偏航，右摇杆 = 俯仰 + 横滚。

### 键盘（备用）

| 按键 | 动作 |
|------|------|
| `W` / `S` | 俯仰（前后飞） |
| `A` / `D` | 横滚（左右平移） |
| `Q` / `E` | 偏航（转向） |
| `↑` / `↓` | 油门（升降高度） |
| `Space` | 投放货物（配送任务） |

> 遥控器启用后，遥控器摇杆值非零时优先；摇杆回中（死区内）自动切回键盘，二者无缝衔接。

- 无人机需进入航点圆圈（高度差 <12m）才算到达
- 配送任务：飞到标注"投放"的航点后按空格
- 最后一个航点标注"降落"，高度降到 3m 以内自动完成
- 撞墙/撞障碍物累计碰撞次数，越界累计偏离航线次数
- 电量随油门和速度消耗，超时自动判定 abort

## 评分规则（满分 100）

| 维度 | 满分 | 规则 |
|------|------|------|
| 时间 | 30 | 越短越高；超过 time_limit 该项 0 分 |
| 落点精度 | 30 | ≤1m 满分，每多 1m 扣 5 分 |
| 碰撞 | 20 | 每次扣 10 分 |
| 越线 | 10 | 每次扣 2 分 |
| 电量 | 10 | 剩余电量比例 ×10 |
| 航点 | -10 | 未到航点按比例扣分 |

## 训练科目

v1 内置 4 个示例科目（后台可增删改）：

1. **定点起飞与降落**（难度1）— 基础起降
2. **三航点航线穿越**（难度2）— 侧风航线
3. **货物配送任务**（难度3）— 挂载 → 投放 → 返航
4. **GPS 丢失应急返航**（难度4）— 30 秒后 GPS 丢失，靠姿态/目视返航

## 目录结构

```
YS_Drone/
├── REQUIREMENTS.md          # 需求规格（开发基准）
├── README.md                # 本文件
├── backend/
│   ├── app/
│   │   ├── config.py        # 环境变量收口
│   │   ├── database.py      # SQLite WAL
│   │   ├── models.py        # SQLAlchemy 模型
│   │   ├── schemas.py       # Pydantic
│   │   ├── security.py     # 密码哈希/JWT/密钥
│   │   ├── deps.py          # 角色依赖/限流
│   │   ├── main.py          # FastAPI 入口
│   │   ├── routers/         # auth/users/courses/missions/sessions
│   │   └── services/       # scoring / session_service
│   ├── migrate.py / seed.py
│   └── requirements.txt
├── frontend/
│   ├── common.css / common.js
│   ├── student/            # 学员端（index + simulator）
│   └── admin/              # 管理后台 SPA
├── Dockerfile / docker-compose.yml
└── scripts/deploy.sh
```

## 安全要点

- 密码 PBKDF2-HMAC-SHA256 20 万次迭代加盐
- JWT 7 天有效期，SECRET_KEY 首次启动自动生成 `.secret_key`（0600 权限）
- 登录接口内存限流 10 次/分钟
- 安全响应头：X-Frame-Options / X-Content-Type-Options / Referrer-Policy
- 角色依赖注入：学员/教练/admin 三级权限
- `.gitignore` 覆盖数据库、密钥、上传目录

## 后续可扩展方向

- 接入 Three.js 3D 场景（当前为 2D 俯视）
- 真实遥控器（Web Gamepad API）支持
- 飞行轨迹回放（replay JSON 已预留字段）
- 多机协同、夜间/雨雾天气场景
- 对接民航局 UOM 合规数据上报
