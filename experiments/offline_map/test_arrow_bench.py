"""Functional tests for the experimental native-copy arrow adapter."""

import ast
import types
import unittest
from pathlib import Path

from fast_arrow import NativeArrow, OneArrowCache


class FrameBuffer:
    def __init__(self, pixels, w, h, fmt):
        self.pixels, self.w, self.h = pixels, w, h


FRAMEBUF = types.SimpleNamespace(FrameBuffer=FrameBuffer, RGB565=1)


class Display:
    def __init__(self):
        self.w, self.h = 20, 16
        self.buffer = bytearray(self.w * self.h * 2)
        self.dirty = None

    def _mark_dirty(self, x, y, w, h):
        self.dirty = (x, y, w, h)

    def blit(self, fb, x, y, w, h):
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(self.w, x + w), min(self.h, y + h)
        if x0 >= x1 or y0 >= y1:
            return
        for dy in range(y0, y1):
            for dx in range(x0, x1):
                src = ((dy - y) * w + dx - x) * 2
                dst = (dy * self.w + dx) * 2
                self.buffer[dst : dst + 2] = fb.pixels[src : src + 2]
        self._mark_dirty(x0, y0, x1 - x0, y1 - y0)


class ArrowTests(unittest.TestCase):
    def test_native_copy_matches_deployed_reference_with_clipping(self):
        path = Path(__file__).parents[2] / "firmware/esp32/src/arrow_sprites.py"
        tree = ast.parse(path.read_text())
        cls = next(node for node in tree.body if isinstance(node, ast.ClassDef))
        blit = next(node for node in cls.body if getattr(node, "name", None) == "blit")
        namespace = {}
        exec(
            compile(ast.Module(body=[blit], type_ignores=[]), "<reference>", "exec"),
            namespace,
        )
        pixels = bytearray(range(8 * 7 * 2))
        for x, y in ((4, 3), (-3, -2), (17, 13), (21, 17), (-10, 0)):
            with self.subTest(x=x, y=y):
                reference, native = Display(), Display()
                decoded = types.SimpleNamespace(
                    w=8, h=7, pixels=pixels, display=reference
                )
                namespace["blit"](decoded, x, y)
                NativeArrow(native, decoded, FRAMEBUF).blit(x, y)
                self.assertEqual(native.buffer, reference.buffer)
                self.assertEqual(native.dirty, reference.dirty)

    def test_one_entry_cache_invalidation_and_failure(self):
        calls = []

        def constructor(display, sign, w, h):
            calls.append(sign)
            if sign == 99:
                raise ValueError("bad sign")
            return types.SimpleNamespace(w=w, h=h, pixels=bytearray(w * h * 2))

        cache = OneArrowCache(constructor, FRAMEBUF)
        display = Display()
        first = cache.get(display, 0, 8, 7, ("dark",))
        self.assertIs(cache.get(display, 0, 8, 7, ("dark",)), first)
        self.assertEqual((cache.hits, cache.misses), (1, 1))
        for args in (
            (display, 1, 8, 7, ("dark",)),
            (display, 1, 8, 7, ("light",)),
            (display, 1, 9, 7, ("light",)),
            (Display(), 1, 9, 7, ("light",)),
        ):
            previous = cache.sprite
            self.assertIsNot(cache.get(*args), previous)
        self.assertEqual(cache.misses, 5)
        with self.assertRaises(ValueError):
            cache.get(display, 99)
        self.assertIsNone(cache.sprite)
        self.assertIsNone(cache.key)
        cache.get(display, 0, 8, 7, ("dark",))
        self.assertEqual(len(calls), 7)


if __name__ == "__main__":
    unittest.main()
