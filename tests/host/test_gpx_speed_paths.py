"""Host-only regression tests for GPXStreamer read and profile-cache paths."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str((Path(__file__).resolve().parents[2] / "firmware/esp32/src")))

from gpx.streamer import GPXStreamer
from gpx.utils import distance_2d_m


class MemoryRouteCache:
    def __init__(self, points):
        self.points = points
        self.n = len(points)
        self.reads = []
        self.window = (0, self.n)

    def get_point(self, index):
        self.reads.append(index)
        return self.points[index]

    def get_next_d_km(self, lat, lon, d):
        start, end = self.window
        return (
            [
                (x / 1e7, y / 1e7, elevation)
                for x, y, elevation in self.points[start:end]
            ],
            end,
        )


def make_streamer(points):
    # Bypass __init__ to avoid any on-device route-cache file access.
    streamer = object.__new__(GPXStreamer)
    streamer.rcb = MemoryRouteCache(points)
    streamer.gpx_pts = []
    streamer.elevation_profile = []
    streamer.is_cache_valid = False
    streamer._elevation_profile_full_route = None
    return streamer


def reference_closest(points, lat, lon):
    """Original two-reads-per-segment algorithm, independent of the cache stub."""
    best_dist2 = 1e30
    best_idx = -1
    lat_i, lon_i = lat * 1e7, lon * 1e7
    for i in range(len(points) - 1):
        ax, ay, _ = points[i]
        bx, by, _ = points[i + 1]
        abx, aby = bx - ax, by - ay
        apx, apy = lat_i - ax, lon_i - ay
        ab_len2 = abx * abx + aby * aby
        if ab_len2 == 0:
            continue
        t = (apx * abx + apy * aby) / ab_len2
        if t < 0:
            t = 0
        elif t > 1:
            t = 1
        dx = lat_i - (ax + t * abx)
        dy = lon_i - (ay + t * aby)
        dist2 = dx * dx + dy * dy
        if dist2 < best_dist2:
            best_dist2 = dist2
            best_idx = i + 1
    if best_idx < 0:
        return None
    end_lat, end_lon, _ = points[best_idx]
    return best_idx, end_lat, end_lon, best_dist2


class ClosestSegmentTests(unittest.TestCase):
    def test_reference_results_and_rolling_reads(self):
        routes = [
            [],
            [(0, 0, 10)],
            [(0, 0, 10), (0, 0, 20), (0, 0, 30)],
            [(0, 0, 10), (0, 0, 20), (100, 0, 30), (100, 100, 40)],
            [(0, 0, 10), (100, 0, 20), (200, 0, 30), (300, 0, 40)],
            [(0, 0, 10), (100, 0, 20), (0, 0, 30), (0, 100, 40)],
        ]
        queries = [
            (0, 0),
            (50 / 1e7, 0),
            (0, 50 / 1e7),
            (500 / 1e7, 0),
            (-100 / 1e7, -50 / 1e7),
        ]
        for points in routes:
            for lat, lon in queries:
                with self.subTest(points=points, lat=lat, lon=lon):
                    streamer = make_streamer(points)
                    expected = reference_closest(points, lat, lon)
                    self.assertEqual(
                        streamer.closest_segment_endpoint(lat, lon), expected
                    )
                    scan_reads = list(range(len(points))) if len(points) > 1 else []
                    expected_reads = scan_reads + ([expected[0]] if expected else [])
                    self.assertEqual(streamer.rcb.reads, expected_reads)

    def test_point_read_failure_is_not_suppressed(self):
        streamer = make_streamer([(0, 0, 0), (10, 0, 1), (20, 0, 2)])

        def fail_on_second(index):
            if index == 1:
                raise OSError("point unavailable")
            return streamer.rcb.points[index]

        streamer.rcb.get_point = fail_on_second
        with self.assertRaisesRegex(OSError, "point unavailable"):
            streamer.closest_segment_endpoint(0, 0)

    def test_final_endpoint_read_failure_is_not_suppressed(self):
        streamer = make_streamer([(0, 0, 0), (10, 0, 1)])
        original_get_point = streamer.rcb.get_point

        def fail_on_repeat(index):
            if streamer.rcb.reads == [0, 1]:
                raise OSError("endpoint unavailable")
            return original_get_point(index)

        streamer.rcb.get_point = fail_on_repeat
        with self.assertRaisesRegex(OSError, "endpoint unavailable"):
            streamer.closest_segment_endpoint(0, 0)


class ElevationProfileTests(unittest.TestCase):
    def setUp(self):
        self.points = [
            (0, 0, 10),
            (10000, 0, 20),
            (10000, 10000, 30),
            (20000, 10000, 40),
        ]
        self.streamer = make_streamer(self.points)
        self.streamer.rcb.window = (0, 2)

    def test_full_profile_survives_window_changes(self):
        first = self.streamer.get_elevation_profile(full_route=True)
        distance = 0
        expected = [(0, self.points[0][2])]
        for previous, current in zip(self.points, self.points[1:]):
            distance += distance_2d_m(
                previous[0] / 1e7,
                previous[1] / 1e7,
                current[0] / 1e7,
                current[1] / 1e7,
            )
            expected.append((distance, current[2]))
        self.assertEqual(first, expected)
        reads = self.streamer.rcb.reads[:]
        self.assertEqual(reads, list(range(len(self.points))))
        self.streamer.get_next_d_km(0, 0, 1)
        self.streamer.rcb.window = (2, 4)
        self.streamer.get_next_d_km(None, None, 1)
        # The fallback location reads point 0; computing the profile again must not.
        self.assertEqual(self.streamer.rcb.reads, reads + [0])
        self.assertTrue(self.streamer.is_cache_valid)
        self.assertIs(self.streamer.get_elevation_profile(), first)
        self.assertEqual(first, expected)
        self.assertEqual(self.streamer.rcb.reads, reads + [0])

    def test_partial_profile_invalidates_and_modes_switch(self):
        self.streamer.get_next_d_km(0, 0, 1)
        partial = self.streamer.get_elevation_profile(full_route=False)
        first_distance = distance_2d_m(0, 0, 10000 / 1e7, 0)
        self.assertEqual(partial, [(0, 10), (first_distance, 20)])
        self.assertIs(self.streamer.get_elevation_profile(full_route=False), partial)
        self.assertEqual(self.streamer.rcb.reads, [])

        self.streamer.rcb.window = (2, 4)
        self.streamer.get_next_d_km(0, 0, 1)
        self.assertFalse(self.streamer.is_cache_valid)
        self.assertEqual(
            self.streamer.get_elevation_profile(full_route=False),
            [(0, 30), (first_distance, 40)],
        )
        self.assertEqual(self.streamer.rcb.reads, [])

        full = self.streamer.get_elevation_profile(full_route=True)
        self.assertEqual([elevation for _, elevation in full], [10, 20, 30, 40])
        full_snapshot = full[:]
        reads = self.streamer.rcb.reads[:]
        self.streamer.rcb.window = (1, 3)
        self.streamer.get_next_d_km(0, 0, 1)
        self.assertIs(self.streamer.get_elevation_profile(full_route=True), full)
        self.assertEqual(full, full_snapshot)
        self.assertEqual(self.streamer.rcb.reads, reads)

        middle = self.streamer.get_elevation_profile(full_route=False)
        self.assertEqual([elevation for _, elevation in middle], [20, 30])
        self.assertEqual(middle[0][0], 0)
        self.assertEqual(self.streamer.rcb.reads, reads)
        self.assertEqual(
            self.streamer.get_elevation_profile(full_route=True), full_snapshot
        )
        self.assertGreater(len(self.streamer.rcb.reads), len(reads))


if __name__ == "__main__":
    unittest.main()
