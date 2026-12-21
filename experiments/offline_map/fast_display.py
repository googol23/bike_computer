"""Experimental bounded packed-region transfer for ST7796 dirty regions."""


class ChunkedRegionTransfer:
    def __init__(self, display, framebuf, swap, rows=16):
        if type(rows) is not int or not 1 <= rows <= 32:
            raise ValueError("Chunk rows must be in 1..32")
        self.display, self.framebuf, self.swap = display, framebuf, swap
        self.rows = rows
        self.buffer = bytearray(display.w * rows * 2)
        self.view = memoryview(self.buffer)
        self.key = self.fb = self.payload = None
        self.writes = self.bytes = 0

    def flush_region(self, x0, y0, x1, y1):
        display = self.display
        if not (0 <= x0 <= x1 < display.w and 0 <= y0 <= y1 < display.h):
            raise ValueError("Invalid dirty region")
        width = x1 - x0 + 1
        display.set_window(x0, y0, x1, y1)
        display.cs(0)
        display.dc(1)
        try:
            y = y0
            while y <= y1:
                rows = min(self.rows, y1 - y + 1)
                key = (width, rows)
                length = width * rows * 2
                if key != self.key:
                    self.fb = self.framebuf.FrameBuffer(
                        self.buffer, width, rows, self.framebuf.RGB565
                    )
                    self.payload = self.view[:length]
                    self.key = key
                # C clipping copies only this rectangle into a packed buffer.
                self.fb.blit(display.fb, -x0, -y)
                self.swap(self.buffer, 0, length)
                display.spi.write(self.payload)
                self.writes += 1
                self.bytes += length
                # No swap-back: the next C blit replaces every payload pixel.
                # The original LCD framebuffer is never modified.
                y += rows
        finally:
            display.cs(1)
