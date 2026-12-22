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


def build_source(
    directory,
    pack_path,
    route_path,
    interactive=True,
    map_enabled=True,
    fast_arrows=False,
    hr_test=False,
    prepare_ble=False,
    fast_lcd=False,
    lock_input=False,
    native_rle=False,
    prepare_ui=False,
    idle_gc=False,
    packed_nav=False,
    coalesce_ui=False,
):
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
    source += "MAP_ENABLED = " + repr(map_enabled) + "\n"
    if hr_test and (period != 200 or count != 360 or not interactive):
        raise ValueError(
            "HR test requires the long 360-sample 5 Hz pack and manual panel mode"
        )
    source += "FAST_ARROWS = " + repr(fast_arrows) + "\n"
    source += "HR_TEST = " + repr(hr_test) + "\n"
    source += "PREPARE_BLE = " + repr(prepare_ble) + "\n"
    if lock_input and not hr_test:
        raise ValueError(
            "Input lock is only allowed with the explicit scripted HR test"
        )
    source += "FAST_LCD = " + repr(fast_lcd) + "\n"
    if native_rle and not fast_arrows:
        raise ValueError("Native RLE requires --fast-arrows")
    source += "LOCK_INPUT = " + repr(lock_input) + "\n"
    source += "NATIVE_RLE = " + repr(native_rle) + "\n"
    if idle_gc and not prepare_ui:
        raise ValueError("Idle GC requires explicit initial UI preparation")
    source += "PREPARE_UI = " + repr(prepare_ui) + "\n"
    if packed_nav and not map_enabled:
        raise ValueError("Packed navigation requires the pre-rendered map")
    source += "IDLE_GC = " + repr(idle_gc) + "\n"
    if coalesce_ui and not prepare_ui:
        raise ValueError("UI coalescing requires explicit initial UI preparation")
    source += "PACKED_NAV = " + repr(packed_nav) + "\n"
    source += "COALESCE_UI = " + repr(coalesce_ui) + "\n"
    source += (directory / "device_bench.py").read_text() + "\n"
    source += (directory / "fast_arrow.py").read_text() + "\n"
    source += (directory / "fast_display.py").read_text() + "\n"
    source += (directory / "hr_probe.py").read_text() + "\n"
    source += (directory / "idle_gc.py").read_text() + "\n"
    source += (directory / "render_gate.py").read_text() + "\n"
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
    panels = parser.add_mutually_exclusive_group()
    panels.add_argument(
        "--interactive",
        action="store_true",
        help="Keep panel switching manual (default; retained for existing commands)",
    )
    panels.add_argument(
        "--panel-test",
        action="store_true",
        help="Opt in to scripted Ride/Dashboard switching at one-third of replay",
    )
    parser.add_argument(
        "--no-map",
        action="store_true",
        help="Control run using deployed route-trace widget, not offline map",
    )
    parser.add_argument(
        "--fast-arrows",
        action="store_true",
        help="Experimental native arrow blit and one-entry decoded cache",
    )
    panels.add_argument(
        "--hr-test",
        action="store_true",
        help="Opt in to scripted HR/scan actions with synchronous BLE/LCD profiling",
    )
    parser.add_argument(
        "--prepare-ble",
        action="store_true",
        help="Experimental BLE dependency preload/cache before active replay",
    )
    parser.add_argument(
        "--fast-lcd",
        action="store_true",
        help="Experimental 16-row packed dirty-region SPI transfers",
    )
    parser.add_argument(
        "--lock-input",
        action="store_true",
        help="Ignore physical taps/press feedback during scripted HR diagnostic only",
    )
    parser.add_argument(
        "--native-rle",
        action="store_true",
        help="Experimental C framebuffer run-fill expansion of arrow RLE",
    )
    parser.add_argument(
        "--prepare-ui",
        action="store_true",
        help="Prepare/report initial dashboard frame before starting replay deadlines",
    )
    parser.add_argument(
        "--idle-gc",
        action="store_true",
        help="Experimental GC collection in measured slack; requires --prepare-ui",
    )
    parser.add_argument(
        "--packed-nav",
        action="store_true",
        help="Skip redundant legacy trace geometry rebuild for fixed map packs",
    )
    parser.add_argument(
        "--coalesce-ui",
        action="store_true",
        help="Coalesce nonurgent UI redraws near replay deadlines; touch stays urgent",
    )
    args = parser.parse_args()
    directory = Path(__file__).resolve().parent
    source, timeout = build_source(
        directory,
        args.pack,
        directory / "../../routes/samples/arheilgen_to_ludwigsturm.gpx",
        interactive=not args.panel_test,
        map_enabled=not args.no_map,
        fast_arrows=args.fast_arrows,
        hr_test=args.hr_test,
        prepare_ble=args.prepare_ble,
        fast_lcd=args.fast_lcd,
        lock_input=args.lock_input,
        native_rle=args.native_rle,
        prepare_ui=args.prepare_ui,
        idle_gc=args.idle_gc,
        packed_nav=args.packed_nav,
        coalesce_ui=args.coalesce_ui,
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
