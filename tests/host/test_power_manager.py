import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "firmware/esp32/src"))

import power_manager as power
from app import AppManager
from gpx.route_recorder import RouteRecorder


class PowerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.object(power.time, "ticks_ms", lambda: 0, create=True))
        self.app = AppManager(Mock(), None, None, [], touch_gui=Mock())
        self.app.touch_gui.touched.return_value = False
        self.pm = self.app.power
        self.sleep = self.enterContext(patch.object(power, "enter_deep_sleep"))
        self.enterContext(
            patch.object(power.time, "ticks_diff", lambda a, b: a - b, create=True)
        )
        self.enterContext(
            patch.object(asyncio, "sleep_ms", new=self.delay, create=True)
        )
        self.assertTrue(await self.pm.update(0, True))
        for now in (10, 30):
            self.assertTrue(await self.pm.update(now, False))
        self.assertFalse(await self.pm.update(50, False))

    async def delay(self, ms):
        await asyncio.sleep(0)

    async def test_idle_then_consume_entire_wake_gesture(self):
        await self.pm.update(60000, False)
        self.app.display.set_backlight.assert_called_with(10)
        await self.pm.update(180000, False)
        self.app.display.sleep_in.assert_called_once()
        await self.pm.update(700000, False)
        self.sleep.assert_not_called()
        self.assertTrue(await self.pm.update(700010, True))
        self.app.display.resume_display.assert_called_once()
        self.app.display.set_backlight.assert_called_with(65)
        for down in (True, False, True, False, False):
            self.assertTrue(await self.pm.update(700020, down))
        self.assertFalse(await self.pm.update(700100, True))

    async def test_manual_sleep_and_failed_wake_setup(self):
        self.app._show_ride_panel(True)
        ride = self.app.hud.widgets["ROUTE_RECORDER"]
        self.app._tap((ride.x + ride.w - 50, ride.y + 110))
        self.sleep.side_effect = OSError("wake unsupported")
        await self.pm.update(100, False)
        self.sleep.assert_called_once_with(self.app.touch_gui.irq, 1)
        self.app.display.restore_backlight.assert_called_once()
        self.assertFalse(self.pm.off)
        self.app.display.set_backlight.assert_called_with(65)

    async def test_recording_manual_standby_never_reboots(self):
        self.app.recorder.state = RouteRecorder.RECORDING
        await self.pm.update(700000, False)
        self.app.display.sleep_in.assert_not_called()
        self.pm.request_sleep()
        await self.pm.update(700010, False)
        self.assertTrue(self.pm.off)
        self.sleep.assert_not_called()

    async def test_protected_states(self):
        app = self.app
        nav = app.hud.widgets["NAVIGATION"]
        for obj, name, value in (
            (app.recorder, "state", RouteRecorder.ERROR),
            (app.recorder, "state", RouteRecorder.PAUSED),
            (app, "_position_source", "gnss"),
            (nav, "streamer", object()),
            (nav.route_list, "_job", object()),
            (app.hud, "modal", object()),
            (app._optional_panel, "visible", True),
            (app.timer, "_paused", True),
        ):
            with patch.object(obj, name, value):
                self.assertTrue(self.pm.protected(), name)
        app.recorder.state = RouteRecorder.STOPPED
        app.recorder.has_points = True
        self.assertTrue(self.pm.protected())

    async def test_opt_in_deep_sleep_rechecks_irq(self):
        with patch.object(power.settings, "AUTO_DEEP_SLEEP_MS", 600000):
            self.app.touch_gui.touched.return_value = True
            await self.pm.update(600000, False)
            self.sleep.assert_not_called()
            self.app.touch_gui.touched.return_value = False
            await self.pm.update(601000, False)
            self.sleep.assert_called_once()


class HardwareContractTests(unittest.TestCase):
    def test_timer_fallback_pin_release_and_restore(self):
        machine, esp32, irq = Mock(), Mock(), Mock()
        machine.RTC().memory.return_value = b""
        irq.value.return_value = 1
        with patch.dict(sys.modules, {"machine": machine, "esp32": esp32}):
            power.enter_deep_sleep(irq, 2)
            esp32.wake_on_ext0.assert_called_once_with(
                pin=irq, level=esp32.WAKEUP_ALL_LOW
            )
            machine.deepsleep.assert_called_once_with(15000)
            machine.Pin().init.assert_called_with(machine.Pin.OUT, hold=False)
            machine.reset_cause.return_value = machine.DEEPSLEEP_RESET
            machine.RTC().memory.return_value = b"BKL\x02"
            self.assertEqual(power.boot_brightness(), 2)
            irq.value.return_value = 0
            power.enter_deep_sleep(irq, 2)
            machine.deepsleep.assert_called_once()
