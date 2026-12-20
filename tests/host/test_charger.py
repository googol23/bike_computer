import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "firmware/esp32/src"))
with patch.dict(sys.modules, {"machine": Mock()}):
    from bq25185 import BQ25185


class ChargerTests(unittest.TestCase):
    def setUp(self):
        self.charger = BQ25185(4, 5)

    def sample(self, pins, count):
        self.charger.pin_state = lambda: pins
        return list(filter(None, (self.charger.poll() for _ in range(count))))

    def test_disconnect_is_not_full_and_glitches_do_not_repeat_events(self):
        self.assertEqual(self.sample((1, 1), 6), [("idle_or_full", 1, 1)])
        self.assertIsNone(self.charger.is_full())
        self.assertEqual(self.sample((1, 0), 5), [])
        self.assertEqual(self.sample((1, 1), 50), [])
        self.assertEqual(self.sample((1, 0), 201), [("charging", 1, 0)])
        self.assertTrue(self.charger.is_charging())
        self.assertEqual(self.sample((1, 1), 6), [("idle_or_full", 1, 1)])
        self.assertFalse(self.charger.is_charging())

    def test_unstable_once_then_quiet_recovery(self):
        self.sample((1, 0), 6)
        changes = []
        for i in range(100):
            changes.extend(self.sample((1, 1 - i % 2), 1))
        self.assertEqual(changes, [("unstable", 1, 0)])
        self.assertEqual(self.sample((1, 0), 39), [])
        self.assertEqual(self.sample((1, 0), 1), [("charging", 1, 0)])

    def test_fault_and_unknown(self):
        self.assertEqual(self.sample((0, 1), 6), [("fault", 0, 1)])
        self.assertTrue(self.charger.has_fault())
        self.assertEqual(self.sample((0, 0), 6), [("unknown", 0, 0)])
        self.assertFalse(self.charger.has_fault())
