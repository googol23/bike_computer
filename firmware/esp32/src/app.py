import asyncio
import time

import settings
import timer
from config import TFT_HEIGHT, TFT_WIDTH
from alarms import Alarm, AlarmsManager
from gpx.route_recorder import RouteRecorder
from gpx.utils import distance_2d_m
from hud import Hud
from power_manager import PowerManager
from touch_handler import TouchHandler
from widgets import (
    AlarmWidget,
    NavigationWidget,
    RouteRecorderWidget,
    TimerWidget,
    ValueWidget,
)
from widgets.buttom import Buttom
from widgets.text import TextWidget


def distance_formater(value):
    if value is None:
        return "N/A"

    if value < 10:
        return f"{value:.3f}"

    if value < 100:
        return f"{value:.2f}"

    if value < 1000:
        return f"{value:.1f}"

    return f"{value:.0f}"


class AppManager:
    _boot_start = None

    def __init__(
        self,
        display,
        charger,
        gnss_module,
        sensors,
        touch_gui=None,
        brightness_index=None,
    ):
        self.display = display
        self.charger = charger
        self.gnss_module = gnss_module

        self.touch_gui = touch_gui

        self.sensors = sensors

        self._ui_ready = asyncio.Event()
        self._tap_ms = None
        self._brightness_index = (
            settings.BACKLIGHT_START_PRESET
            if brightness_index is None
            else brightness_index
        )
        self.power = PowerManager(self)

        # Alarms/Remainders
        self.alarms_manager = AlarmsManager(
            [
                Alarm(
                    name="hydration",
                    period=settings.HYDRATION_INTERVAL_S,
                    osd_duration=8,
                    message="Drink Water!",
                ),
                Alarm(
                    name="food",
                    period=settings.FOOD_INTERVAL_S,
                    osd_duration=8,
                    message="Time for a snack!",
                ),
            ]
        )

        self._last_lat = None
        self._last_lon = None
        self._last_vel = None
        self._last_fix_ms = None
        self._gps_status = "GPS off"
        self._position_source = settings.POSITION_SOURCE
        self._total_distance = 0
        self._n_points = 0

        self.timer = timer.Timer()

        self.recorder = RouteRecorder(
            "routes/ride.gpx",
            buffer_size=20,
            duplicate_m=2,
            tolerance_m=3,
        )

        # HUD
        # HUD layout
        self.hud = Hud(self.display)

        margin = 5
        pad_height = 55

        alarm_panel_height = pad_height // 2
        alarm_panel_y = TFT_HEIGHT - margin - alarm_panel_height
        controls_y = alarm_panel_y - 61
        self.touch_handler = TouchHandler(
            self.hud.touch_target, self._tap, self._press_feedback
        )

        # TIMER
        pad_width = (TFT_WIDTH - 3 * margin) // 2

        self.hud.add_widget(
            TimerWidget(
                "TIMER",
                margin,
                85,
                pad_width,
                pad_height,
                timer=self.timer,
                on_pause=self._clear_position_anchor,
            )
        )

        # SPEED
        self.hud.add_widget(
            ValueWidget(
                "SPEED",
                margin,
                margin,
                TFT_WIDTH - 2 * margin,
                75,
                None,
                "SPEED",
                "km/h",
                value_font_size=48,
            )
        )

        self.hud.widgets["SPEED"].set_formater(lambda speed: f"{speed:.1f}")

        # DISTANCE
        self.hud.add_widget(
            ValueWidget(
                "DISTANCE",
                2 * margin + pad_width,
                85,
                pad_width,
                pad_height,
                0,
                "DISTANCE",
                "km",
            )
        )

        self.hud.widgets["DISTANCE"].set_formater(distance_formater)

        self.hud.add_widget(
            TextWidget(
                "GPS_STATUS",
                margin,
                142,
                pad_width,
                28,
                self._gps_status,
                16,
                align="center",
            )
        )
        self.hud.add_widget(
            TextWidget(
                "REC_STATUS",
                2 * margin + pad_width,
                142,
                pad_width,
                28,
                "Rec: Ready",
                16,
                align="center",
            )
        )

        # NAVIGATION
        navigation_y = 174
        navigation_width = TFT_WIDTH - 2 * margin

        navigation_height = controls_y - margin - navigation_y

        self.hud.add_widget(
            NavigationWidget(
                "NAVIGATION",
                margin,
                navigation_y,
                navigation_width,
                navigation_height,
                async_routes=True,
                request_render=self._request_render,
            )
        )
        self.hud.widgets["NAVIGATION"].open()
        # self.hud.widgets["NAVIGATION"].load_route("/routes/arheilgen_to_ludwigsturm.gpx")

        self.hud.add_widget(
            RouteRecorderWidget(
                "ROUTE_RECORDER",
                margin,
                navigation_y,
                navigation_width,
                navigation_height,
                recorder=self.recorder,
                can_record=self._position_source == "gnss",
                on_brightness=self._cycle_brightness,
                on_sleep=self.power.request_sleep if touch_gui is not None else None,
                brightness=settings.BACKLIGHT_PRESETS[self._brightness_index],
            )
        )
        self.hud.widgets["ROUTE_RECORDER"].close()

        self._optional_panel = None
        self._panel_selectors = [("RIDE", "ROUTE_RECORDER", "Ride")]
        if settings.HR_ENABLED:
            try:
                from widgets.heart_rate import HeartRateWidget
            except ImportError as exc:
                print("HR extension unavailable:", exc)
            else:
                self._optional_panel = HeartRateWidget(
                    "HEART_RATE",
                    margin,
                    navigation_y,
                    navigation_width,
                    navigation_height,
                    self._request_render,
                )
                self.hud.add_widget(self._optional_panel)
                self._panel_selectors.append(
                    ("HR_TOGGLE", self._optional_panel.name, "HR")
                )

        control_width = pad_width
        ride_x = 2 * margin + pad_width
        if self._optional_panel is not None:
            control_width = (TFT_WIDTH - 4 * margin) // 3
            ride_x = 3 * margin + 2 * control_width

        self.hud.add_widget(
            Buttom(
                "ROUTES",
                margin,
                controls_y,
                control_width,
                56,
                on_push=self._open_routes,
                text="Routes",
            )
        )
        if self._optional_panel is not None:
            self.hud.add_widget(
                Buttom(
                    "HR_TOGGLE",
                    2 * margin + control_width,
                    controls_y,
                    control_width,
                    56,
                    on_push=self._toggle_optional_panel,
                    text="HR",
                    text_padding=2,
                )
            )
        self.hud.add_widget(
            Buttom(
                "RIDE",
                ride_x,
                controls_y,
                control_width,
                56,
                on_push=self._toggle_ride_panel,
                text="Ride",
                text_padding=2 if self._optional_panel is not None else 4,
            )
        )

        # Diagnostics share the footer without covering reminder messages.
        alarm_width = TFT_WIDTH - 2 * margin
        if settings.HTU21_OSD:
            osd_width = 132
            alarm_width -= osd_width + margin
            osd = TextWidget(
                "HTU21_OSD",
                TFT_WIDTH - margin - osd_width,
                alarm_panel_y,
                osd_width,
                alarm_panel_height,
                "HTU21 --",
                8,
                align="right",
            )
            osd.vcenter = True
            self.hud.add_widget(osd)
        self.hud.add_widget(
            AlarmWidget(
                "ALARMS",
                margin,
                alarm_panel_y,
                alarm_width,
                alarm_panel_height,
                self.alarms_manager,
            )
        )

        self._ui_metrics = None
        if settings.UI_METRICS_OSD:
            self._ui_metrics = TextWidget(
                "UI_METRICS",
                margin,
                alarm_panel_y,
                alarm_width,
                alarm_panel_height,
                "UI --",
                8,
            )
            self._ui_metrics.vcenter = True

    def _request_render(self):
        if not self.power.off:
            self._ui_ready.set()

    def _cycle_brightness(self):
        presets = settings.BACKLIGHT_PRESETS
        self._brightness_index = (self._brightness_index + 1) % len(presets)
        level = presets[self._brightness_index]
        self.display.set_backlight(level)
        return level

    def _open_routes(self):
        self._select_panel("NAVIGATION")
        navigation = self.hud.widgets["NAVIGATION"]
        navigation.open_routes()
        self.hud.modal = navigation.route_list

    def _select_panel(self, name):
        widgets = self.hud.widgets
        navigation = widgets["NAVIGATION"]
        if name != navigation.name and navigation.visible:
            navigation.close()
        for _, other, _ in self._panel_selectors:
            panel = widgets[other]
            if other != name and panel.visible:
                panel.close()
        if not widgets[name].visible:
            widgets[name].open()
        for selector, panel, normal in self._panel_selectors:
            button = widgets.get(selector)
            if button is not None:
                label = "Dashboard" if name == panel else normal
                if button.text.text != label:
                    button.text.set_text(label)
                    button.dirty = True
        self._request_render()

    def _show_ride_panel(self, show):
        if show or self.hud.widgets["ROUTE_RECORDER"].visible:
            self._select_panel("ROUTE_RECORDER" if show else "NAVIGATION")

    def _toggle_optional_panel(self):
        panel = self._optional_panel
        self._select_panel("NAVIGATION" if panel.visible else panel.name)

    def _toggle_ride_panel(self):
        self._show_ride_panel(not self.hud.widgets["ROUTE_RECORDER"].visible)

    def _press_feedback(self, target, point, pressed):
        if self.hud.set_button_pressed(target, point, pressed):
            self._request_render()

    def _tap(self, point):
        if settings.UI_PROFILE:
            self._tap_ms = time.ticks_ms()
        self.hud.tap(point)
        if self.hud.modal is not None and not self.hud.modal.visible:
            self.hud.modal = None
        self._update_ride_status()
        self._request_render()

    def _clear_position_anchor(self):
        self._last_lat = None
        self._last_lon = None

    # -----------------------------
    # GPX callback
    # -----------------------------
    def on_gpx(self, lat, lon, vel, fix_type):
        """Update live data independently of the elapsed-time/distance counters."""
        self._last_vel = vel
        self._request_render()
        self.hud.widgets["SPEED"].update((vel,))
        self.hud.widgets["NAVIGATION"].update((lat, lon))
        if not self.timer.is_running() or self.timer.is_paused():
            self._clear_position_anchor()
            return
        if (lat, lon) == (self._last_lat, self._last_lon):
            return
        if self._last_lat is not None:
            distance = distance_2d_m(self._last_lat, self._last_lon, lat, lon)
            if distance >= 1:
                self._total_distance += distance * 0.001
        self._last_lat, self._last_lon = lat, lon
        self._n_points += 1
        self.hud.widgets["DISTANCE"].update((self._total_distance,))

    def _set_gps_status(self, status):
        if self._gps_status != status:
            self._gps_status = status
            self.hud.widgets["GPS_STATUS"].set_text(status)
            self._request_render()

    def _update_ride_status(self):
        widgets = self.hud.widgets
        state = self.recorder.state
        if state == RouteRecorder.RECORDING:
            text = "Rec: Active" if self._gps_status == "GPS ready" else "Rec: No GPS"
        else:
            text = {
                RouteRecorder.READY: "Rec: Ready",
                RouteRecorder.PAUSED: "Rec: Paused",
                RouteRecorder.STOPPED: "Rec: Stopped",
                RouteRecorder.SAVED: "Rec: Saved",
                RouteRecorder.ERROR: "Rec: Error",
            }.get(state, "Rec: Error")
        widgets["REC_STATUS"].set_text(text)
        moving = (
            self._gps_status == "GPS ready"
            and self._last_vel is not None
            and self._last_vel >= settings.MOVING_SPEED_KMH
        )
        if moving:
            if self.hud.modal is not None and self.hud.modal.visible:
                self.hud.modal.dismiss()
                self.hud.modal = None
            if widgets["ROUTE_RECORDER"].visible:
                self._show_ride_panel(False)
        panel = getattr(self, "_optional_panel", None)
        if panel is not None:
            panel.set_controls_enabled(not moving)
        selectors = getattr(self, "_panel_selectors", (("RIDE", None, None),))
        self._set_selector_enabled(widgets["ROUTES"], not moving)
        for name, _, _ in selectors:
            self._set_selector_enabled(widgets[name], not moving)

    @staticmethod
    def _set_selector_enabled(button, enabled):
        if button.enabled != enabled:
            button.enabled = enabled
            button.dirty = True

    def _clear_live_position(self, status):
        self._last_vel = None
        self._clear_position_anchor()
        self.hud.widgets["SPEED"].update((None,))
        self.hud.widgets["NAVIGATION"].update(None)
        self._set_gps_status(status)
        self._update_ride_status()

    def _expire_gnss_fix(self, now):
        if (
            self._last_fix_ms is not None
            and time.ticks_diff(now, self._last_fix_ms) >= settings.GPS_FIX_TIMEOUT_MS
        ):
            self._last_fix_ms = None
            self._clear_live_position("GPS fix lost")

    def _process_gnss_fix(self, fix):
        if not fix or fix["fix"] != 3 or fix["h_acc"] >= 50:
            return False

        self._last_fix_ms = time.ticks_ms()
        self._set_gps_status("GPS ready")
        self.on_gpx(fix["lat"], fix["lon"], fix["speed"] * 3.6, fix["fix"])
        try:
            self.recorder.add_point(fix)
        except OSError as exc:
            print("Recording write failed:", exc)
            self.hud.widgets["ROUTE_RECORDER"].show_error(
                "Write failed; ride kept as .part"
            )
        self._update_ride_status()
        return True

    async def _gnss_loop(self):
        while True:
            try:
                self._process_gnss_fix(self.gnss_module.poll())
            except Exception as e:
                print("GNSS update failed:", e)

            self._expire_gnss_fix(time.ticks_ms())
            await asyncio.sleep_ms(settings.GNSS_POLL_MS)

    async def gnss_sim_loop(self):
        from gpx.streamer import GPXStreamer

        self._set_gps_status("Simulation")
        gnss_sim = None
        try:
            gnss_sim = GPXStreamer("routes/arheilgen_to_ludwigsturm.gpx")
            for i in range(gnss_sim.rcb.n - 1):
                lat_0, lon_0, _ = gnss_sim.get_point(i)
                lat_1, lon_1, _ = gnss_sim.get_point(i + 1)

                for t in range(2):
                    self.on_gpx(
                        lat_0 + (lat_1 - lat_0) * t / 2,
                        lon_0 + (lon_1 - lon_0) * t / 2,
                        25,
                        2,
                    )
                    await asyncio.sleep(0.5)

            if gnss_sim.rcb.n:
                lat, lon, _ = gnss_sim.get_point(gnss_sim.rcb.n - 1)
                self.on_gpx(lat, lon, 25, 2)
        except (OSError, ValueError) as exc:
            print("Simulation failed:", exc)
            self._clear_live_position("Sim unavailable")
        else:
            self._clear_live_position("Sim finished")
        finally:
            if gnss_sim is not None:
                gnss_sim.rcb.close()

    # -----------------------------
    # UI loop (ONLY place rendering happens)
    # -----------------------------
    async def _ui_loop(self):
        metrics = self._ui_metrics
        if metrics is not None:
            alarms = self.hud.widgets["ALARMS"]
            window_start = None
            updates = 0
            rate = 0.0
        while True:
            await self._ui_ready.wait()
            self._ui_ready.clear()
            if self.power.off:
                continue
            if metrics is not None:
                draw_start = time.ticks_us()
                footer_cleared = alarms.dirty
            self.hud.render()
            if metrics is not None:
                draw_ms = (time.ticks_diff(time.ticks_us(), draw_start) + 500) // 1000
                # The overlay is not a HUD invalidation source. Draw the last
                # completed update's stats only alongside ordinary pixel work.
                if (
                    self.display.has_pending_pixels()
                    and not alarms.visible
                    and (metrics.dirty or footer_cleared)
                ):
                    metrics.dirty = True
                    metrics.render(self.display)
            flush_ms = self.display.flush()
            if self._boot_start is not None:
                print("Boot: dashboard ms", time.ticks_diff(time.ticks_ms(), self._boot_start))
                self._boot_start = None
            if metrics is not None and self.display.last_flush_bytes:
                now = time.ticks_ms()
                if window_start is None:
                    window_start = now
                else:
                    updates += 1
                    elapsed = time.ticks_diff(now, window_start)
                    if elapsed >= 1000:
                        rate = updates * 1000 / elapsed
                        window_start = now
                        updates = 0
                # Bounded fields fit beside HTU21 at the 8 px font. D/L are
                # milliseconds; saturated values keep slow transfers in bounds.
                metrics.set_text(
                    "%.1f/s D%d L%d"
                    % (
                        min(rate, 99.9),
                        min(draw_ms, 999),
                        min(flush_ms, 999),
                    )
                )
            if settings.UI_PROFILE and self.display.last_flush_bytes:
                print("LCD:", self.display.last_flush_bytes, "bytes,", flush_ms, "ms")
                if self._tap_ms is not None:
                    print(
                        "Touch accepted to LCD:",
                        time.ticks_diff(time.ticks_ms(), self._tap_ms),
                        "ms",
                    )
            self._tap_ms = None

    async def _touch_loop(self):
        if self.touch_gui is None:
            return

        while True:
            down = self.touch_gui.touched()
            if await self.power.update(time.ticks_ms(), down):
                if self.power.off:
                    if await self.touch_gui.wait_for_touch():
                        await self.power.wake()
                else:
                    await asyncio.sleep_ms(settings.TOUCH_IDLE_POLL_MS)
                continue
            self.touch_handler.update(self.touch_gui.get_point() if down else None)

            await asyncio.sleep_ms(
                settings.TOUCH_POLL_MS
                if self.touch_handler.active
                else settings.TOUCH_IDLE_POLL_MS
            )

    async def _charger_loop(self):
        while True:
            change = self.charger.poll()
            if change is not None:
                state, stat1, stat2 = change
                print(
                    "BQ25185 ms=%d state=%s STAT1=%d STAT2=%d"
                    % (time.ticks_ms(), state, stat1, stat2)
                )
            await asyncio.sleep_ms(self.charger.POLL_MS)

    async def _sensor_reading(self):
        sensor = self.sensors[0]
        osd = self.hud.widgets.get("HTU21_OSD")
        serial = settings.HTU21_SERIAL
        delay = settings.HTU21_PERIOD_MS
        if type(delay) is not int or not 1000 <= delay <= 3600000:
            delay = 5000
        failed = False
        while True:
            if self.power.off:
                await asyncio.sleep_ms(delay)
                continue
            try:
                temperature, humidity = await sensor.read_async()
            except OSError as exc:
                if serial and not failed:
                    print("HTU21 unavailable:", exc)
                failed = True
                text = "HTU21 --"
            else:
                failed = False
                if serial:
                    print(
                        "HTU21 temp_c=%.2f humidity_rh=%.2f" % (temperature, humidity)
                    )
                if osd is not None:
                    text = "%.1fC %.1f%%RH" % (temperature, humidity)
            if osd is not None and osd.text != text:
                osd.set_text(text)
                self._request_render()
            await asyncio.sleep_ms(delay)

    async def _status_loop(self):
        timer_widget = self.hud.widgets["TIMER"]
        alarms = self.hud.widgets["ALARMS"]
        panel = self._optional_panel
        while True:
            timer_widget.update(self.timer.elapsed_hms())
            for alarm in self.alarms_manager.update():
                alarms.activate(alarm)
            alarms.update(None)
            if timer_widget.dirty or alarms.dirty:
                self._request_render()
            if panel is not None and panel.visible:
                panel.tick(time.ticks_ms())
            await asyncio.sleep_ms(1000 if self.power.off else 200)

    # -----------------------------
    # run system
    # -----------------------------
    async def run(self, boot_start=None):
        source = settings.POSITION_SOURCE
        if source not in ("none", "gnss", "gpx_sim"):
            raise ValueError("Unknown position source: " + str(source))

        self.timer.start()
        self._set_gps_status(
            "Waiting for GPS"
            if source == "gnss"
            else "Simulation"
            if source == "gpx_sim"
            else "GPS off"
        )
        if boot_start is not None:
            self._boot_start = boot_start
            self._request_render()
        asyncio.create_task(self._ui_loop())
        asyncio.create_task(self._touch_loop())
        asyncio.create_task(self._status_loop())
        if self.charger is not None:
            asyncio.create_task(self._charger_loop())
        if (settings.HTU21_SERIAL or settings.HTU21_OSD) and self.sensors:
            asyncio.create_task(self._sensor_reading())

        if source == "gnss":
            asyncio.create_task(self._gnss_loop())
        elif source == "gpx_sim":
            asyncio.create_task(self.gnss_sim_loop())

        while True:
            await asyncio.sleep(1)
