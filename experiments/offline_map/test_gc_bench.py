"""Deterministic tests for the finite-replay GC slack policy."""

import unittest

from idle_gc import SlackGC


class Clock:
    now = 0

    def ticks_us(self):
        return self.now

    def ticks_diff(self, end, begin):
        return end - begin


class GC:
    def __init__(self, clock, enabled=True):
        self.clock, self.enabled = clock, enabled
        self.allocated = 100
        self.collect_us = 40000
        self.fail = False

    def isenabled(self):
        return self.enabled

    def mem_alloc(self):
        return self.allocated

    def disable(self):
        self.enabled = False

    def enable(self):
        self.enabled = True

    def collect(self):
        if self.fail:
            raise MemoryError("fixture GC error")
        self.clock.now += self.collect_us
        self.allocated = 100


class GCTests(unittest.TestCase):
    def test_budget_threshold_and_restore(self):
        clock = Clock()
        gc = GC(clock)
        policy = SlackGC(gc, clock, threshold=200)
        policy.start()
        self.assertFalse(gc.enabled)
        self.assertEqual(policy.initial_us, 40000)
        self.assertEqual(policy.poll(clock.now + 200000), 0)
        gc.allocated += 200
        self.assertEqual(policy.poll(clock.now + 60000), 0)
        self.assertEqual(policy.deferred, 1)
        self.assertEqual(policy.poll(clock.now + 100000), 40000)
        self.assertEqual(
            (policy.count, policy.total_us, policy.max_us), (1, 40000, 40000)
        )
        policy.restore()
        self.assertTrue(gc.enabled)
        self.assertEqual(policy.poll(clock.now + 100000), 0)

    def test_adapts_to_longer_collection(self):
        clock = Clock()
        gc = GC(clock)
        policy = SlackGC(gc, clock, threshold=200)
        policy.start()
        gc.allocated += 200
        gc.collect_us = 60000
        self.assertEqual(policy.poll(clock.now + 100000), 60000)
        gc.allocated += 200
        self.assertEqual(policy.poll(clock.now + 90000), 0)  # 60k*1.25 + 20k = 95k
        policy.restore()

    def test_initially_disabled_mode_is_preserved(self):
        clock = Clock()
        gc = GC(clock, enabled=False)
        policy = SlackGC(gc, clock)
        policy.start()
        policy.restore()
        self.assertFalse(gc.enabled)

    def test_failed_collection_propagates_and_can_restore(self):
        clock = Clock()
        gc = GC(clock)
        policy = SlackGC(gc, clock, threshold=200)
        policy.start()
        gc.allocated += 200
        gc.fail = True
        with self.assertRaises(MemoryError):
            policy.poll(clock.now + 100000)
        policy.restore()
        self.assertTrue(gc.enabled)


if __name__ == "__main__":
    unittest.main()
