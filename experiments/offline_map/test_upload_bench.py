"""Host tests for the fixed-path experimental uploader."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import upload_bench as upload


class Board:
    def __init__(self, root, corrupt=False):
        self.root, self.corrupt = root, corrupt
        self.namespace = {}

    def exec_raw(self, code, timeout):
        code = code.replace(upload.TEMP, str(self.root / "pending"))
        code = code.replace(upload.DEST, str(self.root / "pack"))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exec(code, self.namespace)
        result = output.getvalue().encode()
        if self.corrupt and "b2a_base64" in code:
            result = b"AAAA\n"
        return result, b""


class UploadTests(unittest.TestCase):
    def test_roundtrip_and_replacement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            data = b"OMAP" + bytes(range(256)) * 25 + b"end"
            source.write_bytes(data)
            (root / "pack").write_bytes(b"old")
            upload.upload(Board(root), source)
            self.assertEqual((root / "pack").read_bytes(), data)
            self.assertFalse((root / "pending").exists())

    def test_mismatch_preserves_previous_pack(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.write_bytes(b"OMAP" + b"x" * 100)
            (root / "pack").write_bytes(b"old")
            with self.assertRaisesRegex(IOError, "readback mismatch"):
                upload.upload(Board(root, corrupt=True), source)
            self.assertEqual((root / "pack").read_bytes(), b"old")

    def test_invalid_source_does_not_touch_board(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                upload.upload(Board(root), source)
            self.assertFalse((root / "pending").exists())


if __name__ == "__main__":
    unittest.main()
