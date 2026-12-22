"""Tests for optional replay-aware UI event coalescing."""

import types
import unittest

from render_gate import ReplayRenderEvent


class Event:
    def __init__(self):
        self.flag = False

    def set(self):
        self.flag = True

    def clear(self):
        self.flag = False

    def is_set(self):
        return self.flag

    async def wait(self):
        return self.flag


def fixture(deadline=50000):
    app = types.SimpleNamespace(
        pending=None,
        tap_pending=None,
        touch_handler=types.SimpleNamespace(active=False),
        hud=types.SimpleNamespace(_button_feedback=None),
        finished=Event(),
        next_fix_due_us=deadline,
    )
    clock = types.SimpleNamespace(
        ticks_us=lambda: 0, ticks_diff=lambda end, begin: end - begin
    )
    return app, clock


class RenderTests(unittest.IsolatedAsyncioTestCase):
    async def test_nonurgent_coalescing_and_event_interface(self):
        app, clock = fixture()
        waits = []

        async def waiter(wake, milliseconds):
            waits.append(milliseconds)

        event = Event()
        gate = ReplayRenderEvent(event, app, clock, Event(), waiter)
        gate.set()
        self.assertTrue(gate.is_set())
        await gate.wait()
        self.assertEqual(waits, [51])
        self.assertEqual(gate.coalesced, 1)
        gate.clear()
        self.assertFalse(gate.is_set())

    async def test_urgent_and_outside_window_are_not_deferred(self):
        async def waiter(*args):
            self.fail("urgent or out-of-window update deferred")

        for reason in (
            "fix",
            "tap",
            "press",
            "feedback",
            "finished",
            "none",
            "past",
            "far",
        ):
            with self.subTest(reason=reason):
                app, clock = fixture()
                if reason == "fix":
                    app.pending = (1, 2)
                if reason == "tap":
                    app.tap_pending = (1, "target")
                if reason == "press":
                    app.touch_handler.active = True
                if reason == "feedback":
                    app.hud._button_feedback = object()
                if reason == "finished":
                    app.finished.set()
                if reason == "none":
                    app.next_fix_due_us = None
                if reason == "past":
                    app.next_fix_due_us = -1
                if reason == "far":
                    app.next_fix_due_us = 200000
                gate = ReplayRenderEvent(Event(), app, clock, Event(), waiter)
                await gate.wait()
                self.assertEqual(gate.coalesced, 0)

    async def test_new_tap_interrupts_a_nonurgent_wait(self):
        app, clock = fixture()
        wake = Event()
        gate = None

        async def waiter(event, milliseconds):
            self.assertIs(event, wake)
            self.assertFalse(event.is_set())
            app.tap_pending = (1, "Ride")
            gate.set()
            self.assertTrue(event.is_set())

        gate = ReplayRenderEvent(Event(), app, clock, wake, waiter)
        await gate.wait()
        self.assertEqual(gate.coalesced, 1)


if __name__ == "__main__":
    unittest.main()
