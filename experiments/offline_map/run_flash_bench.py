#!/usr/bin/env python3
"""Run isolated flash replay via mpremote without changing device firmware."""

import argparse
import struct
import subprocess
import tempfile
from pathlib import Path


def configured_source(source, modes, restore):
    lines = source.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("PACK_PATH ="):
            lines[i] = 'PACK_PATH = "/_offline_bench.omap"'
        elif line.startswith("MODES ="):
            lines[i] = "MODES = " + repr(tuple(modes))
    source = "\n".join(lines) + "\n"
    if restore == "reference":
        source = source.replace(
            "            restorer = MarkerRestore(display, base_fb, framebuf)",
            "            base_view = memoryview(base)",
        )
        source = source.replace(
            "restorer.restore(old_x,old_y)",
            "restore_marker(display,base_view,w,old_x,old_y)",
        )
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="/dev/ttyACM0")
    parser.add_argument(
        "--pack",
        type=Path,
        required=True,
        help="Local pack already uploaded and verified with upload_bench.py",
    )
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument(
        "--modes",
        nargs="+",
        choices=("idle", "full", "cached"),
        default=["idle", "full", "cached"],
    )
    parser.add_argument(
        "--restore", choices=("scratch", "reference"), default="scratch"
    )
    args = parser.parse_args()
    with args.pack.open("rb") as file:
        magic, version, w, h, zoom, period, frames, count, anchor = struct.unpack(
            "<4sHHHHIIII", file.read(28)
        )
    if (
        magic != b"OMAP"
        or version != 1
        or not 0 < period <= 60000
        or not 2 <= count <= 100000
    ):
        raise ValueError("Invalid local replay header")
    timeout = count * period / 1000 * len(args.modes) + 60
    source = configured_source(
        Path(__file__).with_name("device_bench.py").read_text(),
        args.modes,
        args.restore,
    )
    # The local pack supplies the deadline budget, not the device data. Verify
    # the uploaded pack first; the device log records its actual header.
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py") as script:
        script.write(source)
        script.flush()
        with args.log.open("x") as log:
            print(
                "HOST restore",
                args.restore,
                "timeout_seconds",
                timeout,
                "local_pack",
                args.pack,
                file=log,
                flush=True,
            )
            subprocess.run(
                ["mpremote", "connect", args.device, "soft-reset", "run", script.name],
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                check=True,
            )
    print("Completed:", args.log)


if __name__ == "__main__":
    main()
