#!/usr/bin/env python3
"""Run finite full-dashboard map simulation without deploying firmware files."""

import argparse
import itertools
import struct
import subprocess
import tempfile
from pathlib import Path

from pack import replay
from sim import project, route


def build_source(directory, pack_path, route_path, interactive=False):
    with pack_path.open("rb") as file:
        header = struct.unpack("<4sHHHHIIII", file.read(28))
    magic, version, w, h, zoom, period, frames, count, anchor = header
    if (
        magic != b"OMAP"
        or version != 1
        or (w, h) != (155, 208)
        or not 2 <= count <= 10000
        or period not in (200, 1000)
        or not 1 <= frames <= count
        or not 0 <= zoom <= 22
    ):
        raise ValueError("Expected narrow, bounded 1 Hz or 5 Hz OMAP replay")
    stride = ((w * h * 2 + 511) // 512) * 512
    table_offset = 512 + frames * stride
    if pack_path.stat().st_size != table_offset + count * 8:
        raise ValueError("Truncated or oversized pack")
    segments = route(route_path)
    if len(segments) != 1:
        raise ValueError("Expected one continuous GPX track")
    points = tuple(
        point
        for _, point in itertools.islice(
            replay(segments[0], 25 / 3.6 * period / 1000), count
        )
    )
    if len(points) != count:
        raise ValueError("Route shorter than pack replay")
    previous = -1
    with pack_path.open("rb") as file:
        file.seek(table_offset)
        for point in points:
            frame, x, y = struct.unpack("<IHH", file.read(8))
            px, py = project(*point, zoom)
            if frame != previous:
                if frame != previous + 1:
                    raise ValueError("Nonsequential pack anchors")
                left, top = round(px - w / 2), round(py - h / 2)
            if (x, y) != (round(px - left), round(py - top)):
                raise ValueError("Pack and 25 km/h GPX replay are not aligned")
            previous = frame
    source = '__name__ = "offline_dashboard"\n'
    source += "EXPECTED_HEADER = " + repr(header) + "\n"
    source += "REPLAY_POINTS = " + repr(points) + "\n"
    source += "INTERACTIVE = " + repr(interactive) + "\n"
    source += (directory / "device_bench.py").read_text() + "\n"
    source += (directory / "device_dashboard.py").read_text() + "\n"
    return source, count * period / 1000 + 90


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="/dev/ttyACM0")
    parser.add_argument(
        "--pack",
        type=Path,
        required=True,
        help="Already verified pack generated at 25 km/h from the fixed route",
    )
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Disable automatic panel switching for physical tap tests",
    )
    args = parser.parse_args()
    directory = Path(__file__).resolve().parent
    source, timeout = build_source(
        directory,
        args.pack,
        directory / "../../routes/samples/arheilgen_to_ludwigsturm.gpx",
        interactive=args.interactive,
    )
    compile(source, "<dashboard-harness>", "exec")
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py") as file:
        file.write(source)
        file.flush()
        with args.log.open("x") as log:
            print(
                "HOST dashboard simulation timeout",
                timeout,
                "local_pack",
                args.pack,
                file=log,
                flush=True,
            )
            subprocess.run(
                ["mpremote", "connect", args.device, "soft-reset", "run", file.name],
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                check=True,
            )
    print("Completed:", args.log)


if __name__ == "__main__":
    main()
