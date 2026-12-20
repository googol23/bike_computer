"""Exercise the firmware HUD's real glyph and dirty-transfer paths with host stubs."""

import asyncio
import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str((Path(__file__).resolve().parents[2] / "firmware/esp32/src")))

from app import AppManager


class FrameBuffer:
    def __init__(self, *_args):
        pass

    def fill_rect(self, *_args):
        pass

    def pixel(self, *_args):
        pass

    def blit(self, *_args):
        pass

    def text(self, *_args):
        pass

    def hline(self, *_args):
        pass

    def vline(self, *_args):
        pass


class Pin:
    OUT = 1
    IN = 0
    PULL_UP = 1

    def __init__(self, *_args, **_kwargs):
        self.state = 1

    def __call__(self, value):
        self.state = value

    def value(self):
        return self.state

    def off(self):
        self.state = 0

    def on(self):
        self.state = 1


class PWM:
    def __init__(self, *_args, **_kwargs):
        self.duty = None

    def duty_u16(self, duty):
        self.duty = duty


class SPI:
    def __init__(self):
        self.writes = []
        self.configs = []

    def init(self, **kwargs):
        self.configs.append(kwargs)

    def write(self, data):
        self.writes.append(len(data))

    def write_readinto(self, source, target):
        raw = next(self.samples) << 3
        target[1], target[2] = raw >> 8, raw & 255


class DisplayTests(unittest.TestCase):
    def setUp(self):
        machine = types.SimpleNamespace(Pin=Pin, SPI=SPI, PWM=PWM)
        framebuf = types.SimpleNamespace(FrameBuffer=FrameBuffer, RGB565=1, MONO_HLSB=2)
        with patch.dict(sys.modules, {"machine": machine, "framebuf": framebuf}):
            self.driver = importlib.import_module("st7796_psram")
            self.touch = importlib.import_module("xpt2046")
        clock = patch.multiple(
            self.driver.time,
            ticks_ms=lambda: 0,
            ticks_us=lambda: 0,
            ticks_diff=lambda a, b: a - b,
            create=True,
        )
        clock.start()
        self.addCleanup(clock.stop)
        cls = self.driver.ST7796DisplayPSRAM
        self.spi = SPI()
        with patch.object(cls, "_init_display"):
            self.display = cls(320, 480, self.spi)
        self.windows = []
        self.display.set_window = lambda *bounds: self.windows.append(bounds)

    def test_standby_latches_short_tap_and_detaches_irq(self):
        touch = object.__new__(self.touch.XPT2046)
        touch.irq = Mock()
        touch.irq.value.return_value = 1

        async def tap(waiter, timeout):
            self.assertEqual(timeout, 1000)
            touch.irq.irq.call_args.kwargs["handler"](touch.irq)
            await waiter

        with (
            patch.object(Pin, "IRQ_FALLING", 2, create=True),
            patch.multiple(
                asyncio, ThreadSafeFlag=asyncio.Event, wait_for_ms=tap, create=True
            ),
        ):
            self.assertTrue(asyncio.run(touch.wait_for_touch()))
        touch.irq.irq.assert_called_with(handler=None)

    def test_panel_standby_and_full_refresh_on_resume(self):
        commands = []
        self.display._cmd = commands.append
        self.display.set_backlight(65)
        self.display.sleep_in()
        self.assertEqual(self.display.led.duty, 0)
        self.display.sleep_out()
        self.display.resume_display()
        self.assertEqual(commands, [0x28, 0x10, 0x11, 0x29])
        self.display.flush()
        self.assertEqual(self.display.last_flush_bytes, 320 * 480 * 2)

    def test_far_apart_updates_skip_clean_rows_and_idle_sends_nothing(self):
        d = self.display
        d._mark_dirty(8, 10, 4, 3)
        d._mark_dirty(200, 202, 5, 2)
        d.flush()
        self.assertEqual(self.windows, [(8, 10, 11, 12), (200, 202, 204, 203)])
        self.assertEqual(d.last_flush_bytes, 44)
        self.assertEqual(sum(self.spi.writes), 44)
        d.flush()
        self.assertEqual(d.last_flush_bytes, 0)
        self.assertEqual(sum(self.spi.writes), 44)
        self.assertEqual(len(self.spi.configs), 1)

    def test_rgb565_wire_byte_order_and_native_buffer_restoration(self):
        native = bytes.fromhex("00 f8 e0 07 1f 00 ff ff")
        wire = bytes.fromhex("f8 00 07 e0 00 1f ff ff")
        display = self.display
        stride = display.w * 2
        for offset in (0, stride + 2):
            display.buffer[offset : offset + len(native)] = native
        writes = []
        self.spi.write = lambda data: writes.append(bytes(data))
        display._flush_region(1, 1, 4, 1)
        display._flush_region(0, 0, display.w - 1, 0)
        self.assertEqual(writes, [wire, wire + bytes(stride - len(wire))])
        self.assertEqual(display.buffer[: len(native)], native)
        self.assertEqual(display.buffer[stride + 2 : stride + 10], native)

        def fail(_):
            raise OSError("SPI disconnected")

        self.spi.write = fail
        with self.assertRaises(OSError):
            display._flush_region(1, 1, 4, 1)
        self.assertEqual(display.buffer[stride + 2 : stride + 10], native)

    def test_full_frame_is_one_spi_pixel_write(self):
        self.display.flush_full()
        self.assertEqual(self.windows, [(0, 0, 319, 479)])
        self.assertEqual(self.spi.writes, [320 * 480 * 2])

    def test_touch_median_filters_outliers_and_swaps_portrait_axes(self):
        self.spi.samples = iter((0, 0, 200, 3800, 2048, 101, 200, 3800))
        touch = self.touch.XPT2046(
            self.spi, cs_pin=13, irq_pin=14, swap_xy=True, invert_y=True
        )
        touch.irq.off()
        self.assertEqual(touch.get_point(), (319, 479))
        self.assertEqual(
            len(self.spi.configs), 2
        )  # Initialize once, configure once per sample batch.
        touch.irq.on()
        self.assertIsNone(touch.get_point())
        self.assertEqual(len(self.spi.configs), 2)

    def test_dashboard_renders_48px_numeric_font_and_brightness_changes(self):
        app = AppManager(self.display, None, None, [])
        app.hud.render()
        self.assertGreater(self.display.text_width("23.7", 48), 0)
        self.assertIn((48, "-"), self.display._glyph_cache)
        self.assertTrue(self.display._dirty)
        ride = app.hud.widgets["ROUTE_RECORDER"]
        old = ride.brightness_button.text.text
        app._show_ride_panel(True)
        app._tap((ride.brightness_button.x + 1, ride.brightness_button.y + 1))
        self.assertNotEqual(ride.brightness_button.text.text, old)
        self.assertEqual(self.display.led.duty, 65535)

    def test_route_picker_waits_for_explicit_request(self):
        app = AppManager(self.display, None, None, [])
        nav = app.hud.widgets["NAVIGATION"]
        app.hud.render()
        nav.touch_target((100, 200))
        nav.update(None)
        self.assertFalse(app.power.protected())
        self.assertIsNone(nav._route_list)
        with patch("widgets.route_list.RouteListWidget.open"):
            app._open_routes()
        self.assertIsNotNone(nav._route_list)
        self.assertIs(app.hud.modal, nav.route_list)

    def test_ui_waits_for_invalidation(self):
        async def run():
            app = AppManager(self.display, None, None, [])
            job = asyncio.create_task(app._ui_loop())
            try:
                await asyncio.sleep(0)
                self.assertEqual(self.windows, [])
                app._request_render()
                await asyncio.sleep(0)
                count = len(self.windows)
                self.assertGreater(count, 0)
                await asyncio.sleep(0)
                self.assertEqual(len(self.windows), count)
            finally:
                job.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await job

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
