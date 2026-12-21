"""Experimental synchronous BLE/display phase profiling and scripted HR inputs."""

import sys
import time


class HRProbe:
    def __init__(self, replay, display, clock=time):
        self.replay, self.display, self.clock = replay, display, clock
        self.stats = {}
        self.restores = []
        self.pending_action = None
        self.last_phase = None
        self.ble_proxy = None

    def measure(self, label, function, *args, **kwargs):
        started = self.clock.ticks_us()
        try:
            return function(*args, **kwargs)
        finally:
            duration = self.clock.ticks_diff(self.clock.ticks_us(), started)
            row = self.stats.get(label)
            if row is None:
                row = [0, 0, 0]
                self.stats[label] = row
            row[0] += 1
            row[1] += duration
            row[2] = max(row[2], duration)
            if duration >= 20000:
                self.last_phase = (label, duration)
                print(
                    "HR_PHASE",
                    label,
                    "sample",
                    self.replay.index,
                    "started_us",
                    started,
                    "duration_us",
                    duration,
                )

    def patch(self, owner, name, replacement):
        self.restores.append((owner, name, getattr(owner, name)))
        setattr(owner, name, replacement)

    def install(self, cache_ble=False):
        import ble_hr_client

        original_load = ble_hr_client._load_ble
        probe = self
        proxied_ble = []
        cached = []

        class TimedBLE:
            def __init__(self, ble):
                self.ble = ble

            def __getattr__(self, name):
                original = getattr(self.ble, name)
                if name not in ("active", "gap_scan", "gap_connect", "gap_disconnect"):
                    return original

                def measured(*args, **kwargs):
                    label = "BLE." + name
                    if name == "active":
                        label += (
                            ".query" if not args else (".on" if args[0] else ".off")
                        )
                    return probe.measure(label, original, *args, **kwargs)

                return measured

        def load():
            if cache_ble and cached:
                return probe.measure("ble_cached_load", lambda: cached[0])
            result = probe.measure("ble_module_load", original_load)
            ble = result[3]
            if not proxied_ble:
                proxy = TimedBLE(ble)
                for name, module in list(sys.modules.items()):
                    if (
                        name.startswith("aioble")
                        and getattr(module, "ble", None) is ble
                    ):
                        probe.patch(module, "ble", proxy)
                proxied_ble.append(proxy)
                self.ble_proxy = proxy
            result = result[:3] + (proxied_ble[0],) + result[4:]
            if cache_ble:
                cached.append(result)
            return result

        self.load = load
        self.patch(ble_hr_client, "_load_ble", load)
        original_region = self.display._flush_region
        original_pixels = self.display._write_pixels
        original_prepare = self.display._prepare_spi

        def region(*args):
            return probe.measure("LCD.region", original_region, *args)

        def pixels(start, end):
            return probe.measure("LCD.pixels", original_pixels, start, end)

        def prepare():
            return probe.measure("LCD.prepare_spi", original_prepare)

        self.patch(self.display, "_flush_region", region)
        self.patch(self.display, "_write_pixels", pixels)
        self.patch(self.display, "_prepare_spi", prepare)

    def preload(self):
        started = self.clock.ticks_us()
        try:
            result = self.load()
            self.prepare_security()
        except (ImportError, AttributeError) as error:
            print("HR_PREPARE_UNAVAILABLE", error)
        else:
            print(
                "HR_PREPARE",
                "duration_us",
                self.clock.ticks_diff(self.clock.ticks_us(), started),
                "ble_active",
                result[3].active(),
            )

    def prepare_security(self):
        def load_module():
            from aioble import core, security

            return core, security

        try:
            core, security = self.measure("ble_security_module_load", load_module)
        except (ImportError, AttributeError):
            # Keep aioble's existing optional-module fallback if unavailable.
            return
        saved_state_loader = security.load_secrets
        original_ensure = core.ensure_active
        probe = self

        def activate():
            if not core.ble.active():
                try:
                    probe.measure("ble_saved_state_read", saved_state_loader)
                except Exception:
                    pass
                core.ble.active(True)

        def prepared_ensure():
            return probe.measure("BLE.prepared_ensure_active", activate)

        for name, module in list(sys.modules.items()):
            if (
                name.startswith("aioble")
                and getattr(module, "ensure_active", None) is original_ensure
            ):
                self.patch(module, "ensure_active", prepared_ensure)

    def drive(self, app, index):
        panel = app._optional_panel
        if panel is None:
            raise ValueError("HR panel unavailable")
        if not hasattr(self, "actions"):
            self.actions = {
                40: ("open", lambda: app._select_panel(panel.name)),
                64: ("picker", panel._open_picker),
                100: ("rescan", panel._open_picker),
                132: ("back", panel._leave_picker),
                160: ("dashboard", lambda: app._select_panel("NAVIGATION")),
                200: ("reopen", lambda: app._select_panel(panel.name)),
                224: ("picker_again", panel._open_picker),
                260: ("back_again", panel._leave_picker),
                300: ("dashboard_again", lambda: app._select_panel("NAVIGATION")),
            }
        if index in self.actions:
            label, action = self.actions[index]
            self.pending_action = (label, self.clock.ticks_us())
            print("HR_SCRIPT", label, "sample", index, "origin", "scripted")
            self.measure("action." + label, action)

    def after_flush(self, ended):
        if self.pending_action is not None:
            label, began = self.pending_action
            print(
                "HR_ACTION_TO_LCD",
                label,
                "duration_us",
                self.clock.ticks_diff(ended, began),
            )
            self.pending_action = None

    def report(self):
        for label, row in self.stats.items():
            print(
                "HR_PHASE_SUMMARY",
                label,
                "calls",
                row[0],
                "total_us",
                row[1],
                "max_us",
                row[2],
            )

    def restore(self):
        for owner, name, original in reversed(self.restores):
            setattr(owner, name, original)
        self.restores.clear()
        # Modules loaded after proxy installation can retain the timed alias.
        if self.ble_proxy is not None:
            for name, module in list(sys.modules.items()):
                if (
                    name.startswith("aioble")
                    and getattr(module, "ble", None) is self.ble_proxy
                ):
                    module.ble = self.ble_proxy.ble
            self.ble_proxy = None
