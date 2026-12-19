"""Host checks for touch debounce, target ownership, and event queue expiry."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str((Path(__file__).resolve().parents[2] / "firmware/esp32/src")))

import events
from events import EventQueue
from touch_handler import TouchHandler


class TouchTests(unittest.TestCase):
    def setUp(self):
        self.left = object()
        self.right = object()
        self.taps = []
        self.touch = TouchHandler(
            lambda p: self.left if p[0] < 50 else self.right, self.taps.append
        )

    def samples(self, *points):
        for point in points:
            self.touch.update(point)

    def test_press_and_release_bounce_produce_one_immediate_tap(self):
        p = (30, 40)
        self.samples(p, p, None, p, p, None)
        self.assertEqual(self.taps, [])
        self.samples(None)
        self.assertEqual(self.taps, [p])
        self.samples(None, None, p, p, None, None)
        self.assertEqual(self.taps, [p, p])

    def test_single_sample_drag_off_and_invalid_contact_do_not_activate(self):
        p = (30, 40)
        q = (70, 40)
        self.samples(
            p, None, None, p, p, q, p, None, None, p, p, False, p, p, None, None
        )
        self.assertEqual(self.taps, [])

    def test_press_feedback_is_immediate_and_clears_before_action(self):
        events_seen = []
        self.touch.on_press = lambda target, point, pressed: events_seen.append((target, point, pressed))
        self.touch.on_tap = lambda point: events_seen.append(("tap", point))
        p = (30, 40)
        q = (70, 40)
        self.samples(p)
        self.assertEqual(events_seen, [(self.left, p, True)])
        self.samples(p, None)
        self.assertEqual(events_seen, [(self.left, p, True)])
        self.samples(None)
        self.assertEqual(events_seen, [(self.left, p, True), (self.left, p, False), ("tap", p)])
        for invalid in (q, False):
            events_seen.clear()
            self.samples(p, p, invalid, p, None, None)
            self.assertEqual(events_seen, [(self.left, p, True), (self.left, p, False)])
        events_seen.clear()
        self.samples(p, None, None)
        self.assertEqual(events_seen, [(self.left, p, True), (self.left, p, False)])

    def test_replaced_target_cannot_receive_an_old_press(self):
        p = (30, 40)
        self.samples(p, p, None)
        self.left = object()
        self.samples(None)
        self.assertEqual(self.taps, [])

    def test_stale_event_and_queue_capacity(self):
        queue = EventQueue(size=1)
        with (
            patch.object(events.time, "ticks_ms", return_value=0, create=True) as clock,
            patch.object(events.time, "ticks_diff", lambda a, b: a - b, create=True),
        ):
            self.assertTrue(queue.post_single_tap(1, 1))
            self.assertFalse(queue.post_single_tap(2, 2))
            clock.return_value = 501
            self.assertIsNone(queue.get())
            self.assertTrue(queue.empty())


if __name__ == "__main__":
    unittest.main()
