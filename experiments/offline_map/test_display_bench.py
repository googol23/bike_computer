"""Functional wire-byte and failure-path tests for experimental LCD staging."""

import types
import unittest

from fast_display import ChunkedRegionTransfer


class FrameBuffer:
    def __init__(self, buffer, w, h, fmt):
        self.buffer, self.w, self.h = buffer, w, h

    def blit(self, source, x, y):
        for dy in range(self.h):
            for dx in range(self.w):
                sx, sy = dx - x, dy - y
                if 0 <= sx < source.w and 0 <= sy < source.h:
                    dst, src = (dy * self.w + dx) * 2, (sy * source.w + sx) * 2
                    self.buffer[dst : dst + 2] = source.buffer[src : src + 2]


def swap(buffer, start, end):
    for i in range(start, end, 2):
        buffer[i], buffer[i + 1] = buffer[i + 1], buffer[i]


class Display:
    w, h = 20, 40

    def __init__(self):
        self.buffer = bytearray(i % 251 for i in range(self.w * self.h * 2))
        self.fb = FrameBuffer(self.buffer, self.w, self.h, 1)
        self.spi = self
        self.packets = []
        self.fail = False
        self.cs_value = 1

    def cs(self, value):
        self.cs_value = value

    def dc(self, value):
        self.dc_value = value

    def set_window(self, *args):
        self.window = args

    def write(self, payload):
        if self.fail:
            raise OSError("injected SPI failure")
        self.packets.append(bytes(payload))


def expected(display, region):
    x0, y0, x1, y1 = region
    result = bytearray()
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            i = (y * display.w + x) * 2
            result.extend((display.buffer[i + 1], display.buffer[i]))
    return bytes(result)


class DisplayTests(unittest.TestCase):
    def test_wire_equivalence_reuse_and_edges(self):
        display = Display()
        transfer = ChunkedRegionTransfer(
            display,
            types.SimpleNamespace(FrameBuffer=FrameBuffer, RGB565=1),
            swap,
            rows=4,
        )
        buffer = transfer.buffer
        for region in ((3, 5, 10, 15), (0, 0, 19, 39), (19, 39, 19, 39), (2, 1, 5, 8)):
            with self.subTest(region=region):
                original = bytes(display.buffer)
                display.packets.clear()
                transfer.flush_region(*region)
                self.assertEqual(b"".join(display.packets), expected(display, region))
                self.assertEqual(display.buffer, original)
                self.assertEqual(display.window, region)
                self.assertEqual(display.cs_value, 1)
                self.assertIs(transfer.buffer, buffer)
                self.assertLessEqual(max(map(len, display.packets)), display.w * 4 * 2)
                # Different contents on the next transfer exercise overwrite of
                # scratch pixels left in wire byte order by the previous call.
                display.buffer[:] = bytes((value + 1) % 256 for value in display.buffer)

    def test_failure_deselects_without_mutating_framebuffer(self):
        display = Display()
        transfer = ChunkedRegionTransfer(
            display, types.SimpleNamespace(FrameBuffer=FrameBuffer, RGB565=1), swap
        )
        original = bytes(display.buffer)
        display.fail = True
        with self.assertRaises(OSError):
            transfer.flush_region(0, 0, 19, 39)
        self.assertEqual(display.cs_value, 1)
        self.assertEqual(display.buffer, original)
        display.fail = False
        transfer.flush_region(0, 0, 19, 39)
        self.assertEqual(b"".join(display.packets), expected(display, (0, 0, 19, 39)))

    def test_rejects_bad_bounds(self):
        display = Display()
        module = types.SimpleNamespace(FrameBuffer=FrameBuffer, RGB565=1)
        with self.assertRaises(ValueError):
            ChunkedRegionTransfer(display, module, swap, rows=0)
        transfer = ChunkedRegionTransfer(display, module, swap)
        for region in ((-1, 0, 2, 2), (0, 0, 20, 40), (3, 3, 2, 2)):
            with self.assertRaises(ValueError):
                transfer.flush_region(*region)


if __name__ == "__main__":
    unittest.main()
