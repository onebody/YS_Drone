# 成绩可信度：服务端权威复算设计

日期：2026-09-18
状态：已确认（用户逐节批准第 1–4 节）
范围：`/api/sessions` 提交链路、2D 与 3D 模拟器、成绩表展示

## 1. 问题

`POST /api/sessions/{id}/submit` 完全采信前端上报的用时、碰撞数、落点偏差、航点到达数，
服务端只做加权求和。任何人 `curl` 一份满分 JSON 即可写入满分成绩，而成绩是训练档案的核心资产。

## 2. 已锁定的前提

| 维度 | 决策 |
|---|---|
| 威胁模型 | 防伪造报文（挡住的是一般学员改包刷分），不防能改本地 JS 的攻击者 |
| 不一致处置 | 服务端为准；轨迹不自洽则整场拒收 |
| 轨迹留存 | 全量留存，为未来回放留数据；本期不做回放 UI |
| 权威边界 | 是否完成、是否超时也由服务端复算，前端不再上报 `completed` |
| 规模 | 单校试点 ≤30 人并发，SQLite 足够，~10Hz 采样可接受 |

## 3. 方案选择

**采用 A：前端本地缓存全轨迹，结束时一次性上传，服务端复算。**

- B（分段 checkpoint + finalize）抗断网更强，但要求服务端引入会话状态机、分段去重与孤儿清理，
  对 30 人规模买到的可靠性用不上。
- C（服务端按输入流重放物理）需在 Python 逐字复刻两套 JS 物理模型，任何步长或浮点差异都会造成
  大面积误拒；且对已选定的威胁模型并无额外收益 —— YAGNI。

A 的已知代价：页面崩溃且中止上报也失败时该场训练数据丢失（白飞）。已确认接受。

服务端**零中间状态**：`verify_token` 为无状态 HMAC，训练期间后端零流量，只有 submit 一次写。

## 4. 数据模型

### 4.1 `training_sessions` 新增列

| 列 | 类型 | 说明 |
|---|---|---|
| `integrity` | String(16) default `unverified` | `verified` / `suspect` / `rejected` / `unverified`（历史行） |
| `integrity_detail` | JSON default `{}` | 复算值 vs 上报值逐项差异、拒收原因列表 |
| `goal_met` | Boolean nullable | 服务端复算的科目目标达成判定；NULL = 不适用 |
| `sample_hz` | Integer default 0 | 实际采样率 |
| `sample_count` | Integer default 0 | 校验通过的采样点数 |

现有 `score / duration_sec / landing_accuracy_m / collisions / off_path_count /
battery_used_pct / waypoints_reached` 的语义变更为**服务端复算结果**，列本身不动。

### 4.2 新表 `session_trajectories`（1:1，写一次读极少）

| 列 | 类型 | 说明 |
|---|---|---|
| `session_id` | Integer PK, FK→training_sessions CASCADE | 主键即外键 |
| `encoding` | String(16) | `csv-v1` |
| `points` | Text | 每行 `t,x,y,alt,yaw,bat`，1 位小数 |
| `events` | JSON | 已校验的碰撞事件 `[{t,x,y,obstacle}]` |
| `derived` | JSON | 服务端复算过程量（航点到达时刻、落点坐标、CAAC 圈数/半径明细） |
| `created_at` | DateTime | |

独立成表：`/api/sessions` 列表页每行现为数百字节，塞入 70KB 轨迹会让教练端每次刷新拖数 MB。
用 CSV 文本而非 JSON 数组：3000 点 JSON ≈ 180KB，CSV 一位小数 ≈ 66KB，两端解析各约 5 行代码，
无需在浏览器引入 gzip（`CompressionStream` 留作后续优化）。

### 4.3 不新增的存储

- **无 nonce 表**：`verify_token = HMAC-SHA256(derive(SECRET_KEY_FILE,"session-verify"),
  "sessionId:userId:expiresAt")`，`start` 下发、`submit` 校验。派生密钥带 purpose-tag，与 JWT 签名密钥隔离。
- **客户端原始聚合值**不单独建列，完整记在 `integrity_detail.reported`。

### 4.4 迁移

`migrate.py` 现为 `create_all`，新表自动建；新增列需补一段幂等 `ALTER TABLE`
（先查 `PRAGMA table_info`）。`backend/data/` 已 gitignore 且仅含开发数据，历史行不回填轨迹，
统一为 `integrity='unverified'`。

## 5. API 契约

### 5.1 `POST /api/sessions/start` 响应新增

```json
{ "session_id": 42, "verify_token": "…", "sample_hz": 10,
  "points_fields": ["t","x","y","alt","yaw","bat"], "expires_in": 1800 }
```

`expires_in = time_limit_sec + 300`，防止 `start` 后挂着的会话被无限期复用。
采样率由服务端下发，客户端不得自行决定。CAAC 科目的自旋圈数与八字判定依赖航向，
故 2D/3D 统一上报 6 字段（无航向语义时填 0）。

### 5.2 `POST /api/sessions/{id}/submit` 请求体 v2

```json
{
  "verify_token": "…",
  "sample_hz": 10,
  "points": "0.1,600.0,600.0,0.0,0.0,100.0\n…",
  "events": [{ "t": 12.3, "x": 601.2, "y": 402.0, "obstacle": 0 }],
  "reported": { "duration_sec": 74, "collisions": 1, "waypoints_reached": 2 },
  "aborted": false
}
```

原平铺聚合字段收进 `reported`：`reported` 是嫌疑人的陈述，`points` 是证据。不做向后兼容（无生产数据）。

### 5.3 submit 的两种报文形态

| 形态 | 触发 | 必带 | 服务端行为 |
|---|---|---|---|
| 完整轨迹 | 正常结束、超时结束 | `points` + `events` + `reported` | 走第 6 节全流程；分数与 `goal_met` 由复算得出 |
| 中止摘要 | `pagehide` / `visibilitychange` | 仅 `verify_token` + `t_last` + `sample_count` + `aborted:true` | 只校验 token；直接 `status=aborted`、`score=0`、不写轨迹 |

区分方式：`points` 为空即中止摘要。因此第 6 节校验表第 2 步的"行数 < 5 拒收"仅适用于**带 `points` 的完整轨迹报文**。
中止摘要同样要过 token 校验，避免用廉价请求批量污染成绩表。

`aborted` 字段只用于选择上述两条路径，**不参与任何成绩判定**。是否超时、是否中途放弃
一律由服务端从 `points` 复算（见 6.2），因此完整轨迹报文中客户端声明 `aborted:true` 但轨迹显示已飞完全程时，
服务端按复算结果记分并标记 `suspect`。

## 6. 服务端校验与复算

按序执行，任一步失败即短路拒收。

| # | 校验 | 拒收条件 |
|---|---|---|
| 1 | 会话与令牌 | token 签名不符 / 已过期 / 会话不属于本人 / 已提交过 |
| 2 | 轨迹格式 | 行数 < 5；字段数 ≠ 6；含非数字 |
| 3 | 时序自洽 | `t` 非严格递增；相邻间隔 ∉ [0.05s, 0.5s]；`t_last` 与 `行数/hz` 偏差 > 20% |
| 4 | 物理自洽 | 瞬时速度 > 机型上限 × 1.35；坐标越出场景边界 > 20px；电量回升 > 0.5%/样本 |
| 5 | 碰撞事件 | 放宽容差后不与对应障碍物 AABB 相交；`t` 落在轨迹外；同障碍物两次事件间隔 < 1s |

三处需要显式固定的边界：

- **采样率以服务端为准。** 第 3 步的密度校验使用 token 内记录的服务端 `sample_hz`；
  客户端上报的 `sample_hz` 仅用于交叉比对，不一致记 `suspect`（不拒收），因为正常客户端不会故意篡改它。
- **代交通道收紧为仅本人可提交。** 现状 `submit_session` 允许 coach/admin 替他人提交
  （`if s.user_id != user.id and user.role == "student"`）。`verify_token` 只下发给 `start` 的那个用户，
  代交者无从取得，保留该通道只会变成"绕过可信度校验的后门"。本期一并移除，成绩由本人会话提交。
- **`rejected` 是 `training_sessions.status` 的新枚举值**（原 `in_progress` / `completed` / `aborted`）。

### 6.1 碰撞：校验事件，而非复算事件

前端在 60Hz 物理步长上判碰，服务端只持有 10Hz 采样点。若服务端在采样点上重做 AABB 检测，
会漏检发生在两个采样点之间的**合法**碰撞，从而把诚实学员误判为作弊。
因此：以障碍物 AABB 外扩 `一个采样位移 + 12px 机身半径` 作为容差，仅用于**判定事件可信**，不用于重新检测。
`collisions = 可信事件数`（既非 `events.length`，也非 `reported.collisions`）。

### 6.2 从轨迹复算

- **duration** = `t_last - t_first`
- **waypoints_reached** = 按 `waypoints` 顺序重放客户端判定（`d < radius` 且 `|alt-wp.alt| < 12`，
  `land` 另需 `alt < 3`），但要求**连续 ≥2 个采样点**在范围内，避免高速一次掠过即算达成
- **landing_accuracy** = 末点到 `land` 航点的平面距离；未降落记 999（该维度 0 分）
- **off_path_count** = 重放现有规则 `d > radius*4 且 spd > 3` 的上升沿计数，速度由相邻采样点求得
- **battery_used_pct** = 首点 `bat` − 末点 `bat`，校验 ∈ [0,100]
- **goal_met** = 服务端复算完成判定：
  - 2D：航点全达 + 已降落
  - CAAC 悬停：位置保持在半径内且高度带内的累计秒数 ≥ 要求
  - CAAC 自旋：航向累计 `|Δyaw| / 2π` 的整圈数
  - CAAC 八字：两次穿越交叉点且转向符号翻转两次
  - 超时：服务端依据 `t_last > time_limit_sec` 判定，不采信客户端 `aborted`

### 6.3 一致性交叉比对

`reported` 与复算值逐项比较；超阈（碰撞差 ≥1、航点差 ≥1、时长差 > 5s、落点差 > 1m）
**不改变分数**，仅置 `integrity='suspect'` 并把两侧数值写入 `integrity_detail`。
理由：诚实的浮点与帧率差异本就造成小偏差，将其判为作弊会产生大量误报；
而"服务端为准"已使刷分无利可图，`suspect` 只是给教练的复核信号。

### 6.4 拒收时不写轨迹

拒收会话仅存原因 + 前 50 点摘要于 `integrity_detail`，`status='rejected'`、`score=0`。
拒收请求本身可能就是攻击，允许其写入 150KB blob 等于给攻击者廉价的灌库放大器。

## 7. 前端改造

### 7.1 共享模块 `frontend/student/trajectory.js`（约 120 行）

```js
Traj.start({ sessionId, token, hz })
Traj.tick(dt)                          // 每个物理步长调用，内部按 hz 节流
Traj.collision(t, x, y, obstacleIndex) // 登记事件，同障碍物 1s 冷却
Traj.encode()                          // → { points, events }
Traj.abortReport()                     // → ≤1KB 中止摘要
```

采样挂在**物理固定步长循环内部**而非 rAF，保证 30Hz 掉帧与 120Hz ProMotion 采出相同点数。

### 7.2 中止上报用 `keepalive fetch`，不用 `sendBeacon`

`sendBeacon` 无法携带 `Authorization` 头，走它就等于把 `verify_token` 变成免鉴权通行证，放弃身份校验。

- 正常结束：认证 `POST` + 完整 `points`
- 意外退出（`visibilitychange→hidden` 与 `pagehide`）：`fetch(url,{keepalive:true})` 发紧凑摘要
  （`session_id / verify_token / t_last / sample_count / aborted:true`，控制在 1KB 内 ——
  keepalive 待发体预算仅 64KB，150KB 轨迹会被静默截断）。服务端记 `status=aborted, score=0`，不存轨迹。

### 7.3 跨端常量单一来源

物理自洽校验需要机型最大速度，该值现仅存于 `simulator3d.html` 的 `MODEL_SPECS`。
后端新增 `app/services/drone_models.py` 定义 `LIMITS = {quad|hexa|octo: {...}}` 作为权威副本，
并在 `tests/test_frontend_model_specs.py` 增加断言校验 JS 与 Python 两侧数值一致。

### 7.4 拒收的用户体验

不能让人默默丢分。`submit` 返回非 0 `code` 时：

- 结果框显示面向学员的具体原因（"轨迹时长与采样点数不符"），而非工程术语
- 明确"本场成绩无效，请重新开始训练"，按钮直接返回科目选择页
- 网络错误：指数退避重试 3 次；仍失败则保留页面内数据并显示"手动重试"，绝不静默清空

### 7.5 教练端展示

`/api/sessions` 响应与 admin 成绩表增加**可信度**列：
`已校验`（绿）/ `存疑`（橙）/ `无效`（红）/ `未校验`（灰，历史数据）。
非回放 UI，仅使 `suspect`/`rejected` 判定有可见落点。

## 8. 测试策略

- **纯函数单测**（`test_trajectory_verify.py`）：CSV 解析、时序/物理自洽边界、
  碰撞事件容差判定、各复算维度。构造合成轨迹断言精确值：直线匀速、绕圈、瞬移（应拒收）、
  电量回升（应拒收）、采样点缺失（应拒收）。
- **API 测试**：伪造满分报文（无轨迹 / 轨迹与 reported 矛盾）→ 拒收或 `suspect`；
  诚实轨迹 → 分数与复算一致；token 过期、跨用户提交、重复提交各自的错误码。
- **回归守卫**：`test_frontend_model_specs.py` 增加 JS↔Python 机型限额一致性。
- **浏览器手工验证**：2D 与 3D 各飞一场，确认提交后 `integrity='verified'`、轨迹表有行、
  关掉标签页触发 abort 摘要、admin 成绩表可信度列渲染。

## 9. 不做的事

- 不做轨迹回放 UI（仅存数据）
- 不做防本地改 JS 的加固（超出威胁模型）
- 不做分段 checkpoint / 服务端会话状态机
- 不做 gzip / CompressionStream 传输压缩（试点规模无必要）
- 不做向后兼容旧 submit 报文（无生产数据）
