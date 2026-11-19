"""Touch/event queue integration checks using a deterministic millisecond clock."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import events
import touch_handler
from events import EventQueue, EventType
from touch_handler import TouchHandler


class Clock:
    def __init__(self):
        self.ms = 0

    def ticks_ms(self):
        return self.ms

    @staticmethod
    def ticks_diff(a, b):
        return a - b


class TouchEventTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.patches = [
            patch.object(module.time, "ticks_ms", self.clock.ticks_ms, create=True)
            for module in (events, touch_handler)
        ] + [
            patch.object(module.time, "ticks_diff", self.clock.ticks_diff, create=True)
            for module in (events, touch_handler)
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        self.queue = EventQueue(size=10)
        self.touch = TouchHandler(self.queue)

    def advance(self, ms):
        self.clock.ms += ms

    def test_single_double_long_swipe_and_stale_event(self):
        self.touch.update((30, 40))
        self.touch.update(None)
        self.advance(210)
        self.touch.update(None)
        single = self.queue.get()
        self.assertEqual(
            (single.type, single.x, single.y), (EventType.SINGLE_TAP, 30, 40)
        )
        self.queue.release(single)

        self.touch.update((30, 40))
        self.touch.update(None)
        self.advance(60)
        self.touch.update((32, 40))
        self.touch.update(None)
        double = self.queue.get()
        self.assertEqual(double.type, EventType.DOUBLE_TAP)
        self.queue.release(double)

        self.touch.update((40, 50))
        self.advance(810)
        self.touch.update((40, 50))
        self.touch.update(None)
        long_press = self.queue.get()
        self.assertEqual(long_press.type, EventType.LONG_PRESS)
        self.queue.release(long_press)
        self.assertTrue(self.queue.empty())

        self.touch.update((150, 100))
        self.touch.update((20, 110))
        self.touch.update(None)
        swipe = self.queue.get()
        self.assertEqual(
            (swipe.type, swipe.x, swipe.y, swipe.x2, swipe.y2),
            (EventType.SWIPE, 150, 100, 20, 110),
        )
        self.queue.release(swipe)

        self.queue.post_single_tap(1, 1)
        self.advance(501)
        self.assertIsNone(self.queue.get())
        self.assertTrue(self.queue.empty())

    def test_gesture_movement_and_queue_capacity(self):
        self.touch.update((20, 20))
        self.touch.update((40, 60))  # Too far for a tap, not horizontal swipe.
        self.touch.update(None)
        self.advance(210)
        self.touch.update(None)
        self.assertTrue(self.queue.empty())
        queue = EventQueue(size=1)
        self.assertTrue(queue.post_single_tap(1, 1))
        self.assertFalse(queue.post_single_tap(2, 2))
        event = queue.get()
        self.assertEqual((event.x, event.y), (1, 1))
        queue.release(event)


if __name__ == "__main__":
    unittest.main()
