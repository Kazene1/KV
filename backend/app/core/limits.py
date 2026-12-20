"""进程内滑动窗口限流。

应用以单 worker 运行（systemd 默认 ``--workers 1``），所以内存计数就是全局计数。
需要多 worker 时把 ``limits`` 换成 Redis/SQLite 实现即可，调用方不用改。
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Deque


class SlidingWindow:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, Deque[float]] = {}

    def hit(self, key: str, limit: int, window_seconds: float) -> tuple[bool, int]:
        """记一次事件。返回 ``(是否放行, 剩余次数)``。"""
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._events.get(key)
            if bucket is None:
                bucket = self._events[key] = deque()
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return False, 0
            bucket.append(now)
            if len(self._events) > 5000:  # 简单的内存上限保护
                for stale in [k for k, v in self._events.items() if not v or v[-1] < cutoff]:
                    self._events.pop(stale, None)
            return True, limit - len(bucket)

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def retry_after(self, key: str, window_seconds: float) -> int:
        with self._lock:
            bucket = self._events.get(key)
            if not bucket:
                return 0
            return max(1, int(window_seconds - (time.monotonic() - bucket[0])))


#: 共享实例：登录、评论、公开 API、上传各用不同前缀。
window = SlidingWindow()


class RateLimited(Exception):
    def __init__(self, retry_after: int, message: str = "请求过于频繁，请稍后再试") -> None:
        super().__init__(message)
        self.retry_after = retry_after
        self.message = message
