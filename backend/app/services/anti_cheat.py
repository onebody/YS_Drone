"""提交成绩时的服务端合理性校验（防作弊三层证据链）。

硬违规直接抛 400；灰色偏差（1.5 倍容差内）接受但写入会话 flags，供后台人工复核。
复算公式与前端 simulator/simulator3d 的偏差计算保持一致。
"""
import math
from dataclasses import dataclass

from fastapi import HTTPException

from ..models import TrainingMission, TrainingSession
from ..schemas import SessionSubmitIn
from .heartbeat import SessionTrace

# 各机型满时限耗电百分比（与前端 MODEL_SPECS.batteryRate 一致）
DRONE_BATTERY_RATE = {"quad": 60.0, "hexa": 72.0, "octo": 85.0}

# 墙钟容差：客户端计时与服务端心跳跨度的允许误差
WALL_TOLERANCE_SEC = 10.0
# CAAC 科目平均偏差复算容差（硬/软）
CAAC_DEV_HARD = 0.5
CAAC_DEV_SOFT = 0.75
# 2D 落点偏差复算容差（硬/软）
LAND_DEV_HARD = 2.0
LAND_DEV_SOFT = 3.0
# 电量下限系数与软偏差
BATTERY_MIN_FACTOR = 0.9
BATTERY_SOFT_DIFF = 15.0

# 轨迹抽查：心跳位置与轨迹插值位置的允许偏差
TRACK_HARD_DEV = 3.0
TRACK_SOFT_DEV = 1.5
# 轨迹首末点与飞行起止时间的最大偏差（秒）
TRACK_END_TOLERANCE = 3.0
# 轨迹采样间隔合理范围（秒）
TRACK_MIN_INTERVAL = 0.1
TRACK_MAX_INTERVAL = 2.0

CAAC_TYPES = {"hover", "spin", "figure8_hold", "figure8"}


@dataclass
class CheckResult:
    flags: list[str]
    detail: dict


# ---------- 偏差复算（与前端公式一致） ----------

def _caac_frame_dev(px: float, py: float, pz: float, mission: TrainingMission) -> float:
    """3D CAAC 单帧偏差；figure8_hold 取最近目标点。"""
    sc = mission.scene or {}
    mtype = mission.mission_type

    if mtype in ("hover", "spin"):
        t = sc.get("target") or {"x": 0, "y": 0, "z": 1.5}
        return math.hypot(px - t["x"], pz - t["y"], (py - t["z"]) * 0.5)

    if mtype == "figure8_hold":
        targets = sc.get("targets") or [{"x": 0, "y": 0, "z": 1.5}]
        return min(
            math.hypot(px - t["x"], pz - t["y"], (py - t["z"]) * 0.5)
            for t in targets
        )

    if mtype == "figure8":
        f = sc.get("figure8") or {"r": 2, "d": 6, "z": 1.5}
        r, d, z = f["r"], f["d"] / 2, f["z"]
        dl = abs(math.hypot(px + d, pz) - r)
        dr = abs(math.hypot(px - d, pz) - r)
        return min(dl, dr) + abs(py - z) * 0.5

    return 0.0


def _caac_min_duration(mission: TrainingMission) -> int:
    """按科目逻辑不可能快于的完成时间（秒）。"""
    sc = mission.scene or {}
    if mission.mission_type == "hover":
        return int(sc.get("hold_sec", 60))
    if mission.mission_type == "spin":
        return 5  # 2π / 1.2 rad/s ≈ 5.2s
    if mission.mission_type == "figure8_hold":
        return 4 * int(sc.get("hold_sec_each", 5))
    if mission.mission_type == "figure8":
        return 25
    return 0


def _land_waypoint(mission: TrainingMission) -> dict | None:
    for wp in (mission.waypoints or []):
        if wp.get("action") == "land":
            return wp
    return None


# ---------- 轨迹校验 ----------

def _interp_track(tracks: list[dict], t: float) -> tuple[float, float, float] | None:
    """按时间在轨迹点间线性插值，返回 (x, y, z)；t 超出范围返回 None。"""
    if not tracks:
        return None
    if t <= tracks[0]["t"]:
        p = tracks[0]
        return p["x"], p["y"], p["z"]
    if t >= tracks[-1]["t"]:
        p = tracks[-1]
        return p["x"], p["y"], p["z"]
    lo, hi = 0, len(tracks) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if tracks[mid]["t"] <= t:
            lo = mid
        else:
            hi = mid
    a, b = tracks[lo], tracks[hi]
    span = b["t"] - a["t"]
    k = 0.0 if span <= 0 else (t - a["t"]) / span
    return (
        a["x"] + (b["x"] - a["x"]) * k,
        a["y"] + (b["y"] - a["y"]) * k,
        a["z"] + (b["z"] - a["z"]) * k,
    )


def validate_tracks(
    data: SessionSubmitIn,
    trace: SessionTrace,
    flags: list[str],
) -> None:
    """校验 replay.tracks：完整性为硬规则，与心跳位置一致性分硬/软两档。"""
    tracks = (data.replay or {}).get("tracks")
    if not isinstance(tracks, list) or len(tracks) < 2:
        raise HTTPException(status_code=400, detail="训练轨迹缺失，请重新训练")

    # 字段与时间单调性
    prev_t = -1.0
    for p in tracks:
        if not all(k in p for k in ("t", "x", "y", "z")):
            raise HTTPException(status_code=400, detail="训练轨迹数据格式异常")
        if p["t"] < prev_t:
            raise HTTPException(status_code=400, detail="训练轨迹时间异常")
        prev_t = p["t"]

    duration = tracks[-1]["t"] - tracks[0]["t"]
    if tracks[0]["t"] > TRACK_END_TOLERANCE:
        raise HTTPException(status_code=400, detail="训练轨迹缺少起飞阶段")
    if abs(tracks[-1]["t"] - data.duration_sec) > TRACK_END_TOLERANCE:
        raise HTTPException(status_code=400, detail="训练轨迹结束时间与成绩不一致")

    n = len(tracks)
    if n > 2:
        avg_gap = duration / (n - 1)
        if avg_gap < TRACK_MIN_INTERVAL or avg_gap > TRACK_MAX_INTERVAL:
            # 采样密度异常：不影响成绩真实性，标记供后台研判
            flags.append("track_density")

    # 抽查：每个心跳时刻无人机应位于轨迹插值位置附近
    soft_hit = False
    for f in trace.frames:
        interp = _interp_track(tracks, f.t)
        if interp is None:
            continue
        dist = math.dist((f.x, f.y, f.z), interp)
        if dist > TRACK_HARD_DEV:
            raise HTTPException(status_code=400,
                                detail="飞行轨迹与过程记录不一致，请重新训练")
        if dist > TRACK_SOFT_DEV:
            soft_hit = True
    if soft_hit:
        flags.append("track_soft")


# ---------- 主入口 ----------

def validate_submission(
    mission: TrainingSession,
    sess: TrainingSession,
    data: SessionSubmitIn,
    trace: SessionTrace | None,
    wall_now: float,
) -> CheckResult:
    """对一次非 abort 提交做完整校验。mission/sess 命名按调用方实参传入。"""
    m = mission
    flags: list[str] = []
    detail: dict = {}

    # 规则 1：基础范围
    if data.duration_sec < 1:
        raise HTTPException(status_code=400, detail="训练时长异常，请重新训练")
    if data.duration_sec > m.time_limit_sec:
        raise HTTPException(status_code=400, detail="训练用时超过科目时限")
    if data.waypoints_reached > max(data.waypoints_total, sess.waypoints_total or 0):
        raise HTTPException(status_code=400, detail="航点完成数据异常")

    # 规则 2/3：过程证据（至少 1 次心跳证明真实开飞）
    if trace is None or not trace.frames:
        raise HTTPException(status_code=400, detail="缺少训练过程数据，请重新训练")

    if data.duration_sec > 10:
        need = math.ceil(data.duration_sec / 5.0) - 2
        if len(trace.frames) < need:
            raise HTTPException(status_code=400,
                                detail="训练过程数据不完整，请检查网络后重新训练")
        wall = trace.active_wall_sec(wall_now)
        if abs(data.duration_sec - wall) > WALL_TOLERANCE_SEC:
            raise HTTPException(status_code=400,
                                detail="训练时长与服务器记录相差过大，请重新训练")

    # CAAC 科目不可能快于科目逻辑最短时间
    if m.mission_type in CAAC_TYPES:
        min_dur = _caac_min_duration(m)
        if data.duration_sec < min_dur - 2:
            raise HTTPException(status_code=400, detail="完成时间不符合该科目的飞行要求")

    # 规则 4：碰撞/越线只可多报不可少报
    if data.collisions < trace.max_collisions():
        raise HTTPException(status_code=400, detail="碰撞记录与过程数据不一致")
    if data.off_path_count < trace.max_off_path():
        raise HTTPException(status_code=400, detail="越线记录与过程数据不一致")

    # 规则 5：服务端复算偏差
    last = trace.last_frame()
    if m.mission_type in CAAC_TYPES:
        server_avg = sum(
            _caac_frame_dev(f.x, f.y, f.z, m) for f in trace.frames
        ) / len(trace.frames)
        diff = abs(data.landing_accuracy_m - server_avg)
        detail["server_dev"] = round(server_avg, 2)
        if diff > CAAC_DEV_SOFT:
            raise HTTPException(status_code=400, detail="落点精度数据与过程记录不一致")
        if diff > CAAC_DEV_HARD:
            flags.append("acc_soft")
    else:
        wp = _land_waypoint(m)
        if wp and last is not None:
            # 2D：心跳 z 对应画布 y；与前端 hypot(drone.x-wp.x, drone.y-wp.y) 一致
            server_dev = math.hypot(last.x - wp["x"], last.z - wp["y"])
            diff = abs(data.landing_accuracy_m - server_dev)
            detail["server_dev"] = round(server_dev, 2)
            if diff > LAND_DEV_SOFT:
                raise HTTPException(status_code=400, detail="落点精度数据与过程记录不一致")
            if diff > LAND_DEV_HARD:
                flags.append("acc_soft")

    # 规则 6：电量下限（机型差异化），与末帧观测做软校验
    rate = DRONE_BATTERY_RATE.get(sess.drone_model, 60.0)
    min_used = BATTERY_MIN_FACTOR * (data.duration_sec / m.time_limit_sec) * rate
    if data.battery_used_pct + 1 < min_used:
        raise HTTPException(status_code=400, detail="电量消耗数据异常")
    if last is not None:
        obs_used = 100.0 - last.battery
        if abs(data.battery_used_pct - obs_used) > BATTERY_SOFT_DIFF:
            flags.append("battery_soft")

    # 规则 7：replay 机型与开训机型一致
    if not data.replay or data.replay.get("model") != sess.drone_model:
        raise HTTPException(status_code=400, detail="训练记录信息缺失，请重新训练")

    # 规则 8：回放轨迹完整性与心跳抽查
    validate_tracks(data, trace, flags)

    return CheckResult(flags=flags, detail=detail)
