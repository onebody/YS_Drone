"""训练心跳的进程内证据缓存。

- 每个进行中的会话保留最近 12 帧（约 60s），用于 submit 时服务端复算
- 记录首/末帧的服务端 monotonic 时间，用于推算真实飞行时长（墙钟）
- 单进程部署足够；进程重启后受影响会话在 submit/查询时按超时判 abort
"""
import threading
import time
from collections import deque
from dataclasses import dataclass, field

# 客户端上报间隔；同会话两次心跳的最小服务端间隔（防刷）
HEARTBEAT_INTERVAL_SEC = 5.0
HEARTBEAT_MIN_GAP_SEC = 3.0
# 超过此时长无心跳，会话懒清理为 aborted
HEARTBEAT_TIMEOUT_SEC = 30.0
# 每会话保留帧数（5s × 12 = 60s 滑动窗口）
MAX_FRAMES = 12


@dataclass
class Frame:
    t: float                 # 客户端飞行计时
    x: float
    y: float                 # 3D: 高度；2D: 高度
    z: float                 # 3D: 水平 z；2D: 画布 y
    battery: float           # 剩余电量 %
    collisions: int
    off_path: int
    recv_ts: float = 0.0     # 服务端接收 monotonic


@dataclass
class SessionTrace:
    frames: deque = field(default_factory=lambda: deque(maxlen=MAX_FRAMES))
    first_recv_ts: float = 0.0
    last_recv_ts: float = 0.0

    def add(self, frame: Frame) -> None:
        if self.first_recv_ts == 0.0:
            self.first_recv_ts = frame.recv_ts
        self.last_recv_ts = frame.recv_ts
        self.frames.append(frame)

    def active_wall_sec(self, now: float) -> float:
        """真实飞行墙钟 = 末帧-首帧服务端跨度 + 一个上报间隔（首帧前的飞行）。"""
        if not self.frames:
            return 0.0
        return max(0.0, self.last_recv_ts - self.first_recv_ts) + HEARTBEAT_INTERVAL_SEC

    def max_collisions(self) -> int:
        return max((f.collisions for f in self.frames), default=0)

    def max_off_path(self) -> int:
        return max((f.off_path for f in self.frames), default=0)

    def last_frame(self) -> Frame | None:
        return self.frames[-1] if self.frames else None


class HeartbeatStore:
    def __init__(self) -> None:
        self._traces: dict[int, SessionTrace] = {}
        self._lock = threading.Lock()

    def add(self, session_id: int, frame: Frame) -> bool:
        """写入一帧。返回 False 表示触发限速（间隔过短，丢弃）。"""
        with self._lock:
            trace = self._traces.setdefault(session_id, SessionTrace())
            now = frame.recv_ts
            if trace.frames and (now - trace.last_recv_ts) < HEARTBEAT_MIN_GAP_SEC:
                return False
            trace.add(frame)
            return True

    def get(self, session_id: int) -> SessionTrace | None:
        with self._lock:
            return self._traces.get(session_id)

    def drop(self, session_id: int) -> None:
        with self._lock:
            self._traces.pop(session_id, None)


store = HeartbeatStore()


def now_monotonic() -> float:
    return time.monotonic()
