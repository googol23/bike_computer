"""Minimal buffered GPX route recorder."""

import math
import os

from .utils import EARTH_RADIUS, distance_2d_m, perpendicular_distance


class RouteRecorder:
    READY = 0
    RECORDING = 1
    PAUSED = 2
    STOPPED = 3
    SAVED = 4
    ERROR = 5

    def __init__(self, path, buffer_size=20, duplicate_m=2, tolerance_m=3):
        if buffer_size < 4 or buffer_size % 2:
            raise ValueError("buffer_size must be even and >= 4")

        self.path = path
        self.temp_path = path + ".part"
        self.buffer_size = buffer_size
        self.duplicate_m = duplicate_m
        self.tolerance_m = tolerance_m
        self.buffer = []
        self.last_point = None
        self.closed = False
        self.has_points = False

        self.file = None

        self.state = self.READY

    def _open_file(self):
        self.file = open(self.temp_path, "w")
        self.file.write(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<gpx version="1.1" creator="bike_computer" '
            'xmlns="http://www.topografix.com/GPX/1/1">\n'
            "<trk><trkseg>\n"
        )

    def start(self):
        if self.state not in (self.READY, self.SAVED) and not (
            self.state == self.STOPPED and not self.has_points
        ):
            return False

        self.buffer = []
        self.last_point = None
        self.closed = False
        self.has_points = False

        try:
            self._open_file()
        except OSError:
            if self.file is not None:
                self._write_failed()
            raise

        self.state = self.RECORDING
        return True

    def pause(self):
        if self.state != self.RECORDING:
            return False

        self.state = self.PAUSED
        return True

    def resume(self):
        if self.state != self.PAUSED:
            return False

        self.state = self.RECORDING
        return True

    def stop(self):
        if self.state not in (self.RECORDING, self.PAUSED):
            return False

        try:
            self._write(self.buffer[i] for i in self._simplify_indexes(self.buffer))
            self.file.write("</trkseg></trk>\n</gpx>\n")
            self.file.close()
        except OSError:
            self._write_failed()
            raise
        self.buffer = []
        self.file = None

        self.state = self.STOPPED
        return True

    def save(self):
        if self.state != self.STOPPED or not self.has_points:
            return False

        # Never delete a previous ride before the filesystem accepts the rename.
        os.rename(self.temp_path, self.path)

        self.state = self.SAVED
        self.closed = True

        return True

    def add_point(self, fix):
        """Add the fixed dictionary returned by GNSSModule.poll()."""
        if self.state != self.RECORDING:
            return False

        try:
            if fix["fix"] < 2:
                return False
            point = (float(fix["lat"]), float(fix["lon"]), float(fix["alt"]))
        except (KeyError, TypeError, ValueError):
            print("[DEBUG] Invalid fix")
            return False

        lat, lon, _ = point
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return False

        previous = self.buffer[-1] if self.buffer else self.last_point
        if previous and self._distance(previous, point) < self.duplicate_m:
            return False

        self.buffer.append(point)
        self.has_points = True
        if len(self.buffer) >= self.buffer_size:
            try:
                self._flush_half()
            except OSError:
                self._write_failed()
                raise

        return True

    def close(self):
        if self.state == self.SAVED:
            return

        if self.state in (self.RECORDING, self.PAUSED):
            self.stop()

        if self.state == self.STOPPED:
            self.save()

    def _write_failed(self):
        self.state = self.ERROR
        try:
            self.file.close()
        except OSError:
            pass
        self.file = None

    def _flush_half(self):
        half = self.buffer_size // 2
        kept = self._simplify_indexes(self.buffer)
        self._write(self.buffer[i] for i in kept if i < half)

        self.buffer = self.buffer[half:]
        self.file.flush()

    def _write(self, points):
        for lat, lon, alt in points:
            point = (lat, lon, alt)
            if (
                self.last_point
                and self._distance(self.last_point, point) < self.duplicate_m
            ):
                continue

            self.file.write(
                '<trkpt lat="%.7f" lon="%.7f"><ele>%.2f</ele></trkpt>\n' % point
            )
            self.last_point = point

    def _simplify_indexes(self, points):
        if len(points) < 3:
            return list(range(len(points)))

        xy = self._to_metres(points)
        keep = [False] * len(points)
        keep[0] = keep[-1] = True
        stack = [(0, len(points) - 1)]

        while stack:
            start, end = stack.pop()
            x1, y1 = xy[start]
            x2, y2 = xy[end]
            farthest = -1
            max_distance = self.tolerance_m

            for i in range(start + 1, end):
                distance = perpendicular_distance(xy[i][0], xy[i][1], x1, y1, x2, y2)
                if distance > max_distance:
                    max_distance = distance
                    farthest = i

            if farthest >= 0:
                keep[farthest] = True
                stack.append((start, farthest))
                stack.append((farthest, end))

        return [i for i, value in enumerate(keep) if value]

    @staticmethod
    def _distance(a, b):
        return distance_2d_m(a[0], a[1], b[0], b[1])

    @staticmethod
    def _to_metres(points):
        lat0 = math.radians(points[0][0])
        lon0 = points[0][1]
        origin_lat = points[0][0]
        cos_lat = math.cos(lat0)

        return [
            (
                math.radians(lon - lon0) * cos_lat * EARTH_RADIUS,
                math.radians(lat - origin_lat) * EARTH_RADIUS,
            )
            for lat, lon, _ in points
        ]
