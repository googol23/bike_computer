"""Deployment planning and safety checks without serial hardware."""

import argparse
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
MODULE = importlib.util.spec_from_file_location("bike_deploy", ROOT / "tools/deploy/deploy.py")
deploy = importlib.util.module_from_spec(MODULE)
MODULE.loader.exec_module(deploy)


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        routes = self.root / "routes"
        routes.mkdir()
        for path in (self.root / "main.py", routes / "sample.gpx", routes / "Ride.gpx",
                     routes / "ride.gpx.part"):
            path.touch()
        self.spec = {"files": [["main.py", "/main.py"]], "groups": [],
                     "routes": "routes", "cache": "build/cache"}
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps(self.spec))
        for name, value in (("ROOT", self.root), ("MANIFEST", manifest),
                            ("STATE", self.root / "build/state.json")):
            stub = patch.object(deploy, name, value)
            stub.start()
            self.addCleanup(stub.stop)

    def args(self, **overrides):
        values = dict(dry_run=False, no_cache=False, device="test", force=False,
                      no_monitor=True)
        values.update(overrides)
        return argparse.Namespace(**values)

    def test_dry_run_never_runs_commands_or_creates_build_state(self):
        output = io.StringIO()
        with patch.object(deploy.subprocess, "run") as command, contextlib.redirect_stdout(output):
            deploy.run(self.args(dry_run=True))
        command.assert_not_called()
        self.assertFalse((self.root / "build").exists())
        text = output.getvalue()
        self.assertIn("/cache/routes/sample.nav", text)
        self.assertNotIn("ride.gpx", text.lower())
        self.assertLess(text.index("/routes/sample.gpx"), text.index("-> /main.py"))

    def test_rejects_protected_conflicting_and_missing_destinations(self):
        for source, dest, error in (
            ("main.py", "/routes/RIDE.gpx", "Protected"),
            ("main.py", "/routes/ride.gpx.part", "Protected"),
            ("main.py", "/routes", "Protected"),
            ("main.py", "/MAIN.py", "Conflicting"),
            ("main.py", "/main.py/child", "Conflicting"),
            ("main.py", "/routes/../main.py", "Invalid"),
            ("missing.py", "/missing.py", "Missing"),
        ):
            with self.subTest(dest=dest):
                spec = dict(self.spec, files=self.spec["files"] + [[source, dest]])
                with self.assertRaisesRegex(ValueError, error):
                    deploy.deployment_plan(self.root, spec)

    def test_failed_or_incomplete_cache_preparation_never_accesses_board(self):
        for failure in (subprocess.CalledProcessError(1, "prepare"), None):
            with patch.object(deploy.subprocess, "run", side_effect=failure) as command:
                with self.assertRaises((subprocess.CalledProcessError, FileNotFoundError)):
                    deploy.run(self.args())
            command.assert_called_once()
            self.assertIn("prepare_routes.py", command.call_args.args[0][2])

    def test_upload_state_skips_unchanged_files_and_preserves_destinations(self):
        with patch.object(deploy.subprocess, "run") as command:
            deploy.run(self.args(no_cache=True))
            calls = [call.args[0] for call in command.call_args_list]
            self.assertEqual([cmd[-1] for cmd in calls if "cp" in cmd],
                             [":/routes/sample.gpx", ":/main.py"])
            self.assertEqual(calls[-1][-1], "reset")
            command.reset_mock()
            deploy.run(self.args(no_cache=True))
            command.assert_called_once_with(["mpremote", "connect", "test", "reset"], check=True)


if __name__ == "__main__":
    unittest.main()
