"""评分引擎 calc_score 的边界测试。

calc_score 是纯函数，成绩是系统的核心资产，因此逐维度锁定其算术：
每个维度单独变化时分数可预测，总分恒在 0-100。
"""
import pytest

from app.services.scoring import ScoreInput, calc_score

# 一次"各项满分"的基准：用时达标、落点 1m 内、零碰撞零越线、电量未耗
PERFECT = dict(
    duration_sec=60, time_limit_sec=300, standard_sec=120,
    landing_accuracy_m=0.5, collisions=0, off_path_count=0,
    battery_used_pct=0.0, waypoints_reached=5, waypoints_total=5,
)


def score(**over) -> int:
    return calc_score(ScoreInput(**{**PERFECT, **over})).score


def breakdown(**over) -> dict:
    return calc_score(ScoreInput(**{**PERFECT, **over})).breakdown


# ---------- 基准与上下限 ----------

def test_perfect_run_scores_100():
    assert score() == 100


def test_score_never_negative():
    # 每一项都取最差：超时、落点偏 50m、碰撞 10 次、越线 20 次、电量耗尽、航点全未到
    assert score(duration_sec=999, landing_accuracy_m=50, collisions=10,
                 off_path_count=20, battery_used_pct=100,
                 waypoints_reached=0, waypoints_total=10) == 0


def test_zero_waypoints_total_skips_penalty():
    """航线科目可能没有航点，不应因除零崩溃或凭空扣分。"""
    assert score(waypoints_reached=0, waypoints_total=0) == 100


# ---------- 时间分 30 ----------

def test_time_full_marks_at_or_under_standard():
    assert breakdown(duration_sec=120)["time"] == 30.0   # 恰好标准用时
    assert breakdown(duration_sec=10)["time"] == 30.0    # 远快于标准


def test_time_zero_at_or_over_limit():
    assert breakdown(duration_sec=300)["time"] == 0.0
    assert breakdown(duration_sec=301)["time"] == 0.0


def test_time_linear_between_standard_and_limit():
    # (300-210) / (300-120) = 0.5 → 15 分
    assert breakdown(duration_sec=210)["time"] == 15.0


def test_time_with_zero_standard_sec_does_not_crash():
    """科目没配 standard_sec 时退化为按限时线性给分。"""
    assert breakdown(duration_sec=50, standard_sec=0, time_limit_sec=100)["time"] == 15.0


# ---------- 精度分 30 ----------

@pytest.mark.parametrize("meters,expected", [
    (0.0, 30.0), (1.0, 30.0),      # 1m 内满分
    (2.0, 25.0), (3.5, 17.5),      # 每多 1m 扣 5
    (7.0, 0.0), (50.0, 0.0),       # 扣完为 0，不会变负
])
def test_landing_accuracy_curve(meters, expected):
    assert breakdown(landing_accuracy_m=meters)["accuracy"] == expected


# ---------- 碰撞 20 / 越线 10 ----------

@pytest.mark.parametrize("count,expected", [(0, 20.0), (1, 10.0), (2, 0.0), (9, 0.0)])
def test_collision_penalty(count, expected):
    assert breakdown(collisions=count)["collision"] == expected


@pytest.mark.parametrize("count,expected", [(0, 10.0), (2, 6.0), (5, 0.0), (99, 0.0)])
def test_off_path_penalty(count, expected):
    assert breakdown(off_path_count=count)["off_path"] == expected


# ---------- 电量 10 ----------

@pytest.mark.parametrize("used,expected", [(0.0, 10.0), (40.0, 6.0), (100.0, 0.0)])
def test_battery_score_is_remaining_ratio(used, expected):
    assert breakdown(battery_used_pct=used)["battery"] == expected


def test_battery_over_100_clamps_to_zero():
    assert breakdown(battery_used_pct=130)["battery"] == 0.0


# ---------- 航点完成度 ----------

def test_waypoint_penalty_scales_with_missed_waypoints():
    assert breakdown(waypoints_reached=8, waypoints_total=10)["waypoint_penalty"] == 2.0
    assert score(waypoints_reached=8, waypoints_total=10) == 98


def test_waypoint_penalty_is_subtracted_from_total():
    """航点未达是唯一做减法的维度，总分不应低于 0。"""
    assert breakdown(waypoints_reached=0, waypoints_total=4)["reach_ratio"] == 0.0
    assert score(waypoints_reached=0, waypoints_total=4) == 90


# ---------- 结果结构 ----------

def test_breakdown_exposes_every_dimension():
    assert set(breakdown()) == {
        "time", "accuracy", "collision", "off_path", "battery",
        "waypoint_penalty", "reach_ratio",
    }


def test_score_is_int_and_breakdown_is_one_decimal():
    result = calc_score(ScoreInput(**{**PERFECT, "landing_accuracy_m": 2.333}))
    assert isinstance(result.score, int)
    assert result.breakdown["accuracy"] == round(30 - 1.333 * 5, 1)
