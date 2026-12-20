"""Metrics piggyback on real HUD work, never becoming a render source."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from test_app_data import AppManager, app_module
from widgets.text import TextWidget


class Finished(Exception):
    pass


class UiMetricsTests(unittest.TestCase):
    def run_frames(self, frames, enabled=True):
        app = object.__new__(AppManager)
        metrics = TextWidget("UI_METRICS", 0, 0, 173, 24, "UI --", 8)
        app.power = app_module.PowerManager(app)
        app._ui_metrics = metrics if enabled else None
        alarms = SimpleNamespace(dirty=False, visible=False)
        display = SimpleNamespace(last_flush_bytes=0)
        state = {"index": 0, "now": 0, "pending": False, "us_calls": 0}
        rendered = []

        async def wait():
            if state["index"] == len(frames):
                raise Finished()
            frame = frames[state["index"]]
            state["index"] += 1
            state["now"] = frame.get("now", 0)
            state["pending"] = frame.get("pixels", True)
            alarms.dirty = frame.get("footer", False)
            alarms.visible = frame.get("alarm", False)

        def render_metrics(target):
            rendered.append(metrics.text)
            metrics.dirty = False

        def render_hud():
            alarms.dirty = False

        def flush():
            display.last_flush_bytes = 100 if state["pending"] else 0
            state["pending"] = False
            return 1200

        metrics.render = render_metrics
        display.has_pending_pixels = lambda: state["pending"]
        display.flush = flush
        app.display = display
        app.hud = SimpleNamespace(widgets={"ALARMS": alarms}, render=render_hud)
        app._ui_ready = SimpleNamespace(wait=wait, clear=Mock(), set=Mock())
        app._tap_ms = None
        modulus = 1 << 30

        def ticks_diff(a, b):
            return (a - b + modulus // 2) % modulus - modulus // 2

        def ticks_us():
            if not enabled:
                raise AssertionError("Disabled metrics must not read the draw clock")
            result = (modulus - 1000 + state["us_calls"] * 2000) % modulus
            state["us_calls"] += 1
            return result

        with (
            patch.object(
                app_module.time, "ticks_ms", lambda: state["now"], create=True
            ),
            patch.object(
                app_module.time,
                "ticks_us",
                side_effect=ticks_us,
                create=True,
            ),
            patch.object(app_module.time, "ticks_diff", ticks_diff, create=True),
            patch.object(app_module.settings, "UI_PROFILE", False),
        ):
            with self.assertRaises(Finished):
                asyncio.run(app._ui_loop())
        app._ui_ready.set.assert_not_called()
        return metrics, rendered

    def test_disabled_does_not_read_metrics_clock(self):
        metrics, rendered = self.run_frames([{}], enabled=False)
        self.assertEqual(rendered, [])
        self.assertEqual(metrics.text, "UI --")

    def test_no_pixel_work_does_not_render_or_count_metrics(self):
        metrics, rendered = self.run_frames(
            [
                {"now": 0},
                {"now": 1000, "pixels": False},
                {"now": 2000},
            ]
        )
        self.assertEqual(len(rendered), 2)
        self.assertEqual(metrics.text, "0.5/s D2 L999")
        self.assertLessEqual(len(metrics.text) * 8, metrics.w - 2 * metrics.padding)

    def test_reminder_priority_and_restore_even_when_text_unchanged(self):
        _, rendered = self.run_frames(
            [
                {"now": 0},
                {"now": 1000},
                {"now": 2000, "alarm": True, "footer": True},
                {"now": 3000, "footer": True},
            ]
        )
        self.assertEqual(len(rendered), 3)
        self.assertEqual(rendered[-1], "1.0/s D2 L999")

    def test_rate_across_tick_wrap(self):
        metrics, _ = self.run_frames([{"now": (1 << 30) - 500}, {"now": 500}])
        self.assertEqual(metrics.text, "1.0/s D2 L999")

    def test_idle_only_waits_and_never_renders(self):
        metrics, rendered = self.run_frames([])
        self.assertEqual(rendered, [])
        self.assertEqual(metrics.text, "UI --")


if __name__ == "__main__":
    unittest.main()
