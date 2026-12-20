"""Host checks for HR scheduling, panel ownership and BLE teardown."""

import asyncio
from contextlib import contextmanager, nullcontext
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "firmware/esp32/src"))

from app import AppManager
from gpx.route_recorder import RouteRecorder
import ble_hr_client as transport
import settings
from theme import COLORS, LIGHT, HR_ZONE_SEGMENTS
from test_display_transfer import FrameBuffer, Pin, PWM, SPI
from widgets.heart_rate import HeartRateWidget, refresh_interval_ms, validate_zones, zone_for


ZONES = ((90, 109), (110, 129), (130, 149), (150, 169), (170, 190))
PERIOD = 1 << 30


class Clock:
    now = 0

    def ticks_ms(self):
        return self.now % PERIOD

    @staticmethod
    def ticks_diff(a, b):
        return (a - b + PERIOD // 2) % PERIOD - PERIOD // 2


class HeartRateTests(unittest.TestCase):
    def setUp(self):
        clock = Clock()
        tick_patch = patch.multiple(transport.time, ticks_ms=clock.ticks_ms,
                                    ticks_diff=clock.ticks_diff, create=True)
        tick_patch.start()
        self.addCleanup(tick_patch.stop)

    def test_picker_taps_choose_second_page_and_respect_motion_lock(self):
        app = AppManager(None, None, None, [])
        widget = app.hud.widgets["HEART_RATE"]
        route = object()
        app.hud.widgets["NAVIGATION"].streamer = route

        def tap(button):
            app._tap((button.x + 1, button.y + 1))

        with patch.object(widget.client, "_start_worker"):
            tap(app.hud.widgets["HR_TOGGLE"])
            tap(widget.connect_button)
            self.assertTrue(widget._picking)
            self.assertTrue(widget.client._pick)
            devices = [object() for _ in range(4)]
            widget.client.candidates = tuple((device, "Sensor") for device in devices)
            widget._state_changed("Choose sensor")
            tap(widget._next)
            tap(widget._rows[0])
            self.assertIs(widget.client.preferred_device, devices[3])
            self.assertFalse(widget._picking or widget.client._pick)
            tap(widget.connect_button)
            app._gps_status = "GPS ready"
            app._last_vel = settings.MOVING_SPEED_KMH
            app._update_ride_status()
            self.assertTrue(widget.visible)
            self.assertFalse(widget._picking or widget.connect_button.enabled)
            self.assertIs(app.hud.widgets["NAVIGATION"].streamer, route)

    def test_missing_optional_widget_keeps_regular_dashboard(self):
        with patch.dict(sys.modules, {"widgets.heart_rate": None}):
            app = AppManager(None, None, None, [])
        self.assertIsNone(app._optional_panel)
        self.assertNotIn("HR_TOGGLE", app.hud.widgets)
        app._toggle_ride_panel()
        self.assertTrue(app.hud.widgets["ROUTE_RECORDER"].visible)

    def test_packets(self):
        for packet, expected in (
            ("00 8E", 142), ("01 8E 00", 142), ("01 2C 01", 300),
            ("06 8E AA BB", 142), ("", None), ("00", None), ("01 8E", None),
            ("00 00", None), ("04 8E", None),
        ):
            with self.subTest(packet=packet):
                self.assertEqual(transport.decode_measurement(bytes.fromhex(packet)), expected)

    def test_zones_and_timing_validation(self):
        zones = validate_zones(ZONES)
        for i, (low, high) in enumerate(zones):
            self.assertEqual(zone_for(low, zones), i)
            self.assertEqual(zone_for(high, zones), i)
        self.assertIsNone(zone_for(89, zones))
        self.assertIsNone(zone_for(191, zones))
        for bounds in (None, (109, 90), (90, 110), (90, 108), (True, 109)):
            with patch.object(settings, "HR_ZONES", (bounds,) + ZONES[1:]):
                widget = HeartRateWidget("HR", 5, 174, 310, 208, Mock())
                widget._set_bpm(142)
                self.assertEqual((widget.bpm, widget.zone, widget.zone_text), (142, None, "Set zones"))
        for rate in (0, -1, float("nan"), float("inf"), "1", True, None):
            self.assertEqual(refresh_interval_ms(rate), 5000)
        self.assertEqual(refresh_interval_ms(50), 200)
        self.assertEqual(transport.timing_ms(-1, 15000), 15000)
        self.assertEqual(transport.timing_ms(float("inf"), 60000), 60000)

    def test_light_theme_panel_text_and_zone_outline(self):
        display = Mock()
        display.text_width.side_effect = lambda text, font_size: len(text) * font_size // 2
        with patch.dict(COLORS, LIGHT), patch.object(settings, "HR_ZONES", ZONES):
            widget = HeartRateWidget("HR", 5, 174, 310, 208, Mock())
            with patch.object(widget.client, "start"):
                widget.open()
            widget._set_bpm(142)
            widget.render(display)
        display.fill_rect.assert_any_call(5, 174, 310, 208, LIGHT["background"])
        self.assertIn("142", [item.args[4] for item in display.text.call_args_list])
        for item in display.text.call_args_list:
            self.assertEqual(item.args[5], LIGHT["text"])
            if item.args[4] != "Connect":
                self.assertEqual(item.kwargs["bg"], LIGHT["background"])
        display.fill_rect.assert_any_call(192, 351, 37, 18, LIGHT["text"])
        display.fill_rect.assert_any_call(194, 353, 33, 14, HR_ZONE_SEGMENTS[2])

    def test_cadence_wrap_stale_and_identical_sample_spi(self):
        import importlib

        with patch.dict(sys.modules, {
            "machine": SimpleNamespace(Pin=Pin, SPI=SPI, PWM=PWM),
            "framebuf": SimpleNamespace(FrameBuffer=FrameBuffer, RGB565=1, MONO_HLSB=2),
        }):
            driver = importlib.import_module("st7796_psram")
        clock = Clock()
        with patch.multiple(driver.time, ticks_ms=clock.ticks_ms, ticks_diff=clock.ticks_diff,
                            create=True), patch.object(driver.ST7796DisplayPSRAM, "_init_display"):
            display = driver.ST7796DisplayPSRAM(320, 480, SPI())
            display.set_window = lambda *args: None
            request = Mock()
            with patch.object(settings, "HR_ZONES", ZONES):
                widget = HeartRateWidget("HR", 5, 174, 310, 208, request)
            with patch.object(widget.client, "_start_worker"):
                widget.open()

            def tick(now, sample=None):
                clock.now = now
                if sample is not None:
                    widget.client.bpm = sample
                    widget.client.received_ms = clock.ticks_ms()
                widget.tick(clock.ticks_ms())
                widget.render(display)
                display.flush()

            for i in range(11):
                tick(i * 1000, 130 + i)
                self.assertEqual(widget.bpm, 130 + i // 5 * 5)
                self.assertEqual(display.last_flush_bytes > 0, i % 5 == 0)
            self.assertEqual(widget.zone_text, "Z3")
            self.assertEqual(widget.range_text, "130-149 BPM")
            request.reset_mock()
            for i in range(11, 26):
                tick(i * 1000, 140)
                self.assertEqual(display.last_flush_bytes, 0)
            request.assert_not_called()
            self.assertEqual(widget._published_ms, 25000)

            # Use actual glyph metrics, including the worst-width uint16 case.
            self.assertLessEqual(display.text_width("Dashboard", 16), 96)
            self.assertLessEqual(display.text_width("65535", 48), 310)
            for label in ("BLE unavailable", "Disconnected", "Select sensor", "No HR service"):
                self.assertLessEqual(display.text_width(label, 16), 310)
            for size, text in ((48, "300"), (30, "Below Z1"), (24, "150-169 BPM")):
                self.assertTrue(all(display._get_glyph(c, size)[2] <= size for c in text))

            widget.close()
            with patch.object(widget.client, "_start_worker"):
                widget.open()
            widget.interval_ms = refresh_interval_ms(0.5)
            tick(PERIOD - 1000, 299)
            tick(PERIOD + 999, 300)
            self.assertEqual(widget.bpm, 299)
            tick(PERIOD + 1000)
            self.assertEqual(widget.bpm, 300)
            tick(PERIOD + 1200, 300)
            tick(PERIOD + 11199)
            self.assertEqual(widget.bpm, 300)
            tick(PERIOD + 11200)
            self.assertEqual((widget.bpm, widget.zone, widget.range_text), (None, None, ""))
            self.assertEqual(widget.status, "Signal lost")
            self.assertGreater(display.last_flush_bytes, 0)
            widget.close()
            request.reset_mock()
            widget._state_changed("Waiting")
            widget.render(display)
            display.flush()
            request.assert_not_called()
            self.assertEqual(display.last_flush_bytes, 0)

    def test_disabled_layout_does_not_import_hr(self):
        with patch.object(settings, "HR_ENABLED", False), patch.dict(sys.modules, {
            "widgets.heart_rate": None, "ble_hr_client": None, "aioble": None,
        }):
            app = AppManager(None, None, None, [])
            w = app.hud.widgets
            self.assertNotIn("HEART_RATE", w)
            self.assertNotIn("HR_TOGGLE", w)
            self.assertEqual([(w[n].x, w[n].w) for n in ("ROUTES", "RIDE")], [(5, 152), (162, 152)])
            app._toggle_ride_panel()
            app._toggle_ride_panel()
            app._update_ride_status()

    def test_taps_modal_priority_motion_and_position_sources(self):
        for source in ("none", "gpx_sim", "gnss"):
            with patch.object(settings, "POSITION_SOURCE", source):
                app = AppManager(None, None, None, [])
            w = app.hud.widgets
            hr, nav = w["HEART_RATE"], w["NAVIGATION"]
            nav.route_list.routes_loaded = True
            sentinel = object()
            nav.streamer = sentinel
            app.recorder.state = RouteRecorder.RECORDING
            self.assertEqual([(w[n].x, w[n].w) for n in ("ROUTES", "HR_TOGGLE", "RIDE")],
                             [(5, 100), (110, 100), (215, 100)])

            def tap(name, drag=False):
                button = w[name]
                point = (button.x + 1, button.y + 1)
                for sample in (point, point):
                    app.touch_handler.update(sample)
                if drag:
                    app.touch_handler.update((0, 0))
                    app.touch_handler.update(point)
                app.touch_handler.update(None)
                app.touch_handler.update(None)

            def panel(name):
                self.assertEqual([n for n in ("NAVIGATION", "HEART_RATE", "ROUTE_RECORDER")
                                  if w[n].visible], [name])
                self.assertIs(nav.streamer, sentinel)
                self.assertEqual(app.recorder.state, RouteRecorder.RECORDING)
                self.assertEqual(w["HR_TOGGLE"].text.text, "Dashboard" if hr.visible else "HR")
                self.assertEqual(w["RIDE"].text.text, "Dashboard" if w["ROUTE_RECORDER"].visible else "Ride")

            with patch.object(hr.client, "start") as start:
                tap("HR_TOGGLE", drag=True)
                start.assert_not_called()
                tap("HR_TOGGLE")
                start.assert_called_once()
                panel("HEART_RATE")
                app.on_gpx(49, 8, 0, 3)
                self.assertEqual((nav.last_lat, nav.last_lon), (49, 8))
                tap("RIDE")
                panel("ROUTE_RECORDER")
                tap("HR_TOGGLE")
                panel("HEART_RATE")
                tap("ROUTES", drag=True)
                self.assertIsNone(app.hud.modal)
                tap("ROUTES")
                panel("NAVIGATION")
                tap("HR_TOGGLE")
                self.assertIs(app.hud.modal, nav.route_list)
                back = nav.route_list.button_exit
                app._tap((back.x + 1, back.y + 1))
                self.assertIsNone(app.hud.modal)
                panel("NAVIGATION")
                tap("HR_TOGGLE")
                app._gps_status = "GPS ready"
                app._last_vel = settings.MOVING_SPEED_KMH
                app._update_ride_status()
                panel("HEART_RATE")
                self.assertFalse(any(w[n].enabled for n in ("ROUTES", "HR_TOGGLE", "RIDE")))
                tap("HR_TOGGLE")
                panel("HEART_RATE")
                app._clear_live_position("GPS fix lost")
                tap("HR_TOGGLE")
                panel("NAVIGATION")
                for button in ("RIDE", "ROUTES"):
                    app._last_vel = 0
                    app._update_ride_status()
                    tap(button)
                    app._gps_status = "GPS ready"
                    app._last_vel = settings.MOVING_SPEED_KMH
                    app._update_ride_status()
                    panel("NAVIGATION")
                    self.assertIsNone(app.hud.modal)


class FakeBLE:
    def __init__(self):
        self.scanning = self.connected = False
        self.scans = self.disconnects = self.cancels = 0
        self.retries = []
        self.stage = ""
        self.stall = ""
        self.missing_service = False
        self.advertises_service = True
        self.ambiguous = False
        self.packets = []
        self.notify = asyncio.Event()
        self.retry = asyncio.Event()

    def load(self):
        return self, 0x180D, 0x2A37, self, self.scan_timeout, (
            OSError, ValueError, asyncio.TimeoutError,
        )

    @contextmanager
    def scan_timeout(self, connection, timeout_ms):
        assert connection is None and timeout_ms in (settings.HR_SCAN_MS + 200, 1000)
        if self.stall != "scan-timeout" or timeout_ms == 1000:
            yield
            return
        timer = asyncio.get_running_loop().call_soon(asyncio.current_task().cancel)
        try:
            yield
        except asyncio.CancelledError:
            raise asyncio.TimeoutError
        finally:
            timer.cancel()

    def scan(self, duration, *, active, **kwargs):
        self.active_scan = active
        return self

    async def __aenter__(self):
        assert not self.scanning and not self.connected
        self.scanning = True
        self.scans += 1
        return self

    async def __aexit__(self, *exc):
        self.scanning = False

    async def __aiter__(self):
        self.stage = "scan"
        if self.stall in ("scan", "scan-timeout"):
            await asyncio.Event().wait()
        yield SimpleNamespace(connectable=True, services=lambda: iter(()),
                              name=lambda: "other", device=object())
        services = lambda: iter((0x180D,) if self.advertises_service else ())
        yield SimpleNamespace(connectable=True, services=services, name=lambda: "watch", device=self)
        if self.ambiguous:
            yield SimpleNamespace(connectable=True, services=services, name=lambda: "watch", device=object())

    async def connect(self, *, timeout_ms, scan_duration_ms):
        assert not self.scanning and not self.connected
        self.stage = "connect"
        if self.stall == "connect":
            await asyncio.Event().wait()
        self.connected = True
        return self

    def gap_connect(self, addr):
        assert addr is None
        self.cancels += 1

    def timeout(self, ms):
        assert ms in (2000, 4000)
        return nullcontext()

    async def service(self, uuid):
        assert uuid == 0x180D
        return None if self.missing_service else self

    async def characteristic(self, uuid):
        assert uuid == 0x2A37
        return self

    async def subscribe(self, *, notify):
        assert notify

    def is_connected(self):
        return self.connected

    async def notified(self):
        self.stage = "notify"
        if not self.packets:
            await self.notify.wait()
        self.notify.clear()
        data = self.packets.pop(0)
        if data is None:
            self.connected = False
            raise OSError("disconnected")
        return data

    def send(self, data):
        self.packets.append(data)
        self.notify.set()

    async def disconnect(self, *, timeout_ms):
        self.stage = "cleanup"
        await asyncio.sleep(0)
        self.connected = False
        self.disconnects += 1

    async def sleep_ms(self, delay):
        self.stage = "retry"
        self.retries.append(delay)
        await self.retry.wait()
        self.retry.clear()


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clock, self.ble = Clock(), FakeBLE()
        self.changed = Mock()
        with patch.object(settings, "HR_DEVICE_NAME", None):
            self.client = transport.HeartRateClient(self.changed)
        for stub in (
            patch.object(transport, "_load_ble", self.ble.load),
            patch.multiple(transport.time, ticks_ms=self.clock.ticks_ms,
                           ticks_diff=self.clock.ticks_diff, create=True),
            patch.object(asyncio, "sleep_ms", self.ble.sleep_ms, create=True),
        ):
            stub.start()
            self.addCleanup(stub.stop)
        self.addAsyncCleanup(self.stop)

    async def until(self, condition):
        for _ in range(50):
            if condition():
                return
            await asyncio.sleep(0)
        self.fail(f"condition not reached; stage={self.ble.stage}, status={self.client.status}")

    async def stop(self):
        self.client.stop()
        await self.until(lambda: self.client._task is None)
        self.assertFalse(self.ble.scanning or self.ble.connected)

    async def test_radio_shutdown_after_disconnect(self):
        radio = Mock()
        with patch.dict(sys.modules, {"aioble": radio}):
            self.client.start()
            await self.until(lambda: self.ble.stage == "notify")
            radio.stop.assert_not_called()
            await self.stop()
            radio.stop.assert_called_once()

    async def test_invalid_freshness_stale_recovery_and_disconnect(self):
        self.client.start()
        await self.until(lambda: self.ble.stage == "notify")
        self.assertEqual(self.client.status, "Waiting")
        self.clock.now = 1200
        self.ble.send(bytes.fromhex("01 8E 00"))
        await self.until(lambda: self.client.bpm == 142)
        self.clock.now = 5000
        for packet in ("", "00", "01 8E", "00 00", "04 8E"):
            self.ble.send(bytes.fromhex(packet))
            await self.until(lambda: not self.ble.packets)
            self.assertEqual(self.client.received_ms, 1200)
        self.client.expire(11199)
        self.assertEqual(self.client.bpm, 142)
        self.client.expire(11200)
        self.assertEqual(self.client.status, "Signal lost")
        self.assertIsNone(self.client.bpm)
        await self.until(lambda: self.ble.stage == "retry")
        self.assertEqual(self.ble.disconnects, 1)
        self.ble.retry.set()
        await self.until(lambda: self.ble.stage == "notify")
        self.clock.now = 12000
        self.ble.send(bytes.fromhex("00 8E"))
        await self.until(lambda: self.client.bpm == 142)
        self.clock.now = 13000
        self.ble.send(bytes.fromhex("00 8E"))
        await self.until(lambda: self.client.received_ms == 13000)
        self.ble.send(None)
        await self.until(lambda: self.client.status == "Disconnected")
        self.assertIsNone(self.client.bpm)
        await self.until(lambda: len(self.ble.retries) == 2)
        self.assertEqual(self.ble.retries, [15000, 15000])

    async def test_initial_wait_expires_without_a_valid_packet(self):
        self.clock.now = 700
        self.client.start()
        await self.until(lambda: self.ble.stage == "notify")
        self.clock.now = 10000
        self.ble.send(bytes.fromhex("04 8E"))
        await self.until(lambda: not self.ble.packets)
        self.assertIsNone(self.client.received_ms)
        self.client.expire(10699)
        self.assertEqual(self.client.status, "Waiting")
        self.client.expire(10700)
        await self.until(lambda: self.ble.stage == "retry")
        self.assertEqual(self.client.status, "Signal lost")
        self.assertEqual(self.ble.disconnects, 1)

    async def test_backoff_stalled_scan_and_missing_service(self):
        self.ble.stall = "scan-timeout"
        self.client.start()
        await self.until(lambda: len(self.ble.retries) == 1)
        self.assertFalse(self.ble.scanning)
        self.ble.stall = ""
        self.ble.missing_service = True
        for count in (2, 3, 4):
            self.ble.retry.set()
            await self.until(lambda: len(self.ble.retries) == count)
            self.assertEqual(self.client.status, "No HR service")
        self.assertEqual(self.ble.retries, [15000, 30000, 60000, 60000])
        self.assertEqual(self.ble.disconnects, 3)

    async def test_select_sensor_and_exact_name_fallback(self):
        self.ble.ambiguous = True
        self.client.start()
        await self.until(lambda: self.ble.stage == "retry")
        self.assertEqual(self.client.status, "Select sensor")
        self.assertFalse(self.ble.active_scan or self.ble.connected)
        await self.stop()
        self.ble.ambiguous = self.ble.advertises_service = False
        self.client.name = "watch"
        self.client.start()
        await self.until(lambda: self.ble.stage == "notify")
        self.assertTrue(self.ble.active_scan and self.ble.connected)

    async def test_manual_picker_filters_and_only_connects_after_selection(self):
        self.ble.ambiguous = True
        self.client.name = "old watch"
        self.client.start(pick=True)
        await self.until(lambda: self.client._task is None)
        self.assertEqual(self.client.status, "Choose sensor")
        self.assertFalse(self.ble.connected or self.ble.scanning)
        self.assertTrue(self.ble.active_scan)
        self.assertEqual([name for _, name in self.client.candidates], ["watch", "watch"])
        self.client.select_device(self.client.candidates[0][0])
        self.client.stop()
        self.assertEqual(self.client.candidates, ())
        self.client.start()
        await self.until(lambda: self.ble.stage == "notify")
        self.assertTrue(self.ble.connected)

    async def test_picker_cancel_releases_scan_without_background_retry(self):
        self.ble.stall = "scan"
        self.client.start(pick=True)
        await self.until(lambda: self.ble.scanning)
        await self.stop()
        self.assertEqual(self.client.candidates, ())
        self.assertEqual(self.ble.retries, [])

    async def test_missing_dependency(self):
        with patch.object(transport, "_load_ble", side_effect=ImportError):
            self.client.start()
            await self.until(lambda: self.client._task is None)
        self.assertEqual(self.client.status, "BLE unavailable")
        self.assertEqual(self.ble.scans, 0)

    async def test_exit_at_every_wait_and_rapid_restart(self):
        for stage in ("scan", "connect", "notify", "retry"):
            self.ble.stage = ""
            self.ble.stall = stage
            self.ble.missing_service = stage == "retry"
            self.client.start()
            await self.until(lambda: self.ble.stage == stage)
            await self.stop()
        self.assertEqual(self.ble.cancels, 1)
        self.assertEqual(self.ble.disconnects, 2)
        self.ble.missing_service = False
        self.client.start()
        self.client.stop()  # Even before the worker gets its first timeslice.
        self.client.start()
        await self.until(lambda: self.ble.stage == "notify")
        for _ in range(20):
            self.client.stop()
            self.client.start()
        await self.until(lambda: self.ble.scans == 6 and self.ble.stage == "notify")
        self.assertEqual(self.ble.disconnects, 3)
        self.assertIsNone(self.client.bpm)
