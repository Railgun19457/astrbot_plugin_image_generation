"""Per-executor resource groups. No locks shared across hosts or event loops."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass
from email.utils import parsedate_to_datetime


class RequestLimit:
    """FIFO permits. Old holders still count when limits change."""

    def __init__(self, limit):
        self.active = 0
        self.waiting = deque()
        self.resize(limit)

    def resize(self, limit):
        self.limit = max(1, int(limit))
        self._grant()

    def _grant(self):
        while self.active < self.limit and self.waiting:
            waiter = self.waiting.popleft()
            if not waiter.done():
                self.active += 1
                waiter.set_result(True)

    async def acquire(self):
        waiter = asyncio.get_running_loop().create_future()
        self.waiting.append(waiter)
        self._grant()
        try:
            await waiter
        except asyncio.CancelledError:
            if not waiter.cancelled():
                self.release()
            else:
                if waiter in self.waiting:
                    self.waiting.remove(waiter)
            raise

    def release(self):
        if self.active <= 0:
            raise RuntimeError("请求许可重复释放")
        self.active -= 1
        self._grant()


def retry_after(value):
    if not value:
        return 0
    try:
        return (
            max(0, int(value))
            if value.isdigit()
            else max(0, parsedate_to_datetime(value).timestamp() - time.time())
        )
    except (ValueError, TypeError, OverflowError):
        return 0


def validate_schedule(item):
    if item.get("retry_policy", "legacy") not in (
        "legacy",
        "inherit",
        "disabled",
        "custom",
    ):
        raise ValueError("未知重试策略")
    for key in (
        "max_requests",
        "max_inflight",
        "min_interval_ms",
        "retry_backoff_ms",
        "retry_count",
        "task_timeout",
    ):
        v = item.get(key, 0)
        if type(v) is not int or not 0 <= v <= (
            20 if key == "retry_count" else 86400000
        ):
            raise ValueError(f"调度配置 {key} 超出范围")


def merge_limits(providers):
    """For a shared resource, apply the strictest nonzero limit consistently."""
    groups = {}
    for provider in providers:
        group = provider.extra.get("schedule_group")
        if group:
            if not isinstance(group, str):
                raise ValueError("调度组应为字符串")
            groups.setdefault(group, []).append(provider.extra)
    for members in groups.values():
        for key in ("max_inflight", "max_requests", "min_interval_ms"):
            values = [m[key] for m in members if m.get(key)]
            if values:
                limit = max(values) if key == "min_interval_ms" else min(values)
                for m in members:
                    m[key] = limit


class Group:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.changed = asyncio.Condition()
        self.next_submit = 0.0
        self.requests = 0
        self.remote = 0
        self.uncertain = 0

    @asynccontextmanager
    async def slot(self, config, global_limit=None, *, submit=False):
        limit = config.get("max_requests", 0)
        interval = config.get("min_interval_ms", 0) / 1000
        async with self.lock if submit else nullcontext():
            while True:
                if submit:
                    while (delay := self.next_submit - time.monotonic()) > 0:
                        await asyncio.sleep(delay)
                async with self.changed:
                    await self.changed.wait_for(
                        lambda: not limit or self.requests < limit
                    )
                    self.requests += 1
                try:
                    if global_limit:
                        await global_limit.acquire()
                except BaseException:
                    await self.release()
                    raise
                # A simultaneous response may have extended Retry-After while
                # this caller was waiting on the group/global semaphore.
                now = time.monotonic()
                if not submit or self.next_submit <= now:
                    if submit:
                        self.next_submit = now + interval
                    break
                if global_limit:
                    global_limit.release()
                await self.release()
        try:
            yield
        finally:
            if global_limit:
                global_limit.release()
            await self.release()

    async def release(self):
        async with self.changed:
            self.requests -= 1
            self.changed.notify_all()

    @asynccontextmanager
    async def inflight(self, limit):
        async with self.changed:
            await self.changed.wait_for(
                lambda: (
                    not limit
                    or self.remote + self.uncertain < limit
                    or self.uncertain >= limit
                )
            )
            if limit and self.uncertain >= limit:
                raise ValueError("远端额度待核实，请管理员确认未结束任务")
            self.remote += 1
        lease = Lease()
        try:
            yield lease
        finally:
            async with self.changed:
                self.remote -= 1
                if lease.pending:
                    self.uncertain += 1
                self.changed.notify_all()


@dataclass
class Lease:
    pending: bool = False


@dataclass
class Dispatch:
    group: Group
    config: dict
    global_limit: RequestLimit | asyncio.Semaphore | None = None

    def slot(self, *, submit=False):
        return self.group.slot(self.config, self.global_limit, submit=submit)
