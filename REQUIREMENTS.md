# 物流无人机飞手训练模拟器 — 需求规格

> 代号 YS_Drone（YunShu Drone Trainer）
> 技术栈：FastAPI + SQLAlchemy + SQLite(WAL) + Vue3(CDN) + JWT + Docker

## 1. 业务定位

面向物流无人机（多旋翼/复合翼支线物流）飞手的**实践飞行 + 作业飞行**训练平台。
Web 端浏览器内运行飞行模拟，不依赖外部物理遥控器；学员完成训练后自动评分归档，教练/管理员可查看与管理。

### 角色

| 角色 | 说明 |
|------|------|
| admin | 管理员：用户管理、课程/科目管理、全部成绩查看 |
| coach | 教练：查看所带学员成绩、批注反馈（v1 与 admin 同权，预留角色字段） |
| student | 学员：学习课程、进入训练、查看个人成绩 |

### 训练科目分类（mission_type）

1. **basic_takeoff** 基础起降：定点起飞 → 悬停 N 秒 → 定点降落
2. **basic_hover** 悬停定点：受侧风扰动下保持位置
3. **route_navigation** 航线飞行：按航点依次穿越
4. **cargo_delivery** 作业配送：挂载货物 → 飞至投放点 → 定点投放 → 返航
5. **emergency_gps_loss** 应急处置：GPS 丢失，靠姿态/目视返航
6. **emergency_wind** 应急处置：强风切变下稳定航线

## 2. 数据模型（核心表）

### users
- id, username(唯一), password_hash, role(admin/coach/student), nickname, phone
- created_at, last_login_at, is_active

### courses（理论课件）
- id, title, category, summary, body(Markdown), cover_color, sort_order, is_published
- created_at, updated_at

### training_missions（训练科目）
- id, name, mission_type, difficulty(1-5), description
- scene（场景参数 JSON：边界、建筑物、风向风速、时间/光照）
- waypoints（航点 JSON：[{x,y,alt,radius,action}]）
- scoring_rules（评分权重 JSON：time/accuracy/collision/off_path/fuel）
- time_limit_sec, cargo_capacity_kg, is_published
- created_at, updated_at

### training_sessions（训练记录）
- id, user_id, mission_id
- status(in_progress / completed / aborted)
- score(0-100), duration_sec
- landing_accuracy_m（落点偏差）
- collisions（碰撞次数）, off_path_count（越线次数）
- battery_used_pct, waypoints_reached, waypoints_total
- feedback（教练批注）
- replay（关键事件 JSON 轨迹摘要，用于复盘）
- started_at, finished_at

## 3. API 契约

前缀 `/api`，统一返回 `{code, msg, data}`。

### 认证
- POST /api/auth/login            {username,password} → {token, user}
- GET  /api/auth/me               当前用户
- POST /api/auth/change-password  {old,new}

### 用户（admin）
- GET    /api/admin/users
- POST   /api/admin/users         {username,password,role,nickname,phone}
- PATCH  /api/admin/users/{id}
- POST   /api/admin/users/{id}/reset-password

### 课程
- GET   /api/courses              （student 仅见已发布）
- GET   /api/courses/{id}
- POST  /api/admin/courses
- PATCH /api/admin/courses/{id}
- DELETE /api/admin/courses/{id}

### 训练科目
- GET   /api/missions             （student 仅见已发布 + 可按 type 筛选）
- GET   /api/missions/{id}
- POST  /api/admin/missions
- PATCH /api/admin/missions/{id}
- DELETE /api/admin/missions/{id}

### 训练会话
- POST /api/sessions/start        {mission_id} → 创建进行中会话
- POST /api/sessions/{id}/submit  {duration_sec, accuracy, collisions, off_path, battery_used, waypoints_reached, replay} → 计算分数并归档
- GET  /api/sessions/mine         （student 个人历史）
- GET  /api/sessions              （admin 全部，支持 user_id / mission_id 筛选）
- GET  /api/sessions/{id}
- POST /api/sessions/{id}/feedback（admin/coach 批注）

### 健康检查
- GET /api/health → {status, db_version, time}

## 4. 评分规则（service 层实现）

满分 100，扣分制：
- 时间分（30）：实际用时 / 标准用时，越短越高，超过 time_limit 该项 0 分
- 精度分（30）：落点偏差 ≤1m 满分，每多 1m 扣 5 分，>10m 该项 0 分
- 碰撞（20）：每次碰撞扣 10 分，扣完为止
- 越线（10）：每次偏离航线超阈值扣 2 分
- 电量（10）：剩余电量比例 × 10

最终 score = round(各项之和)，下限 0。

## 5. 前端实现

### 学员端 `/`
- 登录页
- 主页：课程卡片 + 训练科目卡片
- 理论课件阅读页（Markdown 渲染）
- **飞行模拟器页**（核心）：
  - 左侧：Canvas 2D 俯视场景（地图边界、障碍物、航点圈、无人机）
  - 右侧：HUD 仪表（高度、速度、航向、电量、当前航点、计时）
  - 控制：键盘 WASD/方向键 + 屏幕虚拟摇杆按钮；Space 投放货物
  - 训练结束弹窗 → 自动 POST 成绩
- 我的成绩页：历史会话表格 + 详情

### 管理后台 `/admin/`
- 登录（同账号体系）
- 仪表盘：训练次数、平均分、活跃学员数
- 用户管理、课程管理、科目管理（表单编辑器）
- 成绩查看：按学员/科目筛选

### 飞行模拟物理（简化）
- 状态：x, y, alt, vx, vy, v_alt, yaw
- 控制：throttle(油门) / pitch / roll / yaw
- 每帧 dt=1/60s 积分：
  - vx  += (cos(yaw)*pitch - sin(yaw)*roll) * accel * dt
  - vy  += (sin(yaw)*pitch + cos(yaw)*roll) * accel * dt
  - 阻尼：v *= exp(-drag*dt)
  - 风扰：场景 wind_x/wind_y 持续叠加
  - 电量：throttle 越高耗电越快
- 碰撞：与障碍物 AABB / 边界
- 航点：进入 radius 圈即视为到达

## 6. 移动端适配

- ≤640px：HUD 上下排布，虚拟摇杆放大到 ≥44px，Canvas 自适应宽度
- 输入字号 ≥16px 防 iOS 缩放

## 7. 安全性要求

- 密码 PBKDF2_HMAC_SHA256 加盐哈希
- JWT HS256，SECRET_KEY 启动校验 ≥32 字符，首次启动自动生成 `.secret_key`
- CORS 默认同源（未配置白名单时不挂 CORS 中间件）；生产通过环境变量收窄
- 安全响应头（X-Frame-Options / X-Content-Type-Options）
- 登录接口速率限制（内存令牌桶）：同一 IP+用户名 10 次/分钟，单 IP 总量 60 次/分钟
- 所有拼入 innerHTML 的动态字段须 HTML 转义；Markdown 先转义再渲染
- 未捕获异常只回服务端日志，客户端得到通用提示；业务错误统一 {code,msg,data} 信封
- 有训练记录的科目不可删除（409），只能下架
- 所有写操作走 Pydantic 校验 + require_role 依赖

## 8. 验收标准

- [ ] 管理员可登录后台并创建学员账号
- [ ] 学员可登录看到课程与科目
- [ ] 进入任一科目可启动模拟器，无人机可起降、沿航点飞行、投放货物
- [ ] 训练结束成绩自动写入 training_sessions，学员"我的成绩"可见
- [ ] 管理员后台可查看全部训练记录并批注
- [ ] `GET /api/health` 返回正常
- [ ] `docker compose up` 一键启动

## 9. 文件清单

```
YS_Drone/
├── REQUIREMENTS.md（本文档）
├── backend/
│   ├── app/{config,database,models,schemas,security,deps}.py
│   ├── app/routers/{auth,users,courses,missions,sessions}.py
│   ├── app/services/{scoring,session_service}.py
│   ├── alembic/versions/001_init.py
│   ├── migrate.py, seed.py
│   └── tests/test_*.py
├── frontend/
│   ├── student/{index.html,login.html,simulator.html,my.html,css,js}
│   └── admin/{index.html,css,js}
├── Dockerfile, docker-compose.yml, docker-entrypoint.sh
├── scripts/deploy.sh
└── .gitignore
```
