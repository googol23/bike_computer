"""Experimental bounded arrow cache and native framebuffer copy.

The deployed decoder remains authoritative for validation, colors and pixels.
The host runner embeds this file; it is not installed into firmware.
"""


class NativeArrow:
    def __init__(self, display, decoded, framebuf):
        self.display = display
        self.w, self.h = decoded.w, decoded.h
        self.pixels = decoded.pixels
        self.fb = framebuf.FrameBuffer(self.pixels, self.w, self.h, framebuf.RGB565)

    def blit(self, x, y):
        # Driver clips dirty tracking; C framebuf clips pixels to the display.
        self.display.blit(self.fb, x, y, self.w, self.h)


class OneArrowCache:
    def __init__(self, constructor, framebuf):
        self.constructor = constructor
        self.framebuf = framebuf
        self.key = self.sprite = None
        self.hits = self.misses = 0

    def get(self, display, sign, w=128, h=128, theme_key=()):
        key = (sign, w, h, theme_key)
        if self.key == key and self.sprite.display is display:
            self.hits += 1
            return self.sprite
        # Drop the old sprite before decoding a new one, bounding retained
        # decoded storage to one arrow. A failed decode cannot reuse stale data.
        self.key = self.sprite = None
        decoded = self.constructor(display, sign, w, h)
        sprite = NativeArrow(display, decoded, self.framebuf)
        self.key, self.sprite = key, sprite
        self.misses += 1
        return sprite
