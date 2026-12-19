import binascii
import hashlib
import os
import struct

from .utils import compute_file_hash, distance_2d_m

RTE_MAGIC = b"RTE2"
RTE_VERSION = 2

# Fields:
#   magic               4s
#   version             uint16
#   header_size         uint16
#   point_count         uint32
#
#   start_lat           int32, degrees * 1e7
#   start_lon           int32, degrees * 1e7
#   start_elevation     uint16, metres
#
#   end_lat             int32, degrees * 1e7
#   end_lon             int32, degrees * 1e7
#   end_elevation       uint16, metres
#
#   min_elevation       int16, metres
#   max_elevation       int16, metres
#
#   total_distance_m    uint32
#   total_ascent_m      uint32
#
#   min_lat             int32, degrees * 1e7
#   max_lat             int32, degrees * 1e7
#   min_lon             int32, degrees * 1e7
#   max_lon             int32, degrees * 1e7
RTE_HEADER_FMT = "<4sHHIiiHiiHhhIIiiii"
RTE_HEADER_SIZE = struct.calcsize(RTE_HEADER_FMT)
RTE_POINT_FMT = "<iiH"  # lat, lon, elev
RTE_POINT_SIZE = struct.calcsize(RTE_POINT_FMT)

# struct for fixed-size part of each nav record
NAV_RECORD_FMT = "<iifhH"
MAX_DESC_LEN = 0xFFFF  # must fit uint16
NAV_HEADER_FMT = "<I"
NAV_RECORD_HDR_SIZE = struct.calcsize(NAV_RECORD_FMT)
NAV_HEADER_SIZE = struct.calcsize(NAV_HEADER_FMT)

CACHE_PARSER_REVISION = 1
CACHE_META = {
    "version": RTE_VERSION,
    "rte_header": RTE_HEADER_FMT,
    "rte_point": RTE_POINT_FMT,
    "nav_record": NAV_RECORD_FMT,
}


def cache_signature():
    return (
        str(CACHE_META["version"])
        + "|"
        + CACHE_META["rte_header"]
        + "|"
        + CACHE_META["rte_point"]
        + "|"
        + CACHE_META["nav_record"]
        + "|"
        + str(CACHE_PARSER_REVISION)
    )


def route_cache_signature(gpx_path):
    return compute_file_hash(gpx_path) + "|" + cache_signature()


def route_cache_signature_steps(path):
    digest = hashlib.sha256()
    buffer = bytearray(4096)
    view = memoryview(buffer)
    with open(path, "rb") as source:
        while True:
            count = source.readinto(buffer)
            if not count:
                break
            digest.update(view[:count])
            yield
    return binascii.hexlify(digest.digest()).decode() + "|" + cache_signature()


def mkdirs(path):
    current = "/" if path.startswith("/") else ""
    for component in path.split("/"):
        if component:
            current += component
            try:
                os.stat(current)
            except OSError:
                os.mkdir(current)
            current += "/"


def _remove_if_present(path):
    try:
        os.remove(path)
    except OSError as exc:
        if exc.args[0] != 2:
            raise


def _tag_text(entry, tag):
    start = entry.find("<" + tag + ">")
    if start < 0:
        return ""
    start += len(tag) + 2
    end = entry.find("</" + tag + ">", start)
    return entry[start:end].strip() if end >= 0 else ""


class RouteCache:
    def __init__(self):
        self.lats = []  # int32
        self.lons = []  # int32
        self.elvs = []  # int16 (or int32 if needed)
        self.seg = []  # float OR int16 meters
        self.cum = []  # float OR int32 meters

        self.bin_file = None
        self.n = 0

    def _parse_attr(self, line, key):
        k = key + '="'
        i = line.find(k)
        if i < 0:
            return None
        i += len(k)
        j = line.find('"', i)
        if j < 0:
            return None
        return float(line[i:j])

    def _parse_ele(self, line):
        a = "<ele>"
        b = "</ele>"
        i = line.find(a)
        j = line.find(b)
        if i < 0 or j < 0:
            return None
        return float(line[i + len(a) : j])

    def load_route(self, gpx_file_path):
        self.gpx_file_path = gpx_file_path
        self.lats = []
        self.lons = []
        self.elvs = []
        self.seg = []
        self.cum = []

        total = 0.0
        prev_lat = None
        prev_lon = None

        f = open(gpx_file_path, "r")

        for line in f:
            if "<trkpt" not in line:
                continue

            lat = self._parse_attr(line, "lat")
            lon = self._parse_attr(line, "lon")
            ele = self._parse_ele(line)

            if lat is None or lon is None:
                continue

            lat_i = int(lat * 1e7)
            lon_i = int(lon * 1e7)

            self.lats.append(lat_i)
            self.lons.append(lon_i)
            self.elvs.append(int(ele) if ele is not None else 0)

            if prev_lat is None or prev_lon is None:
                self.seg.append(0)
                self.cum.append(0)
            else:
                d = distance_2d_m(prev_lat / 1e7, prev_lon / 1e7, lat, lon)

                d_i = int(d)

                self.seg.append(d_i)
                total += d_i
                self.cum.append(total)

            prev_lat = lat_i
            prev_lon = lon_i

        f.close()

    def find_closest_index(self, lat, lon):

        lat_f = lat * 1e7
        lon_f = lon * 1e7

        n = len(self.lats)
        best_i = 0
        best_d = 1e30

        step = max(1, n // 200)

        i = 0
        while i < n:
            d = distance_2d_m(lat, lon, self.lats[i] / 1e7, self.lons[i] / 1e7)

            if d < best_d:
                best_d = d
                best_i = i

            i += step

        # refine
        start = max(0, best_i - step)
        end = min(n - 1, best_i + step)

        i = start
        while i <= end:
            d = distance_2d_m(lat, lon, self.lats[i] / 1e7, self.lons[i] / 1e7)

            if d < best_d:
                best_d = d
                best_i = i

            i += 1

        return best_i

    def get_next_d_km(self, gnss_lat, gnss_lon, d_km):

        if not self.lats:
            return []

        start_i = self.find_closest_index(gnss_lat, gnss_lon)

        target = d_km * 1000
        acc = 0

        out = []

        i = start_i

        while i < len(self.lats):
            out.append((self.lats[i] / 1e7, self.lons[i] / 1e7, self.elvs[i]))

            if i > start_i:
                acc += self.seg[i]

                if acc >= target:
                    break

            i += 1

        return out, start_i

    def build_binary_cache(self, gpx_path, cache_dir="/cache/routes"):
        for _ in self.build_binary_cache_steps(gpx_path, cache_dir):
            pass

    def build_binary_cache_steps(
        self, gpx_path, cache_dir="/cache/routes", signature=None
    ):
        """Build the same cache on the host or in small cooperative device slices."""
        mkdirs(cache_dir)
        route_name = gpx_path.rsplit("/", 1)[-1][:-4]
        prefix = cache_dir.rstrip("/") + "/" + route_name
        suffixes = (".bin", ".nav", ".sha256")
        try:
            if signature is None:
                signature = yield from route_cache_signature_steps(gpx_path)
            with open(prefix + ".bin.part", "wb") as fout:
                yield from self._write_track_steps(gpx_path, fout)
            with open(prefix + ".nav.part", "wb") as fout:
                yield from self._write_nav_steps(gpx_path, fout)
            with open(prefix + ".sha256.part", "w") as fout:
                fout.write(signature)

            # Publish the signature last so incomplete pairs are never trusted.
            _remove_if_present(prefix + ".sha256")
            for suffix in suffixes:
                os.rename(prefix + suffix + ".part", prefix + suffix)
        finally:
            for suffix in suffixes:
                _remove_if_present(prefix + suffix + ".part")

    def _write_track_steps(self, gpx_path, fout):
        fout.write(bytes(RTE_HEADER_SIZE))
        count = 0
        total_distance = 0.0
        ascent = 0
        with open(gpx_path, "r") as fin:
            for line_index, line in enumerate(fin):
                if line_index and line_index % 48 == 0:
                    yield
                if "<trkpt" not in line:
                    continue
                lat = self._parse_attr(line, "lat")
                lon = self._parse_attr(line, "lon")
                ele = self._parse_ele(line)
                if (
                    lat is None
                    or lon is None
                    or not (-90 <= lat <= 90 and -180 <= lon <= 180)
                ):
                    continue
                lat_i, lon_i = int(lat * 1e7), int(lon * 1e7)
                ele_i = max(0, min(32767, int(ele))) if ele is not None else 0
                if count == 0:
                    start = (lat_i, lon_i, ele_i)
                    min_lat = max_lat = lat_i
                    min_lon = max_lon = lon_i
                    min_ele = max_ele = ele_i
                else:
                    total_distance += distance_2d_m(
                        previous_lat, previous_lon, lat, lon
                    )
                    ascent += max(0, ele_i - previous_ele)
                    min_lat, max_lat = min(min_lat, lat_i), max(max_lat, lat_i)
                    min_lon, max_lon = min(min_lon, lon_i), max(max_lon, lon_i)
                    min_ele, max_ele = min(min_ele, ele_i), max(max_ele, ele_i)
                fout.write(struct.pack(RTE_POINT_FMT, lat_i, lon_i, ele_i))
                previous_lat, previous_lon, previous_ele = lat, lon, ele_i
                count += 1
        if not count:
            raise ValueError("GPX contains no readable track points")
        end = (lat_i, lon_i, ele_i)
        fout.seek(0)
        fout.write(
            struct.pack(
                RTE_HEADER_FMT,
                RTE_MAGIC,
                RTE_VERSION,
                RTE_HEADER_SIZE,
                count,
                start[0],
                start[1],
                start[2],
                end[0],
                end[1],
                end[2],
                min_ele,
                max_ele,
                int(round(total_distance)),
                ascent,
                min_lat,
                max_lat,
                min_lon,
                max_lon,
            )
        )

    def _write_nav_steps(self, gpx_path, fout):
        fout.write(struct.pack(NAV_HEADER_FMT, 0))
        count = 0
        entry = None
        with open(gpx_path, "r") as fin:
            for line_index, line in enumerate(fin):
                if line_index and line_index % 48 == 0:
                    yield
                if "<rtept " in line:
                    entry = ""
                if entry is None:
                    continue
                # Bound malformed or unexpectedly large instruction entries.
                if len(entry) + len(line) > 4096:
                    entry = None
                    continue
                entry += line
                if "</rtept>" not in line:
                    continue
                lat = self._parse_attr(entry, "lat")
                lon = self._parse_attr(entry, "lon")
                desc = _tag_text(entry, "desc").encode("utf-8")
                try:
                    distance = float(_tag_text(entry, "gh:distance") or 0)
                    sign = int(_tag_text(entry, "gh:sign") or 0)
                except ValueError:
                    distance, sign = 0, 0
                entry = None
                if (
                    lat is None
                    or lon is None
                    or not (-90 <= lat <= 90 and -180 <= lon <= 180)
                ):
                    continue
                fout.write(
                    struct.pack(
                        NAV_RECORD_FMT,
                        int(lat * 1e7),
                        int(lon * 1e7),
                        distance,
                        max(-32768, min(32767, sign)),
                        len(desc),
                    )
                )
                fout.write(desc)
                count += 1
        fout.seek(0)
        fout.write(struct.pack(NAV_HEADER_FMT, count))


class RouteCacheBinary:
    def __init__(self, bin_file_path=None):
        self.bin_file = None
        self.n = 0

        if bin_file_path is not None:
            self.load_route(bin_file_path)

    def __str__(self):
        return f"""RouteCacheBinary(
        n={self.n},
        start_lat={self.start_lat},
        start_lon={self.start_lon},
        end_lat={self.end_lat},
        end_lon={self.end_lon}
        min_elv={self.min_elv},
        max_elv={self.max_elv},
        total_ascent_m={self.total_ascent_m}
        )
        """

    def close(self):
        if self.bin_file is not None:
            try:
                self.bin_file.close()
            except Exception:
                pass

            self.bin_file = None

    def load_route(self, bin_path):
        if self.bin_file is not None:
            try:
                self.bin_file.close()
            except Exception:
                pass

        self.bin_file = open(bin_path, "rb")

        header = self.bin_file.read(RTE_HEADER_SIZE)

        if len(header) != RTE_HEADER_SIZE:
            self.bin_file.close()
            self.bin_file = None

            raise ValueError("Invalid or truncated route-cache header")

        (
            magic,
            version,
            header_size,
            self.n,
            self.start_lat,
            self.start_lon,
            self.start_elv,
            self.end_lat,
            self.end_lon,
            self.end_elv,
            self.min_elv,
            self.max_elv,
            self.total_distance_m,
            self.total_ascent_m,
            self.min_lat,
            self.max_lat,
            self.min_lon,
            self.max_lon,
        ) = struct.unpack(
            RTE_HEADER_FMT,
            header,
        )

        if magic != RTE_MAGIC:
            self.bin_file.close()
            self.bin_file = None

            raise ValueError("Unsupported route-cache magic: {}".format(magic))

        if version != RTE_VERSION:
            self.bin_file.close()
            self.bin_file = None

            raise ValueError("Unsupported route-cache version: {}".format(version))

        if header_size != RTE_HEADER_SIZE:
            self.bin_file.close()
            self.bin_file = None

            raise ValueError(
                "Unexpected route-cache header size: {}".format(header_size)
            )

        print(self)

    def __str__(self):
        return (
            "RouteCacheBinary(\n"
            "  n={},\n"
            "  distance_m={},\n"
            "  ascent_m={},\n"
            "  start=({}, {}),\n"
            "  end=({}, {}),\n"
            "  elevation={}..{},\n"
            "  bounds=({}, {})..({}, {})\n"
            ")"
        ).format(
            self.n,
            self.total_distance_m,
            self.total_ascent_m,
            self.start_lat / 1e7,
            self.start_lon / 1e7,
            self.end_lat / 1e7,
            self.end_lon / 1e7,
            self.min_elv,
            self.max_elv,
            self.min_lat / 1e7,
            self.min_lon / 1e7,
            self.max_lat / 1e7,
            self.max_lon / 1e7,
        )

    def get_point(self, i) -> tuple[int, int, int]:
        offset = RTE_HEADER_SIZE + i * RTE_POINT_SIZE
        self.bin_file.seek(offset)
        data = self.bin_file.read(RTE_POINT_SIZE)

        lat, lon, ele = struct.unpack(RTE_POINT_FMT, data)

        return lat, lon, ele

    def find_closest_index(self, lat, lon):
        best_i = 0
        best_d = 1e18
        step = max(1, self.n // 200)

        # coarse scan
        i = 0
        while i < self.n:
            p = self.get_point(i)

            d = distance_2d_m(lat, lon, p[0] / 1e7, p[1] / 1e7)

            if d < best_d:
                best_d = d
                best_i = i

            i += step

        # refine locally
        start = max(0, best_i - step)
        end = min(self.n - 1, best_i + step)

        i = start
        while i <= end:
            p = self.get_point(i)

            d = distance_2d_m(lat, lon, p[0] / 1e7, p[1] / 1e7)

            if d < best_d:
                best_d = d
                best_i = i

            i += 1

        return best_i

    def get_next_d_km(self, lat, lon, d_km):

        start = self.find_closest_index(lat, lon)

        target = d_km * 1000
        acc = 0.0

        out = []

        prev = self.get_point(start)
        prev_lat = prev[0] / 1e7
        prev_lon = prev[1] / 1e7

        i = start

        while i < self.n:
            p = self.get_point(i)
            lat_i = p[0] / 1e7
            lon_i = p[1] / 1e7

            out.append((lat_i, lon_i, p[2]))

            if i > start:
                acc += distance_2d_m(prev_lat, prev_lon, lat_i, lon_i)

                if acc >= target:
                    break

            prev_lat = lat_i
            prev_lon = lon_i

            i += 1

        return out, i


class RouteEntry:
    def __init__(
        self,
        name,
        gpx_path,
        cache_path,
        metadata=None,
    ):
        self.name = name
        self.gpx_path = gpx_path
        self.cache_path = cache_path
        self.metadata = metadata


def prepare_route_steps(route):
    """Validate the GPX against its paired artifacts before a preview can use them."""
    signature = yield from route_cache_signature_steps(route.gpx_path)
    metadata = read_route_metadata(route.cache_path, route.name)
    prefix = route.cache_path[:-4]
    try:
        with open(prefix + ".sha256", "r") as cache_meta:
            valid = cache_meta.read().strip() == signature
        valid = (
            valid
            and metadata is not None
            and os.stat(route.cache_path)[6]
            == RTE_HEADER_SIZE + metadata["point_count"] * RTE_POINT_SIZE
            and os.stat(prefix + ".nav")[6] >= NAV_HEADER_SIZE
        )
    except OSError:
        valid = False
    if not valid:
        cache_dir = route.cache_path.rsplit("/", 1)[0]
        yield from RouteCache().build_binary_cache_steps(
            route.gpx_path, cache_dir, signature
        )
        metadata = read_route_metadata(route.cache_path, route.name)
    route.metadata = metadata
    return metadata


def ensure_route_cache(route):
    metadata = read_route_metadata(
        route.cache_path,
        route.name,
    )

    if metadata is not None:
        route.metadata = metadata
        return metadata

    print(
        "Building route cache:",
        route.name,
    )

    try:
        builder = RouteCache()

        builder.build_binary_cache(route.gpx_path)

    except Exception as e:
        print(
            "Failed to build route cache:",
            route.name,
            e,
        )

        try:
            os.remove(route.cache_path)
        except Exception:
            pass

        return None

    metadata = read_route_metadata(
        route.cache_path,
        route.name,
    )

    route.metadata = metadata
    return metadata


def read_route_metadata(
    cache_path,
    route_name=None,
):
    try:
        with open(cache_path, "rb") as f:
            data = f.read(RTE_HEADER_SIZE)
    except OSError:
        # Cache does not exist.
        return None

    if len(data) != RTE_HEADER_SIZE:
        print(
            "Invalid route cache header:",
            cache_path,
        )
        return None

    try:
        values = struct.unpack(
            RTE_HEADER_FMT,
            data,
        )
    except Exception as e:
        print(
            "Could not unpack cache header:",
            cache_path,
            e,
        )
        return None

    (
        magic,
        version,
        header_size,
        point_count,
        start_lat,
        start_lon,
        start_elv,
        end_lat,
        end_lon,
        end_elv,
        min_elv,
        max_elv,
        total_distance_m,
        total_ascent_m,
        min_lat,
        max_lat,
        min_lon,
        max_lon,
    ) = values

    if magic != RTE_MAGIC:
        print("Wrong cache magic:", cache_path)
        return None

    if version != RTE_VERSION:
        print("Wrong cache version:", cache_path)
        return None

    if header_size != RTE_HEADER_SIZE:
        print("Wrong header size:", cache_path)
        return None

    if point_count <= 0:
        print("Empty route cache:", cache_path)
        return None

    return {
        "route_name": route_name,
        "point_count": point_count,
        "distance_m": total_distance_m,
        "distance_km": (total_distance_m / 1000.0),
        "elevation_gain_m": total_ascent_m,
        "min_elevation_m": min_elv,
        "max_elevation_m": max_elv,
        "min_lat": min_lat / 1e7,
        "max_lat": max_lat / 1e7,
        "min_lon": min_lon / 1e7,
        "max_lon": max_lon / 1e7,
    }
