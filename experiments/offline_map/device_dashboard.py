"""Experimental in-RAM dashboard overlay. Host prepends device_bench helpers.

Never install as main.py. REPLAY_POINTS and EXPECTED_HEADER come from host.
"""

import asyncio
import builtins

import app as app_module
import framebuf
import settings
from widgets.route import RouteWidget

# Runtime-only setting. No settings.py write, UART fixes or recorder callbacks.
settings.POSITION_SOURCE = "gpx_sim"
settings.UI_PROFILE = False
settings.UI_METRICS_OSD = True


class DashboardMap(RouteWidget):
    def __init__(self, original, file, header):
        super().__init__(original.name, original.x, original.y, original.w, original.h)
        _, _, w, h, _, self.period, self.frames, self.count, _ = header
        if (self.x, self.y, self.w, self.h) != (MAP_X, MAP_Y, w, h):
            raise ValueError("Pack does not fit deployed navigation viewport")
        self.file = file
        self.stride = ((w * h * 2 + 511) // 512) * 512
        self.base = bytearray(self.stride)
        self.base_fb = framebuf.FrameBuffer(self.base, w, h, framebuf.RGB565)
        self.restorer = None
        self.samples = bytearray(self.count * SAMPLE_SIZE)
        file.seek(BLOCK + self.frames * self.stride)
        read_exact(file, self.samples)
        self.current = -1
        self.index = self.painted = -1
        self.old_x = self.old_y = 0
        self.force = True
        self.loads = self.read_us = self.draw_us = self.max_read_us = 0

    def set_streamer(self, streamer):
        self.streamer = streamer

    def project_to_screen(self):
        # The offline pack already uses north-up Mercator coordinates.
        pass

    def _mark_all_dirty(self):
        self.dirty = True
        self.force = True

    def update(self, values):
        self.dirty = self.dirty or self.index != self.painted

    def render(self, display):
        if self.index < 0:
            self.dirty = False
            return
        frame, x, y = struct.unpack_from(SAMPLE, self.samples, self.index * SAMPLE_SIZE)
        if not (
            0 <= frame < self.frames
            and RADIUS <= x < self.w - RADIUS
            and RADIUS <= y < self.h - RADIUS
        ):
            raise ValueError("Invalid replay sample")
        changed = frame != self.current
        if changed:
            t = time.ticks_us()
            self.file.seek(BLOCK + frame * self.stride)
            read_exact(self.file, self.base)
            duration = time.ticks_diff(time.ticks_us(), t)
            self.read_us += duration
            self.max_read_us = max(self.max_read_us, duration)
            self.loads += 1
        t = time.ticks_us()
        if self.restorer is None:
            self.restorer = MarkerRestore(display, self.base_fb, framebuf)
        if changed or self.force:
            display.blit(self.base_fb, self.x, self.y, self.w, self.h)
        elif (x, y) != (self.old_x, self.old_y):
            self.restorer.restore(self.old_x, self.old_y)
        if changed or self.force or (x, y) != (self.old_x, self.old_y):
            marker(display, x, y)
            # Attribution is refreshed if a marker restoration touches it.
            display.text(
                self.x + 1,
                self.y + 1,
                self.w - 2,
                8,
                "OSM contributors",
                0xFFFF,
                font_size=8,
            )
        self.draw_us += time.ticks_diff(time.ticks_us(), t)
        self.current, self.old_x, self.old_y = frame, x, y
        self.painted = self.index
        self.force = self.dirty = False


class DashboardApp(app_module.AppManager):
    async def gnss_sim_loop(self):
        self._set_gps_status("Simulation")
        period_us = self.map.period * 1000
        due = time.ticks_us()
        for i, point in enumerate(REPLAY_POINTS):
            self.map.index = i
            if self.pending is not None:
                self.coalesced += 1
            self.pending = (i, due)
            if HR_TEST:
                self.hr_probe.drive(self, i)
            # Exercise occlusion/reopen through the actual panel selector.
            if not INTERACTIVE and i == len(REPLAY_POINTS) // 3:
                self._select_panel("ROUTE_RECORDER")
                print(
                    "PANEL_TEST Ride",
                    "origin",
                    "scripted",
                    "sample",
                    i,
                    "elapsed_ms",
                    time.ticks_diff(time.ticks_us(), self.test_started_us) // 1000,
                )
            if not INTERACTIVE and i == len(REPLAY_POINTS) // 3 + 2:
                self._select_panel("NAVIGATION")
                print(
                    "PANEL_TEST Dashboard",
                    "origin",
                    "scripted",
                    "sample",
                    i,
                    "elapsed_ms",
                    time.ticks_diff(time.ticks_us(), self.test_started_us) // 1000,
                )
            t = time.ticks_us()
            self.on_gpx(point[0], point[1], 25, 2)
            self.max_fix_us = max(self.max_fix_us, time.ticks_diff(time.ticks_us(), t))
            due = time.ticks_add(due, period_us)
            wait = time.ticks_diff(due, time.ticks_us())
            if wait < 0:
                self.replay_late += 1
                due = time.ticks_us()
            else:
                await asyncio.sleep_ms((wait + 999) // 1000)
        self._set_gps_status("Sim finished")
        self.finished.set()

    def _press_feedback(self, target, point, pressed):
        if not LOCK_INPUT:
            super()._press_feedback(target, point, pressed)

    def _tap(self, point):
        if LOCK_INPUT:
            self.ignored_taps += 1
            print("HR_DIAGNOSTIC_IGNORED_TOUCH", point)
            return
        target = self.hud.touch_target(point)
        if target is not None:
            if self.tap_pending is not None:
                self.tap_coalesced += 1
            self.tap_count += 1
            self.tap_pending = (time.ticks_us(), getattr(target, "name", "unknown"))
        super()._tap(point)
        print(
            "DASH_TAP",
            "point",
            point,
            "target",
            getattr(target, "name", None),
            "navigation_visible",
            self.hud.widgets["NAVIGATION"].visible,
            "brightness",
            settings.BACKLIGHT_PRESETS[self._brightness_index],
            "timer_paused",
            self.timer.is_paused(),
        )

    def _open_routes(self):
        print("FIXED_ROUTE_TEST: route switching disabled; pack is route-specific")

    async def heartbeat(self):
        last_report = time.ticks_ms()
        while True:
            due = time.ticks_add(time.ticks_us(), 20000)
            await asyncio.sleep_ms(20)
            self.max_loop_lag_us = max(
                self.max_loop_lag_us, max(0, time.ticks_diff(time.ticks_us(), due))
            )
            self.low_free = min(self.low_free, gc.mem_free())
            if time.ticks_diff(time.ticks_ms(), last_report) >= 5000:
                last_report = time.ticks_ms()
                print(
                    "DASH_SAMPLE",
                    self.map.index,
                    "gc_free",
                    gc.mem_free(),
                    "ui_flushes",
                    self.flushes,
                    "pixel_bytes",
                    self.pixel_bytes,
                    "max_flush_us",
                    self.max_flush_us,
                    "max_loop_lag_us",
                    self.max_loop_lag_us,
                    "delivery_misses",
                    self.delivery_misses,
                    "map_visible",
                    self.hud.widgets["NAVIGATION"].visible,
                )

    async def run(self, boot_start=None):
        self.finished = asyncio.Event()
        self.flushes = self.pixel_bytes = self.flush_us = self.ui_draw_us = 0
        self.max_flush_us = self.max_loop_lag_us = self.max_fix_us = 0
        self.delivery_misses = self.replay_late = self.coalesced = self.errors = 0
        self.deliveries = self.hidden_deliveries = self.max_delivery_us = 0
        self.pending = None
        self.tap_pending = None
        self.tap_count = self.tap_deliveries = self.tap_coalesced = 0
        self.ignored_taps = 0
        self.max_tap_us = 0
        self.arrow_decodes = self.arrow_decode_us = self.max_arrow_decode_us = 0
        self.last_ui_draw_us = 0
        self.low_free = gc.mem_free()
        nav = self.hud.widgets["NAVIGATION"]
        file = open("/_offline_bench.omap", "rb")
        header = struct.unpack(HEADER, file.read(HEADER_SIZE))
        if header != EXPECTED_HEADER:
            raise ValueError("Uploaded pack differs from host test header")
        self.map = DashboardMap(nav.route_widget, file, header)
        if MAP_ENABLED:
            nav.route_widget = self.map
            nav.widgets[0] = self.map
        self.hud.widgets["ROUTE_RECORDER"].can_record = False
        self.hud.widgets["ROUTE_RECORDER"]._sync_controls()

        # Read prepared caches only, never build/replace route files.
        class Route:
            gpx_path = "routes/arheilgen_to_ludwigsturm.gpx"

        await nav.load_prepared_route(Route())
        original_render = self.hud.render
        original_flush = self.display.flush
        import widgets.navigation_info as nav_info_module

        original_arrow = nav_info_module.ArrowSprites
        profile_restores = []
        profile_stats = {}

        def profile_widget(widget, label):
            original = widget.render
            stats = [0, 0, 0]
            profile_stats[label] = stats

            def timed(display):
                t = time.ticks_us()
                result = original(display)
                duration = time.ticks_diff(time.ticks_us(), t)
                stats[0] += 1
                stats[1] += duration
                stats[2] = max(stats[2], duration)
                if duration >= 100000:
                    print(
                        "DASH_SLOW_WIDGET",
                        label,
                        "sample",
                        self.map.index,
                        "duration_us",
                        duration,
                    )
                return result

            profile_restores.append((widget, original))
            widget.render = timed

        for label, widget in self.hud.widgets.items():
            profile_widget(widget, label)
        profile_widget(nav.route_widget, "MAP" if MAP_ENABLED else "ROUTE_TRACE")
        profile_widget(nav.nav_info_widget, "TURN_PANEL")
        profile_widget(nav.nav_info_widget.desc, "TURN_DESCRIPTION")
        profile_widget(nav.nav_info_widget.distance, "TURN_DISTANCE")
        self.arrow_blit_us = self.max_arrow_blit_us = 0
        original_region_transfer = self.display._flush_region
        fast_transfer = None
        if FAST_LCD:
            from st7796_psram import _swap_rgb565

            fast_transfer = ChunkedRegionTransfer(self.display, framebuf, _swap_rgb565)
            self.display._flush_region = fast_transfer.flush_region
        self.hr_probe = (
            HRProbe(self.map, self.display) if (HR_TEST or PREPARE_BLE) else None
        )
        if self.hr_probe is not None:
            self.hr_probe.install(cache_ble=PREPARE_BLE)
            if PREPARE_BLE:
                self.display.text(
                    5, 220, 310, 16, "Preparing HR test...", 0xFFFF, font_size=8
                )
                self.display.flush()
                self.hr_probe.preload()

        from theme import ARROW_COLOR_ROLES, COLORS

        arrow_theme = tuple(
            (role, COLORS[role]) for role in sorted(set(ARROW_COLOR_ROLES.values()))
        )
        arrow_cache = OneArrowCache(original_arrow, framebuf)

        def profile_arrow(display, sign, w=128, h=128):
            before = arrow_cache.misses
            t = time.ticks_us()
            if FAST_ARROWS:
                result = arrow_cache.get(display, sign, w, h, arrow_theme)
            else:
                result = original_arrow(display, sign, w, h)
            duration = time.ticks_diff(time.ticks_us(), t)
            decoded = not FAST_ARROWS or arrow_cache.misses != before
            if decoded:
                self.arrow_decodes += 1
                self.arrow_decode_us += duration
                self.max_arrow_decode_us = max(self.max_arrow_decode_us, duration)
            print(
                "DASH_ARROW_DECODE" if decoded else "DASH_ARROW_CACHE_HIT",
                "sample",
                self.map.index,
                "duration_us",
                duration,
            )
            original_blit = result.blit
            app = self

            class ProfiledArrow:
                def blit(self, x, y):
                    t = time.ticks_us()
                    original_blit(x, y)
                    duration = time.ticks_diff(time.ticks_us(), t)
                    app.arrow_blit_us += duration
                    app.max_arrow_blit_us = max(app.max_arrow_blit_us, duration)
                    print(
                        "DASH_ARROW_BLIT",
                        "sample",
                        app.map.index,
                        "duration_us",
                        duration,
                    )

            return ProfiledArrow()

        def render():
            t = time.ticks_us()
            original_render()
            if not MAP_ENABLED:
                self.map.painted = self.map.index
            self.last_ui_draw_us = time.ticks_diff(time.ticks_us(), t)
            self.ui_draw_us += self.last_ui_draw_us

        def flush():
            t = time.ticks_us()
            result = original_flush()
            end = time.ticks_us()
            duration = time.ticks_diff(end, t)
            self.flush_us += duration
            self.max_flush_us = max(self.max_flush_us, duration)
            if self.display.last_flush_bytes:
                self.flushes += 1
                self.pixel_bytes += self.display.last_flush_bytes
                if self.hr_probe is not None:
                    self.hr_probe.after_flush(end)
                if self.tap_pending is not None:
                    accepted, target = self.tap_pending
                    latency = time.ticks_diff(end, accepted)
                    self.tap_deliveries += 1
                    self.max_tap_us = max(self.max_tap_us, latency)
                    print("DASH_TAP_TO_LCD", "target", target, "latency_us", latency)
                    self.tap_pending = None
            if self.pending is not None:
                index, due = self.pending
                visible = nav.visible and not (
                    nav._route_list and nav._route_list.visible
                )
                if visible and self.map.painted == index:
                    latency = time.ticks_diff(end, due)
                    self.max_delivery_us = max(self.max_delivery_us, latency)
                    if latency > self.map.period * 1000:
                        self.delivery_misses += 1
                        print(
                            "DASH_LATE",
                            index,
                            "latency_us",
                            latency,
                            "ui_draw_us",
                            self.last_ui_draw_us,
                            "flush_us",
                            duration,
                            "map_frame",
                            self.map.current,
                        )
                    self.deliveries += 1
                    self.pending = None
                elif not visible:
                    self.hidden_deliveries += 1
                    self.pending = None
            return result

        def exception_handler(loop, context):
            self.errors += 1
            print("DASH_TASK_ERROR", context)
            self.finished.set()

        asyncio.get_event_loop().set_exception_handler(exception_handler)
        self.hud.render = render
        self.display.flush = flush
        memory("dashboard_before")
        tasks("dashboard_before")
        print(
            "DASH_START",
            "period_ms",
            self.map.period,
            "samples",
            self.map.count,
            "map_enabled",
            MAP_ENABLED,
            "fast_arrows",
            FAST_ARROWS,
            "hr_test",
            HR_TEST,
            "prepare_ble",
            PREPARE_BLE,
            "fast_lcd",
            FAST_LCD,
            "input_locked",
            LOCK_INPUT,
            "interactive",
            INTERACTIVE,
            "recording",
            False,
            "storage",
            "internal_flash",
            "sensor_count",
            len(self.sensors),
            "touch",
            self.touch_gui is not None,
        )
        nav_info_module.ArrowSprites = profile_arrow
        # Run the deployed coroutines with explicit task ownership so all are
        # cancelled before the read-only guard is released after the finite test.
        self.timer.start()
        self._set_gps_status("Simulation")
        self._boot_start = boot_start
        self._request_render()
        running = [
            asyncio.create_task(coro)
            for coro in (
                self._ui_loop(),
                self._touch_loop(),
                self._status_loop(),
                self.gnss_sim_loop(),
                self.heartbeat(),
            )
        ]
        if self.charger is not None:
            running.append(asyncio.create_task(self._charger_loop()))
        if (settings.HTU21_SERIAL or settings.HTU21_OSD) and self.sensors:
            running.append(asyncio.create_task(self._sensor_reading()))
        started = time.ticks_us()
        self.test_started_us = started
        try:
            await self.finished.wait()
            await asyncio.sleep_ms(100)
            elapsed = time.ticks_diff(time.ticks_us(), started)
            print(
                "DASH_SUMMARY",
                "elapsed_us",
                elapsed,
                "samples",
                self.map.count,
                "ui_flushes",
                self.flushes,
                "pixel_bytes",
                self.pixel_bytes,
                "ui_draw_us",
                self.ui_draw_us,
                "flush_us",
                self.flush_us,
                "max_flush_us",
                self.max_flush_us,
                "map_loads",
                self.map.loads,
                "map_read_us",
                self.map.read_us,
                "max_map_read_us",
                self.map.max_read_us,
                "map_draw_us",
                self.map.draw_us,
                "max_fix_us",
                self.max_fix_us,
                "max_loop_lag_us",
                self.max_loop_lag_us,
                "map_deliveries",
                self.deliveries,
                "hidden_deliveries",
                self.hidden_deliveries,
                "max_delivery_us",
                self.max_delivery_us,
                "delivery_misses",
                self.delivery_misses,
                "replay_late",
                self.replay_late,
                "coalesced",
                self.coalesced,
                "min_sampled_gc_free",
                self.low_free,
                "task_errors",
                self.errors,
                "ignored_taps",
                self.ignored_taps,
                "accepted_taps",
                self.tap_count,
                "tap_deliveries",
                self.tap_deliveries,
                "tap_coalesced",
                self.tap_coalesced,
                "tap_pending",
                self.tap_pending is not None,
                "max_tap_to_next_lcd_us",
                self.max_tap_us,
                "arrow_decodes",
                self.arrow_decodes,
                "arrow_decode_us",
                self.arrow_decode_us,
                "max_arrow_decode_us",
                self.max_arrow_decode_us,
                "arrow_blit_us",
                self.arrow_blit_us,
                "max_arrow_blit_us",
                self.max_arrow_blit_us,
                "arrow_cache_hits",
                arrow_cache.hits,
                "arrow_cache_misses",
                arrow_cache.misses,
            )
            for label, stats in profile_stats.items():
                print(
                    "DASH_WIDGET_SUMMARY",
                    label,
                    "calls",
                    stats[0],
                    "total_us",
                    stats[1],
                    "max_us",
                    stats[2],
                )
            if fast_transfer is not None:
                print(
                    "FAST_LCD_SUMMARY",
                    "chunk_writes",
                    fast_transfer.writes,
                    "pixel_bytes",
                    fast_transfer.bytes,
                    "scratch_bytes",
                    len(fast_transfer.buffer),
                )
            if self.hr_probe is not None:
                self.hr_probe.report()
            tasks("dashboard_after")
            memory("dashboard_after")
        finally:
            if self._optional_panel is not None:
                client = self._optional_panel.client
                client.stop()
                if client._task is not None:
                    try:
                        await asyncio.wait_for_ms(client._task, 5000)
                    except (asyncio.CancelledError, asyncio.TimeoutError):
                        pass
            for task in running:
                task.cancel()
            await asyncio.sleep_ms(0)
            file.close()
            if nav.streamer is not None:
                nav.streamer.rcb.close()
            if self.hr_probe is not None:
                self.hr_probe.restore()
            self.display._flush_region = original_region_transfer
            for widget, original in profile_restores:
                widget.render = original
            nav_info_module.ArrowSprites = original_arrow
            asyncio.get_event_loop().set_exception_handler(None)
            self.hud.render = original_render
            self.display.flush = original_flush


def run_dashboard():
    original_open = builtins.open
    import sys

    original_os = os
    references = []

    def read_only_open(path, mode="r", *args, **kwargs):
        if any(c in mode for c in "wax+"):
            raise OSError("Experimental dashboard forbids filesystem writes")
        return original_open(path, mode, *args, **kwargs)

    def deny(*args, **kwargs):
        raise OSError("Experimental dashboard forbids filesystem mutations")

    class ReadOnlyOS:
        def __getattr__(self, name):
            if name in ("remove", "unlink", "rename", "mkdir", "rmdir"):
                return deny
            return getattr(original_os, name)

    proxy = ReadOnlyOS()
    original_app = app_module.AppManager
    try:
        builtins.open = read_only_open
        # Native modules are immutable on this build. Redirect Python modules'
        # references instead, including modules imported by deployed startup.
        for module in list(sys.modules.values()):
            if getattr(module, "os", None) is original_os:
                references.append(module)
                module.os = proxy
        sys.modules["os"] = proxy
        app_module.AppManager = DashboardApp
        # Executes the deployed startup wiring, sensor and touch initialization.
        with original_open("main.py") as file:
            startup = file.read()
        exec(startup, {"__name__": "__main__"})
    finally:
        app_module.AppManager = original_app
        builtins.open = original_open
        sys.modules["os"] = original_os
        for module in references:
            module.os = original_os
        for module in list(sys.modules.values()):
            if getattr(module, "os", None) is proxy:
                module.os = original_os
    print("DASH_DONE: finite test ended; reset to resume normal firmware")


run_dashboard()
