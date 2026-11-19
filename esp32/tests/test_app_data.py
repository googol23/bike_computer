"""Host-side checks for the app's location contract and source selection."""

import asyncio
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# The app imports the hardware-backed HUD, but these tests only exercise data flow.
with patch.dict(
    sys.modules, {"hud": types.ModuleType("hud"), "mem": types.ModuleType("mem")}
):
    sys.modules["hud"].Hud = type("Hud", (), {})
    import app as app_module

    AppManager = app_module.AppManager

from events import EventType
from gpx.route_recorder import RouteRecorder
from widgets.timer import TimerWidget


class FakeTimer:
    def __init__(self):
        self.running = True
        self.paused = False

    def start(self):
        self.running = True

    def is_running(self):
        return self.running

    def is_paused(self):
        return self.paused

    def toggle_pause(self):
        self.paused = not self.paused


class FakeWidget:
    def __init__(self):
        self.updates = []

    def update(self, value):
        self.updates.append(value)


class FakeRecorder:
    def __init__(self):
        self.fixes = []

    def add_point(self, fix):
        self.fixes.append(fix)


class AppDataTests(unittest.TestCase):
    def setUp(self):
        self.app = object.__new__(AppManager)
        self.app.timer = FakeTimer()
        self.app.recorder = FakeRecorder()
        self.app._last_lat = None
        self.app._last_lon = None
        self.app._last_vel = None
        self.app._avg_vel = 0
        self.app._total_distance = 0
        self.app._n_points = 0
        self.app.hud = SimpleNamespace(
            widgets={
                name: FakeWidget()
                for name in ("SPEED", "AVG. SPEED", "DISTANCE", "NAVIGATION")
            }
        )

    def test_gnss_contract_filter_speed_and_recorder(self):
        fix = {"fix": 3, "h_acc": 4, "lat": 49.0, "lon": 8.0, "speed": 10.0}
        self.assertFalse(self.app._process_gnss_fix(None))
        self.assertFalse(self.app._process_gnss_fix(dict(fix, fix=2)))
        self.assertFalse(self.app._process_gnss_fix(dict(fix, h_acc=50)))
        self.assertTrue(self.app._process_gnss_fix(fix))
        self.assertAlmostEqual(self.app.hud.widgets["SPEED"].updates[-1][0], 36.0)
        self.assertEqual(self.app.recorder.fixes, [fix])
        self.assertEqual(self.app._n_points, 1)
        self.assertTrue(self.app._process_gnss_fix(fix))
        self.assertEqual(self.app._n_points, 1)  # Duplicate coordinates.

    def test_real_recorder_path_with_synthetic_valid_fixes(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "ride.gpx"
            self.app.recorder = RouteRecorder(str(output), buffer_size=4)
            self.assertTrue(self.app.recorder.start())
            fix = {
                "fix": 3,
                "h_acc": 4,
                "lat": 49.0,
                "lon": 8.0,
                "speed": 5.0,
                "alt": 100.0,
            }
            self.assertTrue(self.app._process_gnss_fix(fix))
            self.assertTrue(self.app.recorder.pause())
            self.app._process_gnss_fix(dict(fix, lat=49.0001, lon=8.0001))
            self.assertTrue(self.app.recorder.resume())
            self.app._process_gnss_fix(dict(fix, lat=49.0002, lon=8.0002))
            self.assertTrue(self.app.recorder.stop())
            self.assertTrue(self.app.recorder.save())
            points = (
                ET.parse(output)
                .getroot()
                .findall(".//{http://www.topografix.com/GPX/1/1}trkpt")
            )
            self.assertEqual(len(points), 2)
            self.assertEqual(
                [float(point.attrib["lat"]) for point in points], [49.0, 49.0002]
            )

    def test_pause_does_not_bridge_distance_without_samples_while_paused(self):
        self.app.on_gpx(49.0, 8.0, 25, 2)
        widget = TimerWidget(
            "TIMER",
            0,
            0,
            160,
            55,
            timer=self.app.timer,
            on_pause=self.app._clear_position_anchor,
        )
        widget.handle_touch((10, 10), EventType.SINGLE_TAP)
        self.assertIsNone(self.app._last_lat)
        self.app.on_gpx(49.1, 8.1, 25, 2)
        self.assertEqual(self.app._n_points, 1)
        widget.handle_touch((10, 10), EventType.SINGLE_TAP)
        self.app.on_gpx(49.2, 8.2, 25, 2)
        self.assertEqual(self.app._total_distance, 0)
        self.assertEqual(self.app._n_points, 2)

    def test_source_selection_defaults_to_none_and_rejects_unknown(self):
        async def check(source):
            tasks = []

            def capture(coro):
                tasks.append(coro.cr_code.co_name)
                coro.close()

            with (
                patch.object(app_module.settings, "POSITION_SOURCE", source),
                patch.object(app_module.asyncio, "create_task", side_effect=capture),
                patch.object(
                    app_module.asyncio,
                    "sleep",
                    new_callable=AsyncMock,
                    side_effect=RuntimeError("stop test loop"),
                ),
            ):
                if source == "invalid":
                    with self.assertRaisesRegex(ValueError, "Unknown position source"):
                        await self.app.run()
                else:
                    with self.assertRaisesRegex(RuntimeError, "stop test loop"):
                        await self.app.run()
            return tasks

        self.assertEqual(len(asyncio.run(check("none"))), 4)
        self.assertIn("_gnss_loop", asyncio.run(check("gnss")))
        self.assertIn("gnss_sim_loop", asyncio.run(check("gpx_sim")))
        self.assertEqual(asyncio.run(check("invalid")), [])

    def test_swipe_switches_panels_but_not_behind_route_list(self):
        class Panel:
            def __init__(self, visible):
                self.visible = visible
                self.route_list = SimpleNamespace(visible=False)

            def contains_point(self, point):
                return 0 <= point[0] < 320 and 125 <= point[1] < 450

            def open(self):
                self.visible = True

            def close(self):
                self.visible = False

        nav = Panel(True)
        recorder = Panel(False)
        self.app.hud.widgets.update(NAVIGATION=nav, ROUTE_RECORDER=recorder)
        left = SimpleNamespace(x=200, y=200, x2=70, y2=210)
        right = SimpleNamespace(x=70, y=200, x2=200, y2=210)
        nav.route_list.visible = True
        self.app._handle_swipe(left)
        self.assertTrue(nav.visible)
        self.assertFalse(recorder.visible)
        nav.route_list.visible = False
        self.app._handle_swipe(left)
        self.assertFalse(nav.visible)
        self.assertTrue(recorder.visible)
        self.app._handle_swipe(right)
        self.assertTrue(nav.visible)
        self.assertFalse(recorder.visible)

    def test_simulation_yields_and_never_records(self):
        app = self.app

        class Route:
            def __init__(self, path):
                self.rcb = SimpleNamespace(n=2, close=self.close)
                self.closed = False

            def close(self):
                self.closed = True

            def get_point(self, index):
                return (49.0, 8.0, 0) if index == 0 else (49.1, 8.1, 0)

        route = Route("sample")

        async def check():
            with (
                patch.object(app_module, "GPXStreamer", return_value=route),
                patch.object(
                    app_module.asyncio, "sleep", new_callable=AsyncMock
                ) as sleep,
            ):
                await app.gnss_sim_loop()
            self.assertEqual(sleep.await_count, 2)

        asyncio.run(check())
        self.assertTrue(route.closed)
        self.assertEqual(app._n_points, 3)
        self.assertEqual(app.recorder.fixes, [])
        self.assertEqual(app.hud.widgets["NAVIGATION"].updates[-1], (49.1, 8.1))


if __name__ == "__main__":
    unittest.main()
