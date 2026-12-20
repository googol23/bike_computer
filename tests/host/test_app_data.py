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

sys.path.insert(0, str((Path(__file__).resolve().parents[2] / "firmware/esp32/src")))

with patch.dict(sys.modules, {"mem": types.ModuleType("mem")}):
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
        self.enabled = True
        self.visible = False
        self.text = None

    def set_text(self, text):
        self.text = text

    def update(self, value):
        self.updates.append(value)


class FakeRecorder:
    def __init__(self):
        self.fixes = []
        self.state = RouteRecorder.READY

    def add_point(self, fix):
        self.fixes.append(fix)


class AppDataTests(unittest.TestCase):
    def setUp(self):
        self.app = object.__new__(AppManager)
        self.app.charger = None
        self.app.power = app_module.PowerManager(self.app)
        self.app.timer = FakeTimer()
        self.app.sensors = []
        self.app.recorder = FakeRecorder()
        self.app._last_lat = None
        self.app._last_lon = None
        self.app._last_vel = None
        self.app._gps_status = "GPS off"
        self.app._last_fix_ms = None
        self.app._ui_ready = asyncio.Event()
        self.clock = patch.object(
            app_module.time, "ticks_ms", return_value=0, create=True
        )
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.app._total_distance = 0
        self.app._n_points = 0
        self.app.hud = SimpleNamespace(
            modal=None,
            widgets={
                name: FakeWidget()
                for name in (
                    "SPEED",
                    "DISTANCE",
                    "NAVIGATION",
                    "GPS_STATUS",
                    "REC_STATUS",
                    "ROUTE_RECORDER",
                    "ROUTES",
                    "RIDE",
                )
            },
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
        self.assertTrue(self.app._process_gnss_fix(dict(fix, speed=0)))
        self.assertEqual(self.app.hud.widgets["SPEED"].updates[-1], (0,))

    def test_loss_of_fix_clears_live_data_without_bridging_distance(self):
        fix = {"fix": 3, "h_acc": 4, "lat": 49.0, "lon": 8.0, "speed": 5}
        self.app._process_gnss_fix(fix)
        self.app.recorder.state = RouteRecorder.RECORDING
        with patch.object(
            app_module.time, "ticks_diff", lambda a, b: a - b, create=True
        ):
            self.app._expire_gnss_fix(app_module.settings.GPS_FIX_TIMEOUT_MS)
        self.assertEqual(self.app.hud.widgets["GPS_STATUS"].text, "GPS fix lost")
        self.assertEqual(self.app.hud.widgets["REC_STATUS"].text, "Rec: No GPS")
        self.assertEqual(self.app.hud.widgets["SPEED"].updates[-1], (None,))
        self.assertIsNone(self.app.hud.widgets["NAVIGATION"].updates[-1])
        self.app._process_gnss_fix(dict(fix, lat=49.1))
        self.assertEqual(self.app._total_distance, 0)

    def test_poll_does_not_repeat_old_fix_and_uses_ubx_accuracy_offsets(self):
        import importlib
        import struct

        machine = types.ModuleType("machine")
        machine.UART = lambda *a, **k: SimpleNamespace(read=lambda: None)
        with patch.dict(sys.modules, {"machine": machine}):
            module = importlib.import_module("gnss")
        receiver = module.GNSSModule(7, 6)
        payload = bytearray(92)
        payload[20:22] = b"\x03\x01"
        struct.pack_into("<iII", payload, 36, 12000, 4500, 9000)
        struct.pack_into("<i", payload, 60, 3000)
        header = bytes((1, 7, 92, 0))
        frame = b"\xb5\x62" + header + payload + bytes(receiver._ck(header + payload))
        receiver.uart.read = lambda: frame
        fix = receiver.poll()
        self.assertEqual(
            (fix["alt"], fix["h_acc"], fix["v_acc"], fix["speed"]), (12, 4.5, 9, 3)
        )
        receiver.uart.read = lambda: None
        self.assertIsNone(receiver.poll())
        payload[21] = 0
        receiver._parse_nav_pvt(payload)
        self.assertIsNone(receiver.last_fix)

    def test_failed_save_preserves_previous_ride_and_allows_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ride.gpx"
            path.write_text("previous ride")
            recorder = RouteRecorder(str(path), buffer_size=4)
            recorder.start()
            self.assertTrue(recorder.stop())
            self.assertFalse(
                recorder.save()
            )  # Do not replace a real ride with an empty one.
            self.assertTrue(recorder.start())
            recorder.add_point({"fix": 3, "lat": 49, "lon": 8, "alt": 100})
            recorder.stop()
            with patch("gpx.route_recorder.os.rename", side_effect=OSError("full")):
                with self.assertRaises(OSError):
                    recorder.save()
            self.assertEqual(path.read_text(), "previous ride")
            self.assertEqual(recorder.state, RouteRecorder.STOPPED)
            self.assertTrue(Path(recorder.temp_path).exists())
            self.assertTrue(recorder.save())
            self.assertIn("trkpt", path.read_text())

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

    def test_htu21_async_uses_no_hold_commands_and_waits(self):
        import importlib.util

        path = Path(app_module.__file__).with_name("htu21.py")
        spec = importlib.util.spec_from_file_location("htu21_probe", path)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"machine": SimpleNamespace(I2C=None, Pin=None)}):
            spec.loader.exec_module(module)
        sensor = object.__new__(module.HTU21)
        sensor.temp_offset = sensor.hum_offset = 0
        events_seen = []
        sensor.i2c = SimpleNamespace(
            writeto=lambda address, data: events_seen.append((address, data)),
            readfrom=lambda address, size: events_seen.append((address, size)) or bytes((128, 3, 0)),
        )

        async def sleep(ms):
            events_seen.append(ms)

        with patch.object(asyncio, "sleep_ms", sleep, create=True):
            temperature, humidity = asyncio.run(sensor.read_async())
        self.assertAlmostEqual(temperature, 41.01)
        self.assertAlmostEqual(humidity, 56.5)
        self.assertEqual(events_seen, [(0x40, bytes((0xF3,))), 60, (0x40, 3),
                                       (0x40, bytes((0xF5,))), 20, (0x40, 3)])

    def test_hardware_telemetry_streams_and_clears_failed_overlay(self):
        async def sample():
            with (
                patch.object(app_module.settings, "HTU21_OSD", True),
                patch.object(app_module.settings, "HTU21_SERIAL", True),
                patch.object(app_module.settings, "HTU21_PERIOD_MS", 5000),
            ):
                sensor = SimpleNamespace(read_async=AsyncMock(side_effect=[
                    (23.72, 45.45), OSError(19), OSError(19), (23.71, 45.46),
                ]))
                app = AppManager(None, None, None, [sensor])
                osd, alarms = (app.hud.widgets[name] for name in ("HTU21_OSD", "ALARMS"))
                self.assertLessEqual(alarms.x + alarms.w, osd.x)
                frames = []

                async def sleep(ms):
                    self.assertEqual(ms, 5000)
                    frames.append(osd.text)
                    if len(frames) == 4:
                        raise asyncio.CancelledError

                with patch.object(app_module.asyncio, "sleep_ms", sleep, create=True), patch("builtins.print") as output:
                    with self.assertRaises(asyncio.CancelledError):
                        await app._sensor_reading()
                self.assertEqual(frames[1:3], ["HTU21 --", "HTU21 --"])
                self.assertEqual(frames[0], "23.7C 45.5%RH")
                self.assertEqual(frames[3], "23.7C 45.5%RH")
                self.assertEqual([call.args[0] for call in output.call_args_list], [
                    "HTU21 temp_c=23.72 humidity_rh=45.45", "HTU21 unavailable:",
                    "HTU21 temp_c=23.71 humidity_rh=45.46",
                ])

        asyncio.run(sample())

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

        self.assertEqual(len(asyncio.run(check("none"))), 3)
        self.app.charger = object()
        self.assertIn("_charger_loop", asyncio.run(check("none")))
        self.assertIn("_gnss_loop", asyncio.run(check("gnss")))
        self.assertIn("gnss_sim_loop", asyncio.run(check("gpx_sim")))
        self.assertEqual(asyncio.run(check("invalid")), [])

    def test_ride_button_and_route_modal_do_not_leak_taps(self):
        with patch.object(app_module.time, "ticks_ms", return_value=0, create=True):
            app = AppManager(None, None, None, [])
        widgets = app.hud.widgets
        ride = widgets["RIDE"]
        routes = widgets["ROUTES"]
        nav = widgets["NAVIGATION"]
        recorder = widgets["ROUTE_RECORDER"]

        def tap(button):
            point = (button.x + 2, button.y + 2)
            for sample in (point, point, None, None):
                app.touch_handler.update(sample)

        tap(ride)
        self.assertTrue(recorder.visible)
        self.assertFalse(nav.visible)
        tap(routes)
        self.assertTrue(nav.route_list.visible)
        tap(ride)
        self.assertFalse(recorder.visible)
        tap(nav.route_list.button_exit)
        self.assertIsNone(app.hud.modal)
        tap(ride)
        self.assertTrue(recorder.visible)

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
                patch("gpx.streamer.GPXStreamer", return_value=route),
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
        self.assertEqual(
            app.hud.widgets["NAVIGATION"].updates[-2:], [(49.1, 8.1), None]
        )
        self.assertEqual(app.hud.widgets["GPS_STATUS"].text, "Sim finished")


if __name__ == "__main__":
    unittest.main()
