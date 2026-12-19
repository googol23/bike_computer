"""Host-side regression checks for the route projection memory paths."""

import importlib
import math
import sys
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ESP32 = (Path(__file__).resolve().parents[2] / "firmware/esp32/src")
sys.path.insert(0, str(ESP32))

# Avoid widgets/__init__ and its hardware imports when loading the widgets.
widgets = types.ModuleType("widgets")
widgets.__path__ = [str(ESP32 / "widgets")]
gpx = types.ModuleType("gpx")
gpx.__path__ = [str(ESP32 / "gpx")]
stream = types.ModuleType("gpx.streamer")
stream.__dict__["GPXStreamer"] = type("GPXStreamer", (), {})
events = types.ModuleType("events")
events.__dict__["EventType"] = type("EventType", (), {})
with patch.dict(
    sys.modules,
    {"widgets": widgets, "gpx": gpx, "gpx.streamer": stream, "events": events},
):
    preview_module = importlib.import_module("widgets.route_preview")
    ElevationWidget = importlib.import_module("widgets.elevation").ElevationWidget
    from gpx.utils import perpendicular_distance, rdp


class FakeCache:
    def __init__(self, points):
        self.points = points
        self.n = len(points)
        self.read_indices = []

    def get_point(self, index):
        self.read_indices.append(index)
        return self.points[index]


class FakeRoute:
    def __init__(self, profile, min_elv=0, max_elv=100, n=None):
        self.profile = profile
        self.rcb = SimpleNamespace(
            n=len(profile) if n is None else n, min_elv=min_elv, max_elv=max_elv
        )
        self.reads = 0

    def get_elevation_profile(self):
        self.reads += 1
        return self.profile


def old_preview_projection(widget, cache):
    min_lat, max_lat, min_lon, max_lon = widget._get_route_bounds()
    _, _, _, _, preview_x, preview_y, preview_w, preview_h = widget._get_layout()
    lat_range = max_lat - min_lat
    lon_range = max_lon - min_lon
    lon_factor = math.cos(math.radians((min_lat + max_lat) * 0.5))
    if lon_factor < 0.01:
        lon_factor = 0.01
    corrected_lon_range = lon_range * lon_factor
    if lat_range <= 0:
        lat_range = 1e-9
    if corrected_lon_range <= 0:
        corrected_lon_range = 1e-9
    scale = min(
        (preview_w - 1) / corrected_lon_range,
        (preview_h - 1) / lat_range,
    )
    route_w = corrected_lon_range * scale
    route_h = lat_range * scale
    offset_x = preview_x + (preview_w - route_w) * 0.5
    offset_y = preview_y + (preview_h - route_h) * 0.5
    return [
        (
            offset_x + (lon_i / 1e7 - min_lon) * lon_factor * scale,
            offset_y + (max_lat - lat_i / 1e7) * scale,
            elevation,
        )
        for lat_i, lon_i, elevation in cache.points
    ]


def old_elevation_projection(widget, route):
    if route.rcb.n == 0 or not route.profile:
        return []
    distance = route.profile[-1][0]
    min_elv, max_elv = route.rcb.min_elv, route.rcb.max_elv
    screen_points = []
    for distance_m, elevation_m in route.profile:
        x = (
            distance_m / distance * (widget.w - 2 * widget.padding) + widget.offset_x
            if distance
            else 0
        )
        y = (
            (max_elv - elevation_m)
            / (max_elv - min_elv)
            * (widget.h - 2 * widget.padding)
            + widget.offset_y
            if max_elv - min_elv
            else widget.h // 2
        )
        screen_points.append((int(x), int(y)))
    filtered = [screen_points[0]]
    for x, y in screen_points[1:]:
        px, py = filtered[-1]
        if abs(x - px) >= 3 or abs(y - py) >= 3:
            filtered.append((x, y))
    return filtered


def pixels(points):
    return [(int(round(x)), int(round(y))) for x, y, _ in points]


def distance_to_polyline(point, polyline):
    if len(polyline) == 1:
        return math.dist(point, polyline[0])
    return min(
        perpendicular_distance(*point, *start, *end)
        for start, end in zip(polyline, polyline[1:])
    )


def directed_polyline_distance(source, target):
    if len(source) == 1:
        return distance_to_polyline(source[0], target)
    worst = 0
    for start, end in zip(source, source[1:]):
        steps = max(abs(end[0] - start[0]), abs(end[1] - start[1])) * 2
        for step in range(steps + 1):
            point = (
                (
                    start[0] + (end[0] - start[0]) * step / steps,
                    start[1] + (end[1] - start[1]) * step / steps,
                )
                if steps
                else start
            )
            worst = max(worst, distance_to_polyline(point, target))
    return worst


class MemoryPathTests(unittest.TestCase):
    def preview(self, points, bounds=None, size=(160, 140)):
        widget = preview_module.RoutePreviewWidget("preview", 0, 0, *size)
        widget.route_info = bounds or {
            "min_lat": 0,
            "max_lat": 0.01,
            "min_lon": 0,
            "max_lon": 0.01,
        }
        cache = FakeCache(points)
        full = old_preview_projection(widget, cache)
        with patch.object(preview_module, "rdp", wraps=rdp) as simplify:
            widget._build_preview_from_cache(cache)
        self.assertEqual(cache.read_indices, list(range(cache.n)))
        if not full:
            return widget, [], full
        self.assertEqual(simplify.call_count, 1)
        reduced = simplify.call_args.args[0]
        self.assertEqual(reduced[0], full[0])
        self.assertEqual(reduced[-1], full[-1])
        self.assertEqual(widget.preview_points[0], pixels(full[:1])[0])
        self.assertEqual(widget.preview_points[-1], pixels(full[-1:])[0])
        old_result = pixels(rdp(full, epsilon=widget.SIMPLIFY_EPSILON_PX))
        self.last_preview_deviation = max(
            directed_polyline_distance(widget.preview_points, old_result),
            directed_polyline_distance(old_result, widget.preview_points),
        )
        self.assertLessEqual(self.last_preview_deviation, 1.0)
        return widget, reduced, full

    def test_preview_collapses_dense_runs_but_keeps_turns_and_endpoints(self):
        # Visit the same pixel again after a turn: only consecutive duplicates may go.
        corners = [
            (0, 0),
            (0, 70000),
            (70000, 70000),
            (70000, 0),
            (0, 0),
            (100000, 100000),
        ]
        points = [
            (lat + jitter, lon + jitter, index)
            for index, (lat, lon) in enumerate(corners)
            for jitter in range(20)
        ]
        for size in ((160, 140), (148, 317)):
            with self.subTest(size=size):
                widget, reduced, full = self.preview(points, size=size)
                self.assertEqual(len(full), 120)
                self.assertLessEqual(len(reduced), 30)
                first_pixel = pixels(full[:1])[0]
                visits = [
                    i for i, pixel in enumerate(pixels(reduced)) if pixel == first_pixel
                ]
                self.assertGreaterEqual(len(visits), 2)
                self.assertTrue(
                    any(
                        pixel != first_pixel
                        for pixel in pixels(reduced)[visits[0] : visits[-1]]
                    )
                )
                self.assertGreaterEqual(len(widget.preview_points), 5)

    def test_all_repo_gpx_previews_match_old_shape(self):
        paths = sorted((ESP32.parents[2] / "routes/samples").glob("*.gpx"))
        self.assertGreaterEqual(len(paths), 1)
        for path in paths:
            with self.subTest(route=path.name):
                points = []
                for trackpoint in ET.parse(path).findall(".//{*}trkpt"):
                    points.append(
                        (
                            int(round(float(trackpoint.attrib["lat"]) * 1e7)),
                            int(round(float(trackpoint.attrib["lon"]) * 1e7)),
                            0,
                        )
                    )
                self.assertTrue(points)
                lats = [point[0] for point in points]
                lons = [point[1] for point in points]
                bounds = {
                    "min_lat": min(lats) / 1e7,
                    "max_lat": max(lats) / 1e7,
                    "min_lon": min(lons) / 1e7,
                    "max_lon": max(lons) / 1e7,
                }
                for size in ((160, 140), (148, 317)):
                    with self.subTest(size=size):
                        _, reduced, full = self.preview(points, bounds, size=size)
                        print(
                            path.name,
                            size,
                            "RDP input:",
                            len(full),
                            "->",
                            len(reduced),
                            "max deviation:",
                            round(self.last_preview_deviation, 3),
                            "px",
                        )
                        self.assertLessEqual(len(reduced), len(full))
                        if path.name in (
                            "Darmstadt_to_Heidelberg.gpx",
                            "Darmstadt_to_Oppenheim.gpx",
                        ):
                            self.assertLess(len(reduced), len(full) * 0.85)

    def test_preview_short_and_degenerate_routes_keep_last_cache_point(self):
        for points in (
            [(0, 0, 1)],
            [(0, 0, 1), (1, 1, 2)],
            [(0, 0, 1)] * 40,
            [(0, 0, 1)] * 39 + [(1, 1, 2)],
        ):
            with self.subTest(count=len(points), last=points[-1]):
                widget, reduced, full = self.preview(points)
                self.assertLessEqual(len(reduced), min(len(points), 4))
                self.assertEqual(widget.preview_points[-1], pixels(full[-1:])[0])
        flat_bounds = {"min_lat": 0, "max_lat": 0, "min_lon": 0, "max_lon": 0}
        widget, reduced, full = self.preview([(0, 0, 1)] * 12, flat_bounds)
        self.assertLessEqual(len(reduced), 4)
        self.assertEqual(widget.preview_points[0], widget.preview_points[-1])

    def test_elevation_skips_redraw_when_marker_pixel_unchanged(self):
        route = FakeRoute([(0, 0), (20, 50), (40, 100)])
        route.closest_segment_endpoint = lambda lat, lon: (0 if lat < 1 else 2, 0, 0, 0)
        widget = ElevationWidget("elevation", 0, 0, 100, 60)
        widget.set_streamer(route)

        class Display:
            def fill_rect(self, *args):
                pass

            def line(self, *args):
                pass

            def triangle_down(self, *args):
                pass

        widget.update((0, 0))
        widget.render(Display())
        self.assertFalse(widget.dirty)
        widget.update((0.5, 1))
        self.assertFalse(widget.dirty)
        widget.update((2, 1))
        self.assertTrue(widget.dirty)
        widget.render(Display())
        widget.project_to_screen()
        widget.update((2, 1))
        self.assertTrue(widget.dirty)

    def test_elevation_matches_previous_filter_for_edges_and_turnbacks(self):
        profiles = [
            ([], 0, 100, 0),
            ([(0, 50)], 0, 100, None),
            ([(0, 50), (0, 50)], 50, 50, None),
            ([(0, 50), (10, 50), (20, 50)], 50, 50, None),
            (
                [
                    (0, 0),
                    (0.5, 1),
                    (1, 2),
                    (1.5, 2),
                    (3, 4),
                    (2, 5),
                    (1, 6),
                    (1.5, 6),
                    (20, 100),
                ],
                0,
                100,
                None,
            ),
            ([(0, 0), (1, 50), (1, 0), (2, 50), (1, 0), (20, 0)], 0, 100, None),
            ([], 0, 100, 2),
        ]
        widget = ElevationWidget("elevation", 0, 0, 100, 60)
        for profile, low, high, count in profiles:
            with self.subTest(profile=profile):
                route = FakeRoute(profile, low, high, count)
                widget.set_streamer(route)
                self.assertEqual(
                    widget.screen_points, old_elevation_projection(widget, route)
                )
                self.assertEqual(widget.distance, profile[-1][0] if profile else 0)
                self.assertEqual(route.reads, 0 if route.rcb.n == 0 else 1)
                self.assertEqual(
                    widget.project_to_screen(), old_elevation_projection(widget, route)
                )


if __name__ == "__main__":
    unittest.main()
