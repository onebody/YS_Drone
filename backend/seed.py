"""幂等种子数据：默认管理员、示例课程、示例训练科目。"""
from app.config import settings
from app.database import SessionLocal
from app.models import Course, TrainingMission, User
from app.security import hash_password


def run():
    db = SessionLocal()
    try:
        # 管理员
        if not db.query(User).filter(User.username == settings.DEFAULT_ADMIN_USER).first():
            db.add(User(
                username=settings.DEFAULT_ADMIN_USER,
                password_hash=hash_password(settings.DEFAULT_ADMIN_PASS),
                role="admin",
                nickname="系统管理员",
            ))
            print(f"[seed] created admin: {settings.DEFAULT_ADMIN_USER}")

        # 示例学员
        if not db.query(User).filter(User.username == "student01").first():
            db.add(User(
                username="student01",
                password_hash=hash_password("student123"),
                role="student",
                nickname="示例学员",
            ))
            print("[seed] created student: student01")

        # 课程
        if db.query(Course).count() == 0:
            courses = [
                Course(
                    title="物流无人机系统概述",
                    category="theory",
                    summary="多旋翼物流无人机组成、飞行原理、性能参数与安全边界",
                    body="""# 物流无人机系统概述

## 1. 系统组成
- **飞行控制器（FC）**：姿态解算、位置保持
- **电调+电机**：四旋翼动力单元
- **GPS/RTK**：厘米级定位
- **通信链路**：数传 + 图传
- **任务载荷**：货舱、投放机构、相机

## 2. 飞行原理
通过调整四个电机转速差实现俯仰/横滚/偏航。油门统一变化控制高度。

## 3. 安全边界
- 单架次续航：25-35 分钟
- 抗风等级：6 级（12m/s）为多数机型上限
- 最大吊挂重量：标称载荷的 80% 为作业安全阈值
- 视距内飞行：高度 ≤120m，半径 ≤500m
""",
                    cover_color="#4A90D9", sort_order=1,
                ),
                Course(
                    title="航线规划与应急处置",
                    category="theory",
                    summary="航点设计、 wind correction、GPS 丢失与低电量应急流程",
                    body="""# 航线规划与应急处置

## 1. 航线规划原则
- 起降点避开人群与障碍物 ≥10m
- 航点间隔 ≥30m，便于监控
- 转弯处留 5m 缓冲

## 2. 风修正
地速 = 空速 + 风速（矢量）。迎风段增加油门，顺风段提前收油门。

## 3. 应急处置流程
1. **GPS 丢失**：切姿态模式，目视/图传返航，优先选择开阔地迫降
2. **低电量告警（30%）**：立即规划就近返航
3. **动力异常**：保持高度，缓慢降落，避免机动
4. **失联**：等待 RTH（返航点）自动触发，不要盲目操作遥控器
""",
                    cover_color="#E67E22", sort_order=2,
                ),
            ]
            db.add_all(courses)
            print(f"[seed] created {len(courses)} courses")

        # 训练科目
        if db.query(TrainingMission).count() == 0:
            missions = [
                TrainingMission(
                    name="定点起飞与降落",
                    mission_type="basic_takeoff",
                    difficulty=1,
                    description="从停机位起飞，悬停 3 秒后降落到原点，误差越小越好。",
                    scene={
                        "width": 1200, "height": 800,
                        "wind": {"x": 0, "y": 0},
                        "obstacles": [],
                        "start": {"x": 600, "y": 600, "alt": 0},
                    },
                    waypoints=[
                        {"x": 600, "y": 600, "alt": 30, "radius": 25, "action": "hover"},
                        {"x": 600, "y": 600, "alt": 0, "radius": 15, "action": "land"},
                    ],
                    scoring_rules={"standard_sec": 45},
                    time_limit_sec=120,
                    cargo_capacity_kg=0,
                ),
                TrainingMission(
                    name="三航点航线穿越",
                    mission_type="route_navigation",
                    difficulty=2,
                    description="依次飞越三个航点，注意侧风修正。",
                    scene={
                        "width": 1200, "height": 800,
                        "wind": {"x": 8, "y": 0},
                        "obstacles": [
                            {"x": 600, "y": 400, "w": 60, "h": 120, "label": "楼宇"},
                        ],
                        "start": {"x": 150, "y": 650, "alt": 0},
                    },
                    waypoints=[
                        {"x": 400, "y": 300, "alt": 40, "radius": 30, "action": "pass"},
                        {"x": 800, "y": 200, "alt": 50, "radius": 30, "action": "pass"},
                        {"x": 1000, "y": 600, "alt": 35, "radius": 30, "action": "land"},
                    ],
                    scoring_rules={"standard_sec": 90},
                    time_limit_sec=240,
                ),
                TrainingMission(
                    name="货物配送任务",
                    mission_type="cargo_delivery",
                    difficulty=3,
                    description="挂载 2kg 货物，飞至投放点投放，再返回起降点。",
                    scene={
                        "width": 1200, "height": 800,
                        "wind": {"x": -5, "y": 3},
                        "obstacles": [
                            {"x": 300, "y": 400, "w": 80, "h": 80, "label": "树"},
                        ],
                        "start": {"x": 120, "y": 680, "alt": 0},
                    },
                    waypoints=[
                        {"x": 120, "y": 680, "alt": 40, "radius": 25, "action": "pass"},
                        {"x": 900, "y": 250, "alt": 45, "radius": 25, "action": "deliver"},
                        {"x": 120, "y": 680, "alt": 0, "radius": 18, "action": "land"},
                    ],
                    scoring_rules={"standard_sec": 150},
                    time_limit_sec=360,
                    cargo_capacity_kg=2.0,
                ),
                TrainingMission(
                    name="GPS 丢失应急返航",
                    mission_type="emergency_gps_loss",
                    difficulty=4,
                    description="起飞 30 秒后 GPS 信号丢失，仅靠姿态与目视返航。",
                    scene={
                        "width": 1200, "height": 800,
                        "wind": {"x": 6, "y": -4},
                        "obstacles": [
                            {"x": 500, "y": 300, "w": 100, "h": 100, "label": "塔"},
                        ],
                        "start": {"x": 600, "y": 400, "alt": 0},
                        "gps_loss_at": 30,
                    },
                    waypoints=[
                        {"x": 600, "y": 400, "alt": 50, "radius": 20, "action": "pass"},
                        {"x": 600, "y": 400, "alt": 0, "radius": 15, "action": "land"},
                    ],
                    scoring_rules={"standard_sec": 100},
                    time_limit_sec=200,
                ),
                # ===== CAAC 旋翼驾驶员科目（3D 体育场） =====
                TrainingMission(
                    name="CAAC 悬停训练",
                    mission_type="hover",
                    difficulty=1,
                    description="在红色圆圈上空 1.5m 保持悬停 60 秒，位置偏差越小越好。",
                    scene={
                        "env": "stadium",
                        "start": {"x": 0, "y": 0, "z": 0},
                        "target": {"x": 0, "y": 0, "z": 1.5},
                        "hold_sec": 60,
                    },
                    waypoints=[],
                    scoring_rules={"standard_sec": 60},
                    time_limit_sec=120,
                ),
                TrainingMission(
                    name="CAAC 自旋训练",
                    mission_type="spin",
                    difficulty=2,
                    description="在悬停点原地旋转 360°，全程保持位置不漂移。",
                    scene={
                        "env": "stadium",
                        "start": {"x": 0, "y": 0, "z": 0},
                        "target": {"x": 0, "y": 0, "z": 1.5},
                    },
                    waypoints=[],
                    scoring_rules={"standard_sec": 30},
                    time_limit_sec=120,
                ),
                TrainingMission(
                    name="CAAC 八字悬停",
                    mission_type="figure8_hold",
                    difficulty=2,
                    description="在左、右两个悬停点之间切换，各保持 5 秒，飞过去时高度稳定。",
                    scene={
                        "env": "stadium",
                        "start": {"x": 0, "y": 0, "z": 0},
                        "targets": [
                            {"x": -3, "y": 0, "z": 1.5},
                            {"x": 3, "y": 0, "z": 1.5},
                        ],
                        "hold_sec_each": 5,
                    },
                    waypoints=[],
                    scoring_rules={"standard_sec": 60},
                    time_limit_sec=180,
                ),
                TrainingMission(
                    name="CAAC 水平八字",
                    mission_type="figure8",
                    difficulty=3,
                    description="按两个相切圆飞出水平 8 字航线，半径 2m，保持高度 1.5m。",
                    scene={
                        "env": "stadium",
                        "start": {"x": 0, "y": 0, "z": 0},
                        "figure8": {"r": 2, "d": 6, "z": 1.5},
                    },
                    waypoints=[],
                    scoring_rules={"standard_sec": 60},
                    time_limit_sec=180,
                ),
            ]
            db.add_all(missions)
            print(f"[seed] created {len(missions)} missions")

        db.commit()
        print("[seed] done")
    finally:
        db.close()


if __name__ == "__main__":
    run()
