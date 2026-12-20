"""Display standby keeps the application alive; deep sleep reboots it."""

import asyncio
import time

import config
import settings
from gpx.route_recorder import RouteRecorder


def boot_brightness():
    import machine

    index = settings.BACKLIGHT_START_PRESET
    if machine.reset_cause() == machine.DEEPSLEEP_RESET:
        print("Power: wake reason", machine.wake_reason())
        data = machine.RTC().memory() or b""
        if (
            len(data) == 4
            and data[:3] == b"BKL"
            and data[3] < len(settings.BACKLIGHT_PRESETS)
        ):
            index = data[3]
    return index


def enter_deep_sleep(irq, brightness_index):
    import machine

    import esp32

    if hasattr(esp32, "wake_on_ext0"):
        esp32.wake_on_ext0(pin=irq, level=esp32.WAKEUP_ALL_LOW)
    else:
        esp32.wake_on_ext1(pins=(irq,), level=esp32.WAKEUP_ALL_LOW)
    rtc = machine.RTC()
    if not rtc.memory() or rtc.memory()[:3] == b"BKL":
        rtc.memory(b"BKL" + bytes((brightness_index,)))

    # Keep SPI devices deselected, reset inactive and backlight dark while
    # the digital GPIO domain is off. Release these holds on the next boot.
    held = []
    try:
        for number, value in SLEEP_PINS:
            pin = machine.Pin(number)
            pin.init(machine.Pin.OUT, value=value, hold=True)
            held.append(pin)
        if irq.value() == 0:
            return
        if settings.SLEEP_FALLBACK_MS:
            machine.deepsleep(settings.SLEEP_FALLBACK_MS)
        else:
            machine.deepsleep()
    finally:
        # Only reached if sleep was aborted or failed.
        for pin in held:
            pin.init(machine.Pin.OUT, hold=False)


SLEEP_PINS = (
    (config.DISPLAY_PIN_LED, 0),
    (config.DISPLAY_PIN_RST, 1),
    (config.DISPLAY_PIN_CS, 1),
    (config.TOUCH_PIN_CS, 1),
    (config.SD_PIN_CS, 1),
)


class PowerManager:
    def __init__(self, app):
        self.app = app
        self.off = self.dimmed = self.requested = False
        self._idle_since = None
        self._deep_failed = False
        # A finger still down after a deep-sleep boot must not tap a control.
        self._release_samples = 2

    def request_sleep(self):
        self.requested = True

    def protected(self):
        app = self.app
        recorder = app.recorder
        nav = app.hud.widgets["NAVIGATION"]
        hr = app._optional_panel
        return (
            recorder.state
            not in (RouteRecorder.READY, RouteRecorder.SAVED, RouteRecorder.STOPPED)
            or (recorder.state == RouteRecorder.STOPPED and recorder.has_points)
            or app._position_source != "none"
            or app.timer.is_paused()
            or nav.streamer is not None
            or nav.preparing_route
            or app.hud.modal is not None
            or (hr is not None and (hr.visible or hr.client._task is not None))
        )

    async def wake(self):
        app = self.app
        if self.off:
            app.display.sleep_out()
            await asyncio.sleep_ms(150)
            app.display.resume_display()
            self.off = False
            app._request_render()
            await asyncio.sleep_ms(0)
        app.display.set_backlight(settings.BACKLIGHT_PRESETS[app._brightness_index])
        self.dimmed = self._deep_failed = False
        self._release_samples = 2
        self._idle_since = None

    async def update(self, now, down):
        """Return True when the touch belongs to power management, not the HUD."""
        app = self.app
        if down:
            self._idle_since = now
            self.requested = False
            if self.off or self.dimmed:
                await self.wake()
                return True
        if self._release_samples:
            self._release_samples = 2 if down else self._release_samples - 1
            return True
        if down or app.touch_handler.active:
            return False
        if self._idle_since is None:
            self._idle_since = now
        elapsed = time.ticks_diff(now, self._idle_since)
        manual = self.requested
        self.requested = False
        if not manual and elapsed < settings.DISPLAY_DIM_MS:
            return self.off
        protected = self.protected()
        if protected and not manual:
            self._idle_since = now
            return self.off
        if not self.off and (manual or elapsed >= settings.DISPLAY_OFF_MS):
            self.off = True
            app.display.sleep_in()
            await asyncio.sleep_ms(120)
        elif not self.dimmed and not self.off:
            app.display.set_backlight(settings.DIM_BRIGHTNESS)
            self.dimmed = True

        auto = settings.AUTO_DEEP_SLEEP_MS
        if (
            self.off
            and not self._deep_failed
            and (manual or (auto and elapsed >= auto))
            and not self.protected()
            and not app.touch_gui.touched()
        ):
            try:
                app.display.park_backlight()
                try:
                    enter_deep_sleep(app.touch_gui.irq, app._brightness_index)
                finally:
                    app.display.restore_backlight()
            except Exception as exc:
                print("Deep sleep unavailable:", exc)
                await self.wake()
                self._deep_failed = True
        return self.off or manual
