"""Host checks for dependency preparation and transparent phase instrumentation."""

import sys
import types
import unittest
from unittest.mock import patch

from hr_probe import HRProbe


class Clock:
    def __init__(self):
        self.now = 0

    def ticks_us(self):
        self.now += 100
        return self.now

    def ticks_diff(self, end, begin):
        return end - begin


class BLE:
    def __init__(self):
        self.enabled = False
        self.transitions = []

    def active(self, value=None):
        if value is not None:
            self.enabled = value
            self.transitions.append(value)
        return self.enabled


class HRTests(unittest.TestCase):
    def fixture(self, fail_first=False):
        calls = {"load": 0, "saved": 0}
        ble = BLE()
        core = types.ModuleType("aioble.core")
        core.ble = ble
        core.ensure_active = lambda: None
        original_ensure = core.ensure_active
        central = types.ModuleType("aioble.central")
        central.ble, central.ensure_active = ble, original_ensure
        security = types.ModuleType("aioble.security")

        def load_saved():
            calls["saved"] += 1

        security.load_secrets = load_saved
        package = types.ModuleType("aioble")
        package.core, package.security = core, security
        client = types.ModuleType("ble_hr_client")

        def load():
            calls["load"] += 1
            if fail_first and calls["load"] == 1:
                raise ImportError("fixture missing dependency")
            return central, "service", "measurement", ble, "timeout", (OSError,)

        client._load_ble = load
        display = types.SimpleNamespace(
            _flush_region=lambda *args: None,
            _write_pixels=lambda *args: None,
            _prepare_spi=lambda: None,
        )
        modules = {
            "aioble": package,
            "aioble.core": core,
            "aioble.central": central,
            "aioble.security": security,
            "ble_hr_client": client,
        }
        probe = HRProbe(types.SimpleNamespace(index=-1), display, Clock())
        return probe, modules, calls, ble, original_ensure, load

    def test_preparation_does_not_activate_radio_and_preserves_reload(self):
        probe, modules, calls, ble, original_ensure, original_load = self.fixture()
        with patch.dict(sys.modules, modules):
            probe.install(cache_ble=True)
            try:
                probe.preload()
                first = modules["ble_hr_client"]._load_ble()
                self.assertIs(modules["ble_hr_client"]._load_ble(), first)
                self.assertEqual(calls, {"load": 1, "saved": 0})
                self.assertFalse(ble.enabled)
                for module in (modules["aioble.core"], modules["aioble.central"]):
                    module.ensure_active()
                self.assertEqual(calls["saved"], 1)
                self.assertEqual(ble.transitions, [True])
                modules["aioble.core"].ble.active(False)
                modules["aioble.core"].ensure_active()
                self.assertEqual(calls["saved"], 2)
                self.assertEqual(ble.transitions, [True, False, True])
                late = types.ModuleType("aioble.late")
                late.ble = modules["aioble.core"].ble
                sys.modules["aioble.late"] = late
            finally:
                probe.restore()
            self.assertIs(late.ble, ble)
            self.assertIs(modules["aioble.core"].ble, ble)
            self.assertIs(modules["aioble.core"].ensure_active, original_ensure)
            self.assertIs(modules["ble_hr_client"]._load_ble, original_load)

    def test_failed_load_is_not_cached(self):
        probe, modules, calls, ble, original_ensure, original_load = self.fixture(True)
        with patch.dict(sys.modules, modules):
            probe.install(cache_ble=True)
            try:
                with self.assertRaises(ImportError):
                    modules["ble_hr_client"]._load_ble()
                first = modules["ble_hr_client"]._load_ble()
                self.assertIs(modules["ble_hr_client"]._load_ble(), first)
                self.assertEqual(calls["load"], 2)
            finally:
                probe.restore()

    def test_profiler_propagates_errors_and_reuses_stats(self):
        probe, *_ = self.fixture()
        self.assertEqual(probe.measure("phase", lambda: 7), 7)
        row = probe.stats["phase"]

        def failure():
            raise OSError("fixture error")

        with self.assertRaises(OSError):
            probe.measure("phase", failure)
        self.assertIs(probe.stats["phase"], row)
        self.assertEqual(row, [2, 200, 100])


if __name__ == "__main__":
    unittest.main()
