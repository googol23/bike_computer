"""Exercise the shared host/device route preparation path without hardware."""

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str((Path(__file__).resolve().parents[2] / "firmware/esp32/src")))

from events import EventType
from gpx.navigation import NavigationStreamer
from gpx.route_cache import RouteEntry, prepare_route_steps, route_cache_signature
from widgets.route_list import RouteListWidget


class RoutePreparationTests(unittest.TestCase):
    def make_route(self, folder):
        path = Path(folder) / "test.gpx"
        path.write_text(
            "<gpx>\n<trk><trkseg>\n"
            + "".join(
                f'<trkpt lat="49.0" lon="{8 + i / 100000}"><ele>120</ele></trkpt>\n'
                for i in range(150)
            )
            + '</trkseg></trk>\n<rte>\n<rtept lat="49.0" lon="8.0">\n'
            "<desc>Turn left</desc>\n<gh:sign>-2</gh:sign>\n</rtept>\n</rte>\n</gpx>\n"
        )
        return RouteEntry("test", str(path), str(Path(folder) / "cache" / "test.bin"))

    def test_build_warm_cache_and_rebuild_truncation(self):
        with tempfile.TemporaryDirectory() as folder:
            route = self.make_route(folder)
            count = sum(1 for _ in prepare_route_steps(route))
            self.assertGreater(count, 5)
            self.assertEqual(route.metadata["point_count"], 150)
            binary = Path(route.cache_path)
            self.assertEqual(
                binary.with_suffix(".sha256").read_text(),
                route_cache_signature(route.gpx_path),
            )
            nav = NavigationStreamer(route.gpx_path, auto_build=False, load_now=False)
            nav.nav_path = str(binary.with_suffix(".nav"))
            list(nav.read_nav_steps())
            self.assertEqual(nav.nav_pts[0]["desc"], "Turn left")
            self.assertEqual(nav.nav_pts[0]["sign"], -2)
            self.assertLess(sum(1 for _ in prepare_route_steps(route)), count)
            binary.write_bytes(binary.read_bytes()[:-1])
            self.assertEqual(sum(1 for _ in prepare_route_steps(route)), count)

    def test_cancelled_build_does_not_publish_partial_artifacts(self):
        with tempfile.TemporaryDirectory() as folder:
            route = self.make_route(folder)
            steps = prepare_route_steps(route)
            cache_dir = Path(route.cache_path).parent
            while not list(cache_dir.glob("*.part")):
                next(steps)
            steps.close()
            self.assertFalse(list(cache_dir.iterdir()))

    def test_picker_displays_busy_and_accepts_back_during_preparation(self):
        async def run():
            picker = RouteListWidget(
                "routes", 0, 0, 320, 210, on_route_selected_async=lambda route: None
            )
            route = SimpleNamespace(name="test", metadata=None)
            picker.routes = [route]
            picker.routes_loaded = True
            picker.open()
            row = (picker.list_panel_x, picker.list_panel_y)
            with patch.object(
                asyncio, "sleep_ms", lambda _ms: asyncio.sleep(0), create=True
            ):
                picker.handle_touch(row, EventType.SINGLE_TAP)
                self.assertEqual(
                    picker.route_preview.error_message, "Preparing route..."
                )
                self.assertIsNone(picker.touch_target(row))
                task = picker._job
                await asyncio.sleep(0)
                picker.handle_touch(
                    (picker.button_exit.x, picker.button_exit.y), EventType.SINGLE_TAP
                )
                with self.assertRaises(asyncio.CancelledError):
                    await task
            self.assertFalse(picker.visible)
            self.assertIsNone(picker._job)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
