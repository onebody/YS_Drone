"""评分引擎：根据训练数据 + 科目规则计算 0-100 分。"""
from dataclasses import dataclass


@dataclass
class ScoreInput:
    duration_sec: int
    time_limit_sec: int
    standard_sec: int          # 该科目标准用时（满分参考）
    landing_accuracy_m: float  # 落点偏差
    collisions: int
    off_path_count: int
    battery_used_pct: float    # 0-100
    waypoints_reached: int
    waypoints_total: int


@dataclass
class ScoreResult:
    score: int
    breakdown: dict


def calc_score(inp: ScoreInput) -> ScoreResult:
    # 1) 时间分 30：越短越高，超时 0 分
    if inp.duration_sec <= inp.standard_sec and inp.standard_sec > 0:
        time_score = 30.0
    elif inp.duration_sec >= inp.time_limit_sec:
        time_score = 0.0
    else:
        ratio = (inp.time_limit_sec - inp.duration_sec) / max(
            1, inp.time_limit_sec - inp.standard_sec
        )
        time_score = max(0.0, 30.0 * max(0.0, min(1.0, ratio)))

    # 2) 精度分 30：≤1m 满分，每多 1m 扣 5，>10m 0
    if inp.landing_accuracy_m <= 1.0:
        acc_score = 30.0
    else:
        acc_score = max(0.0, 30.0 - (inp.landing_accuracy_m - 1.0) * 5.0)

    # 3) 碰撞分 20：每次扣 10
    coll_score = max(0.0, 20.0 - inp.collisions * 10.0)

    # 4) 越线分 10：每次扣 2
    off_score = max(0.0, 10.0 - inp.off_path_count * 2.0)

    # 5) 电量分 10：剩余电量比例
    remain = max(0.0, 100.0 - inp.battery_used_pct)
    fuel_score = remain / 100.0 * 10.0

    # 航点完成率修正：未到航点最多再扣 10 分
    if inp.waypoints_total > 0:
        reach_ratio = inp.waypoints_reached / inp.waypoints_total
    else:
        reach_ratio = 1.0
    waypoint_penalty = (1.0 - reach_ratio) * 10.0

    total = time_score + acc_score + coll_score + off_score + fuel_score - waypoint_penalty
    total = max(0.0, min(100.0, total))

    return ScoreResult(
        score=round(total),
        breakdown={
            "time": round(time_score, 1),
            "accuracy": round(acc_score, 1),
            "collision": round(coll_score, 1),
            "off_path": round(off_score, 1),
            "battery": round(fuel_score, 1),
            "waypoint_penalty": round(waypoint_penalty, 1),
            "reach_ratio": round(reach_ratio, 2),
        },
    )
