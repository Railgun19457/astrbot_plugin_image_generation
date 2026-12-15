"""Per-executor resource groups. No locks shared across hosts or event loops."""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass
from email.utils import parsedate_to_datetime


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
            if submit:
                await asyncio.sleep(max(0, self.next_submit - time.monotonic()))
            async with self.changed:
                await self.changed.wait_for(lambda: not limit or self.requests < limit)
                self.requests += 1
            try:
                if global_limit:
                    await global_limit.acquire()
            except BaseException:
                await self.release()
                raise
            if submit:
                self.next_submit = time.monotonic() + interval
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
    global_limit: asyncio.Semaphore | None = None

    def slot(self, *, submit=False):
        return self.group.slot(self.config, self.global_limit, submit=submit)
