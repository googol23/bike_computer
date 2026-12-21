#!/usr/bin/env python3
"""Bounded, verified upload to a fixed experimental path (mpremote 0.4 API)."""

import argparse
import base64
import time
from pathlib import Path

DEST = "/_offline_bench.omap"
TEMP = DEST + ".upload"
CHUNK = 3072
MAX_BYTES = 512 * 1024


def upload(board, source):
    size = source.stat().st_size
    with source.open("rb") as file:
        magic = file.read(4)
    if not 28 <= size <= MAX_BYTES or magic != b"OMAP":
        raise ValueError("Expected a small OMAP pack (28 bytes to 512 KiB)")

    def execute(code):
        out, error = board.exec_raw(code, timeout=20)
        if error:
            raise RuntimeError("Device error: " + error.decode("utf-8", "replace"))
        return out

    started = time.monotonic()
    free = int(
        execute(
            "import os, binascii\n_upload_v=os.statvfs('/')\nprint(_upload_v[1]*_upload_v[4])"
        )
    )
    if free < size + 65536:
        raise IOError("Insufficient flash space for temporary pack and safety margin")
    # Keep the previous destination until the entire temporary copy is verified.
    execute("_upload_f=open(%r,'wb')" % TEMP)
    try:
        with source.open("rb") as file:
            for block in iter(lambda: file.read(CHUNK), b""):
                encoded = base64.b64encode(block)
                written = execute(
                    "print(_upload_f.write(binascii.a2b_base64(%r)))" % encoded
                )
                if int(written) != len(block):
                    raise IOError("Short device write")
        execute("_upload_f.close()")
    except BaseException:
        try:
            execute("_upload_f.close()")
        except Exception:
            pass
        raise
    write_seconds = time.monotonic() - started
    if int(execute("print(os.stat(%r)[6])" % TEMP)) != size:
        raise IOError("Uploaded size mismatch")
    execute("_upload_f=open(%r,'rb')" % TEMP)
    try:
        with source.open("rb") as file:
            for block in iter(lambda: file.read(CHUNK), b""):
                encoded = execute(
                    "print(binascii.b2a_base64(_upload_f.read(%d)).decode().strip())"
                    % CHUNK
                )
                if base64.b64decode(encoded.strip(), validate=True) != block:
                    raise IOError("Byte-for-byte readback mismatch")
    finally:
        execute("_upload_f.close()")
    execute("os.rename(%r,%r)" % (TEMP, DEST))
    print(
        "VERIFIED",
        size,
        "bytes",
        "write_seconds",
        round(write_seconds, 3),
        "total_seconds",
        round(time.monotonic() - started, 3),
        "destination",
        DEST,
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--device", default="/dev/ttyACM0")
    args = parser.parse_args()
    from mpremote.pyboard import Pyboard

    board = Pyboard(args.device)
    try:
        board.enter_raw_repl()
        upload(board, args.source)
    finally:
        board.close()


if __name__ == "__main__":
    main()
