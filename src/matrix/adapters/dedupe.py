"""事件去重：飞书在未收到 ack 时会重投同一 event_id。"""

from __future__ import annotations

import threading
from collections import OrderedDict


class EventDedupe:
    """定长 LRU 去重表。线程安全，供 SDK 回调线程与主事件循环共用。"""

    def __init__(self, capacity: int = 2000) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self._capacity = capacity
        self._seen: OrderedDict[str, float] = OrderedDict()
        self._lock = threading.Lock()

    def first_time(self, event_id: str) -> bool:
        """首次见到返回 True；重复投递返回 False。"""
        if not event_id:
            return True
        with self._lock:
            if event_id in self._seen:
                self._seen.move_to_end(event_id)
                return False
            self._seen[event_id] = 0.0
            while len(self._seen) > self._capacity:
                self._seen.popitem(last=False)
            return True

    def __len__(self) -> int:
        with self._lock:
            return len(self._seen)
