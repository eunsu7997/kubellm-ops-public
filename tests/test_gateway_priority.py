import asyncio

import pytest

from gateway.app.priority_queue import AdmissionRejected, PriorityQueue, trusted_priority


class Slots:
    def __init__(self, capacity):
        self.capacity = capacity
        self.active = 0
        self.queue = PriorityQueue(12, self.acquire)

    def acquire(self):
        if self.active == self.capacity:
            return None
        self.active += 1
        return self

    def release(self):
        self.active -= 1
        self.queue.dispatch()


async def connected():
    await asyncio.Event().wait()


def test_priority_requires_shared_secret():
    assert trusted_priority({"x-priority": "high"}, "a-long-local-test-secret") == "normal"
    assert trusted_priority({"x-priority": "high", "x-gateway-priority-token": "wrong"}, "a" * 16) == "normal"
    assert trusted_priority({"x-priority": "HIGH", "x-gateway-priority-token": "a" * 16}, "a" * 16) == "high"
    assert trusted_priority({"x-priority": "low"}, "") == "normal"


def test_weighted_queue_protects_high_and_services_low_under_continuous_high_demand():
    async def run():
        slots = Slots(1)
        initial = slots.acquire()
        order = []
        deadline = asyncio.get_running_loop().time() + 2

        async def handler(priority):
            slot = await slots.queue.wait(priority, deadline, connected)
            order.append(priority)
            slot.release()

        priorities = ["low", "normal", "low", "normal", *["high"] * 8]
        tasks = [asyncio.create_task(handler(priority)) for priority in priorities]
        await asyncio.sleep(0)
        initial.release()
        await asyncio.gather(*tasks)
        assert order[:7] == ["high", "normal", "high", "low", "high", "normal", "high"]
        assert len(order) == 12
        assert slots.active == 0

    asyncio.run(run())


def test_full_queue_expiration_and_disconnected_waiter_hand_back_reservation():
    async def run():
        slots = Slots(1)
        slots.queue.capacity = 1
        first = slots.acquire()
        loop = asyncio.get_running_loop()
        short_wait = asyncio.create_task(slots.queue.wait("low", loop.time() + 0.05, connected))
        await asyncio.sleep(0)
        with pytest.raises(AdmissionRejected, match="full"):
            await slots.queue.wait("high", loop.time() + 2, connected)
        with pytest.raises(AdmissionRejected, match="expired"):
            await short_wait
        assert len(slots.queue.queues["low"]) == 0

        left = asyncio.Event()

        async def disconnected():
            await left.wait()
            return {"type": "http.disconnect"}

        pending = asyncio.create_task(slots.queue.wait("high", loop.time() + 2, disconnected))
        await asyncio.sleep(0)
        left.set()
        await asyncio.sleep(0)
        first.release()
        with pytest.raises(AdmissionRejected, match="disconnected"):
            await pending
        assert slots.active == 0
        assert len(slots.queue.queues["high"]) == 0

    asyncio.run(run())


def test_cancelling_after_reservation_releases_slot():
    async def run():
        slots = Slots(1)
        first = slots.acquire()
        pending = asyncio.create_task(slots.queue.wait("high", asyncio.get_running_loop().time() + 2, connected))
        await asyncio.sleep(0)
        first.release()
        pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pending
        assert slots.active == 0

    asyncio.run(run())
