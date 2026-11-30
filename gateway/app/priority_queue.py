"""Bounded weighted round-robin admission with cancellation-safe slot ownership."""

import asyncio
import hmac
from collections import deque
from dataclasses import dataclass

from .metrics import PRIORITY_ADMISSIONS, PRIORITY_WAIT, QUEUE_DEPTH

PRIORITIES = ("high", "normal", "low")
SCHEDULE = ("high", "normal", "high", "low", "high", "normal", "high")


class AdmissionRejected(Exception):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def trusted_priority(headers, token):
    if not token:
        return "normal"
    presented = headers.get("x-gateway-priority-token", "")
    if not hmac.compare_digest(token.encode("utf-8"), presented.encode("utf-8")):
        return "normal"
    priority = headers.get("x-priority", "normal").lower()
    return priority if priority in PRIORITIES else "normal"


@dataclass(eq=False)
class _Waiter:
    ready: asyncio.Future
    deadline: float


class PriorityQueue:
    def __init__(self, capacity, acquire):
        self.capacity = capacity
        self.acquire = acquire
        self.queues = {priority: deque() for priority in PRIORITIES}
        self.cursor = 0
        for priority in PRIORITIES:
            QUEUE_DEPTH.labels(priority=priority).set(0)

    async def wait(self, priority, deadline, receive):
        loop = asyncio.get_running_loop()
        entered = loop.time()
        self.dispatch()
        if deadline <= entered:
            PRIORITY_ADMISSIONS.labels(priority=priority, outcome="expired").inc()
            raise AdmissionRejected("expired")
        if not any(self.queues.values()) and (slot := self.acquire()) is not None:
            PRIORITY_ADMISSIONS.labels(priority=priority, outcome="admitted").inc()
            PRIORITY_WAIT.labels(priority=priority).observe(0)
            return slot
        if sum(map(len, self.queues.values())) >= self.capacity:
            PRIORITY_ADMISSIONS.labels(priority=priority, outcome="full").inc()
            raise AdmissionRejected("full")

        queue = self.queues[priority]
        waiter = _Waiter(loop.create_future(), deadline)
        queue.append(waiter)
        self._update_depth(priority)
        disconnect = asyncio.create_task(_wait_for_disconnect(receive))
        claimed = False
        outcome = "disconnected"
        try:
            done, _ = await asyncio.wait(
                (waiter.ready, disconnect), timeout=max(0, deadline - loop.time()),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if disconnect in done:
                disconnect.result()
                raise AdmissionRejected("disconnected")
            if waiter.ready not in done or loop.time() >= deadline:
                outcome = "expired"
                raise AdmissionRejected("expired")
            slot = waiter.ready.result()
            if slot is None:
                outcome = "expired"
                raise AdmissionRejected("expired")
            outcome = "admitted"
            claimed = True
            PRIORITY_WAIT.labels(priority=priority).observe(loop.time() - entered)
            return slot
        finally:
            disconnect.cancel()
            try:
                await asyncio.gather(disconnect, return_exceptions=True)
            except asyncio.CancelledError:
                claimed = False
                outcome = "disconnected"
                raise
            finally:
                if waiter in queue:
                    queue.remove(waiter)
                    self._update_depth(priority)
                if not claimed and waiter.ready.done() and (slot := waiter.ready.result()) is not None:
                    slot.release()
                PRIORITY_ADMISSIONS.labels(priority=priority, outcome=outcome).inc()

    def dispatch(self):
        now = asyncio.get_running_loop().time()
        for priority, queue in self.queues.items():
            # Queue wait budgets can vary with the remaining end-to-end deadline.
            expired = [item for item in queue if item.deadline <= now]
            for item in expired:
                queue.remove(item)
                item.ready.set_result(None)
            if expired:
                self._update_depth(priority)

        while any(self.queues.values()):
            slot = self.acquire()
            if slot is None:
                break
            for _ in SCHEDULE:
                priority = SCHEDULE[self.cursor]
                self.cursor = (self.cursor + 1) % len(SCHEDULE)
                queue = self.queues[priority]
                if queue:
                    queue.popleft().ready.set_result(slot)
                    self._update_depth(priority)
                    break

    def _update_depth(self, priority):
        QUEUE_DEPTH.labels(priority=priority).set(len(self.queues[priority]))


async def _wait_for_disconnect(receive):
    while (await receive())["type"] != "http.disconnect":
        pass
