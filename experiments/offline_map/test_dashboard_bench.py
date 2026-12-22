"""Host checks for the temporary, read-only dashboard harness."""

import argparse
import ast
import tempfile
import types
import unittest
from pathlib import Path

import pack
import sim
from PIL import Image
from run_dashboard_bench import build_source

ROOT = Path(__file__).parent


def nested_node(parent, name):
    return next(node for node in parent.body if getattr(node, "name", None) == name)


def load_node(node, namespace):
    exec(
        compile(ast.Module(body=[node], type_ignores=[]), "<harness-test>", "exec"),
        namespace,
    )


class DashboardTests(unittest.TestCase):
    def test_write_guard(self):
        tree = ast.parse((ROOT / "device_dashboard.py").read_text())
        run = nested_node(tree, "run_dashboard")
        namespace = {"original_open": lambda *args, **kwargs: (args, kwargs)}
        load_node(nested_node(run, "read_only_open"), namespace)
        guarded = namespace["read_only_open"]
        self.assertEqual(
            guarded("/routes/ride.gpx", "rb")[0], ("/routes/ride.gpx", "rb")
        )
        for mode in ("w", "wb", "a", "x", "r+", "w+b"):
            with self.subTest(mode=mode), self.assertRaises(OSError):
                guarded("/routes/ride.gpx", mode)
        load_node(nested_node(run, "deny"), namespace)
        namespace["original_os"] = types.SimpleNamespace(stat=lambda path: path)
        load_node(nested_node(run, "ReadOnlyOS"), namespace)
        proxy = namespace["ReadOnlyOS"]()
        self.assertEqual(proxy.stat("/routes"), "/routes")
        for name in ("remove", "unlink", "rename", "mkdir", "rmdir"):
            with self.subTest(name=name), self.assertRaises(OSError):
                getattr(proxy, name)("/routes/ride.gpx")

    def test_panel_reopen_forces_full_map(self):
        tree = ast.parse((ROOT / "device_dashboard.py").read_text())
        cls = nested_node(tree, "DashboardMap")
        namespace = {}
        load_node(nested_node(cls, "_mark_all_dirty"), namespace)
        widget = types.SimpleNamespace(dirty=False, force=False)
        namespace["_mark_all_dirty"](widget)
        self.assertTrue(widget.force)
        self.assertTrue(widget.dirty)

    def test_packed_reload_does_not_rebuild_trace_geometry(self):
        tree = ast.parse((ROOT / "device_dashboard.py").read_text())
        namespace = {}
        load_node(nested_node(tree, "reload_packed_map"), namespace)
        updates = []
        nav = types.SimpleNamespace(
            streamer=object(),
            last_lat=49.9,
            last_lon=8.65,
            route_widget=types.SimpleNamespace(update=updates.append, dirty=False),
            dirty=False,
            _map_anchor=None,
        )
        namespace["reload_packed_map"](nav)
        self.assertEqual(updates, [(49.9, 8.65)])
        self.assertEqual(nav._map_anchor, (49.9, 8.65))
        self.assertTrue(nav.dirty)
        self.assertTrue(nav.route_widget.dirty)
        nav.streamer = None
        namespace["reload_packed_map"](nav)
        self.assertEqual(len(updates), 1)

    def test_replay_alignment_and_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gpx = root / "test.gpx"
            points = [(49.9, 8.65), (49.89, 8.65)]
            gpx.write_text(
                "<gpx><trk><trkseg>"
                + "".join('<trkpt lat="%s" lon="%s"/>' % p for p in points)
                + "</trkseg></trk></gpx>"
            )
            tile = sim.rgb565(Image.new("RGB", (256, 256), "red"))
            for x, y in sim.needed([points], 16):
                path = sim.tilepath(root / "tiles", 16, x, y)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(tile)
            dest = root / "test.omap"
            pack.build(
                argparse.Namespace(
                    route=gpx,
                    tiles=root / "tiles",
                    output=dest,
                    zoom=16,
                    width=155,
                    speed=25,
                    period=200,
                    anchor=70,
                    distance=100,
                )
            )
            source, timeout = build_source(ROOT, dest, gpx)
            compile(source, "<dashboard-harness>", "exec")
            tree = ast.parse(source)
            constants = {}
            for node in tree.body[:3]:
                constants[node.targets[0].id] = ast.literal_eval(node.value)
            self.assertEqual(len(constants["REPLAY_POINTS"]), 73)
            self.assertAlmostEqual(timeout, 104.6)
            self.assertEqual(constants["REPLAY_POINTS"][0], points[0])
            self.assertTrue(ast.literal_eval(tree.body[3].value))
            scripted, _ = build_source(
                ROOT, dest, gpx, interactive=False, map_enabled=False, fast_arrows=True
            )
            compile(scripted, "<scripted-dashboard>", "exec")
            scripted_tree = ast.parse(scripted)
            self.assertFalse(ast.literal_eval(scripted_tree.body[3].value))
            self.assertFalse(ast.literal_eval(scripted_tree.body[4].value))
            self.assertTrue(ast.literal_eval(scripted_tree.body[5].value))
            prepared, _ = build_source(ROOT, dest, gpx, prepare_ble=True, fast_lcd=True)
            prepared_tree = ast.parse(prepared)
            self.assertTrue(ast.literal_eval(prepared_tree.body[7].value))
            self.assertTrue(ast.literal_eval(prepared_tree.body[8].value))
            with self.assertRaisesRegex(ValueError, "360-sample"):
                build_source(ROOT, dest, gpx, hr_test=True)
            with self.assertRaisesRegex(ValueError, "Input lock"):
                build_source(ROOT, dest, gpx, lock_input=True)
            advanced, _ = build_source(
                ROOT,
                dest,
                gpx,
                fast_arrows=True,
                native_rle=True,
                prepare_ui=True,
                idle_gc=True,
                packed_nav=True,
                coalesce_ui=True,
            )
            compile(advanced, "<advanced-dashboard>", "exec")
            flags = {
                node.targets[0].id: ast.literal_eval(node.value)
                for node in ast.parse(advanced).body[:15]
            }
            for name in (
                "NATIVE_RLE",
                "PREPARE_UI",
                "IDLE_GC",
                "PACKED_NAV",
                "COALESCE_UI",
            ):
                self.assertTrue(flags[name])
            for options, message in (
                ({"native_rle": True}, "Native RLE"),
                ({"idle_gc": True}, "Idle GC"),
                ({"packed_nav": True, "map_enabled": False}, "Packed navigation"),
                ({"coalesce_ui": True}, "UI coalescing"),
            ):
                with self.assertRaisesRegex(ValueError, message):
                    build_source(ROOT, dest, gpx, **options)
            # Wrong route must not be used with a superficially valid map pack.
            gpx.write_text(gpx.read_text().replace("8.65", "8.66"))
            # Translating the whole route can preserve relative map samples;
            # alter its direction instead to test the alignment rejection.
            gpx.write_text(gpx.read_text().replace("49.89", "49.91"))
            with self.assertRaisesRegex(ValueError, "not aligned"):
                build_source(ROOT, dest, gpx)
            dest.write_bytes(dest.read_bytes()[:-1])
            with self.assertRaisesRegex(ValueError, "Truncated"):
                build_source(ROOT, dest, gpx)


if __name__ == "__main__":
    unittest.main()
