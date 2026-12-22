#!/usr/bin/env python3
"""Bounded, verified upload to a fixed experimental path (mpremote 0.4 API)."""

import argparse
import base64
import time
from pathlib import Path

DEST = "/_offline_bench.omap"
TEMP = DEST + ".upload"
CHUNK = 3072
VERIFY_CHUNK = 768  # Keep each base64 response at most 1024 bytes.
MAX_BYTES = 512 * 1024


def validate_source(source):
    size = source.stat().st_size
    with source.open("rb") as file:
        magic = file.read(4)
    if not 28 <= size <= MAX_BYTES or magic != b"OMAP":
        raise ValueError("Expected a small OMAP pack (28 bytes to 512 KiB)")
    return size


def executor(board):
    def execute(code):
        out, error = board.exec_raw(code, timeout=20)
        if error:
            raise RuntimeError("Device error: " + error.decode("utf-8", "replace"))
        return out

    return execute


def close_after_error(execute):
    try:
        execute("_upload_f.close()")
    except Exception:
        # Preserve the original transfer/verification error if REPL sync is lost.
        pass


def verify(execute, source, size):
    execute("import os, binascii")
    if int(execute("print(os.stat(%r)[6])" % TEMP)) != size:
        raise IOError("Uploaded size mismatch")
    execute("_upload_f=open(%r,'rb')" % TEMP)
    offset = 0
    try:
        with source.open("rb") as file:
            for block in iter(lambda: file.read(VERIFY_CHUNK), b""):
                encoded = execute(
                    "print(binascii.b2a_base64(_upload_f.read(%d)).decode().strip())"
                    % VERIFY_CHUNK
                )
                if base64.b64decode(encoded.strip(), validate=True) != block:
                    raise IOError(
                        "Byte-for-byte readback mismatch at offset %d" % offset
                    )
                offset += len(block)
    except BaseException:
        close_after_error(execute)
        raise
    execute("_upload_f.close()")


def finish_staged(board, source):
    """Verify an existing staged file completely, then promote without rewriting."""
    size = validate_source(source)
    execute = executor(board)
    started = time.monotonic()
    verify(execute, source, size)
    execute("os.rename(%r,%r)" % (TEMP, DEST))
    print(
        "VERIFIED_STAGED",
        size,
        "bytes",
        "total_seconds",
        round(time.monotonic() - started, 3),
        "destination",
        DEST,
        flush=True,
    )


def upload(board, source):
    size = validate_source(source)
    execute = executor(board)
    started = time.monotonic()
    free = int(
        execute(
            "import os, binascii\n_upload_v=os.statvfs('/')\nprint(_upload_v[1]*_upload_v[4])"
        )
    )
    if free < size + 65536:
        raise IOError("Insufficient flash space for temporary pack and safety margin")
    execute("_upload_f=open(%r,'wb')" % TEMP)
    try:
        with source.open("rb") as file:
            for block in iter(lambda: file.read(CHUNK), b""):
                written = execute(
                    "print(_upload_f.write(binascii.a2b_base64(%r)))"
                    % base64.b64encode(block)
                )
                if int(written) != len(block):
                    raise IOError("Short device write")
        execute("_upload_f.close()")
    except BaseException:
        close_after_error(execute)
        raise
    write_seconds = time.monotonic() - started
    verify(execute, source, size)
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
    parser.add_argument(
        "--finish-staged",
        action="store_true",
        help="Verify/promote the existing staged file without rewriting its data",
    )
    args = parser.parse_args()
    from mpremote.pyboard import Pyboard

    board = Pyboard(args.device)
    try:
        board.enter_raw_repl()
        (finish_staged if args.finish_staged else upload)(board, args.source)
    finally:
        board.close()


if __name__ == "__main__":
    main()
