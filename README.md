# YS_Drone — 物流无人机飞手训练模拟器

面向物流无人机飞手的 **实践飞行 + 作业飞行** Web 训练系统。浏览器内完成飞行模拟、自动评分、成绩归档，教练/管理员可后台管理。

## 技术栈

| 层 | 选型 |
|----|------|
| 后端 | FastAPI + SQLAlchemy + Pydantic v2 |
| 数据库 | SQLite（WAL 模式） |
| 前端 | Vue3 CDN 风格原生 JS + Canvas 2D 飞行模拟 + Three.js 3D 场景（CAAC 科目） |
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

### 运行测试与 Lint

```bash
cd backend
pip install -r requirements-dev.txt
ruff check app/ tests/ migrate.py seed.py
python -m pytest tests/ -v
```

### 数据库迁移（Alembic）

`python migrate.py` 是统一迁移入口，自动识别三种库形态：空库建表、纳管前老库补列后盖章、已纳管库增量升级。模型变更后：

```bash
# 1. 准备一个停在 head 的临时库作为 autogenerate 对比基准
DB_PATH=/tmp/gen.db alembic upgrade head
# 2. 修改 app/models.py 后，生成增量迁移（只包含本次差异）
DB_PATH=/tmp/gen.db alembic revision --autogenerate -m "变更说明"
# 3. 人工核对 alembic/versions/ 下新脚本，再升级本地库
python migrate.py
alembic downgrade -1     # 需要回滚时
```

> 迁移链一经合入不可删除或改写已有 revision；修复问题请新增补丁迁移。

### 持续集成

GitHub Actions（`.github/workflows/ci.yml`）在 push/PR 时执行：ruff、空库迁移链验证（upgrade → downgrade → upgrade）、pytest、前端 JS 语法检查。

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
- **2D 飞行模拟器** 基础/航线/作业/应急类科目（`/simulator.html?mission_id=X`）
- **3D 飞行模拟器** CAAC 科目（悬停 / 自旋 / 八字），入口 `/simulator3d.html?mission_id=X`
  - 从学员端"训练科目"点"开始训练"，系统按科目类型自动跳转 2D 或 3D 模拟器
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

### 3D 模拟器专属（CAAC 科目）

- 进入后先**选择机型**，各机型操控手感与能耗不同：

  | 机型 | 特点 | 加速度 | 最高速度 | 满时限耗电 |
  |------|------|--------|----------|-----------|
  | 四旋翼物流机 | 4 轴 · 灵活 · 载重 2kg | 高 | 5 m/s | 60% |
  | 六旋翼物流机 | 6 轴 · 稳定 · 载重 5kg | 中 | 4.2 m/s | 72% |
  | 八旋翼重载机 | 8 轴 · 重载 · 载重 10kg | 低 | 3.6 m/s | 85% |

- Three.js WebGL 渲染体育场场景，第三人称跟随视角，机身/机臂按机型缩放，旋翼带动画
- HUD 下方实时显示**位置偏差**：<0.5m 绿色 / <1.5m 黄色 / 更差红色
- 科目完成条件：
  - **悬停**：保持在目标圆圈上空（水平 + 高度综合偏差 <0.5m）持续 `hold_sec`
  - **自旋**：原地旋转累计 360°，位置不飘
  - **八字悬停**：左右两目标点交替悬停各 5 秒，共 4 轮
  - **水平八字**：沿绿色 8 字航线飞行（高度 1.5m），25 秒后偏差 <1m 判定完成
- 成绩以**全程平均偏差**作为落点精度计分；超出半径 12m 围栏计碰撞并反弹；超时判定 abort
- 调试：按 `` ` `` 键开关遥控器通道调试面板（实时显示各轴原始值与映射读取值）

### 2D 模拟器规则（基础 / 航线 / 作业 / 应急科目）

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

v1 内置 8 个示例科目（后台可增删改）：

**2D 模拟器（基础/航线/作业/应急）**

1. **定点起飞与降落**（难度1）— 基础起降
2. **三航点航线穿越**（难度2）— 侧风航线
3. **货物配送任务**（难度3）— 挂载 → 投放 → 返航
4. **GPS 丢失应急返航**（难度4）— 30 秒后 GPS 丢失，靠姿态/目视返航

**3D 模拟器（CAAC 科目）**

5. **CAAC 悬停训练** — 定点悬停保持，偏差 <0.5m
6. **CAAC 自旋训练** — 原地旋转 360°，位置不飘
7. **CAAC 八字悬停** — 左右目标点交替悬停
8. **CAAC 水平八字** — 沿 8 字航线飞行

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
│   │   └── services/       # scoring / session_service / heartbeat / anti_cheat
│   ├── alembic/             # 迁移环境与 versions/ 迁移链
│   ├── alembic.ini
│   ├── migrate.py / seed.py
│   └── requirements.txt
├── frontend/
│   ├── common.css / common.js
│   ├── student/            # 学员端（index + simulator 2D/3D）
│   └── admin/              # 管理后台 SPA
├── Dockerfile / docker-compose.yml
└── scripts/deploy.sh
```

## 安全要点

- 密码 PBKDF2-HMAC-SHA256 20 万次迭代加盐
- JWT 7 天有效期，SECRET_KEY 首次启动自动生成 `.secret_key`（0600 权限）
- 登录限流双桶：同一 IP+用户名 10 次/分钟，单 IP 总量 60 次/分钟（共用出口 IP 的整班学员不会互相锁死）
- CORS 默认仅同源，需跨域时通过 `CORS_ORIGINS` 显式配置白名单
- 前端所有拼入 `innerHTML` 的动态字段统一走 `esc()` 转义，课程 Markdown 先转义再渲染
- 服务端异常只记录日志、对客户端返回通用提示；业务错误统一 `{code, msg, data}` 信封
- 安全响应头：X-Frame-Options / X-Content-Type-Options / Referrer-Policy
- 角色依赖注入：学员/教练/admin 三级权限
- 有训练记录的科目禁止删除（返回 409），避免级联破坏成绩档案
- **成绩防作弊三层证据链**：
  - 训练中每 5s 心跳上报位置/电量/累计碰撞（`POST /sessions/{id}/heartbeat`，3s 限速）
  - 提交时服务端按墙钟核对用时、校验碰撞/越线只可多报、用末帧坐标与科目目标点复算落点偏差、按机型系数校验电量下限、核对 replay 机型
  - 硬违规拒绝并提示重新训练；灰色偏差（1.5 倍容差内）接受但写入会话 `flags`（如 `acc_soft`/`battery_soft`），管理端可复核
  - CAAC 科目校验逻辑最短用时（如悬停 60s 不可能 30s 完成）；30s 无心跳的会话懒清理为 aborted；页面关闭走 sendBeacon 自动中止
- `.gitignore` 覆盖数据库、密钥、上传目录

## 后续可扩展方向

- 3D 场景扩展障碍物 / 昼夜与雨雾天气（当前为体育场基础场景）
- 飞行轨迹回放（replay JSON 已预留字段）
- 多机协同科目
- 对接民航局 UOM 合规数据上报
