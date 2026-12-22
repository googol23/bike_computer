"""Experimental bounded arrow cache and native framebuffer copy.

Default copying uses the deployed decoder; an opt-in native RLE expansion
is checked against its validation, colors and pixels. The host runner embeds
this file; it is not installed into firmware.
"""

import struct


def decode_rle_into(data, pixels, width, height, framebuf, color_roles, colors):
    if width <= 0 or height <= 0 or len(pixels) != width * height * 2:
        raise ValueError("Invalid arrow framebuffer dimensions")
    if len(data) % 4:
        raise ValueError("Incomplete arrow sprite data")
    fb = framebuf.FrameBuffer(pixels, width, height, framebuf.RGB565)
    position = 0
    total = width * height
    for offset in range(0, len(data), 4):
        count, value = struct.unpack_from("<HH", data, offset)
        role = color_roles.get(value)
        if role is not None:
            value = colors[role]
        if position + count > total:
            raise ValueError("Arrow sprite exceeds its dimensions")
        while count:
            x, y = position % width, position // width
            if x:
                length = min(count, width - x)
                fb.fill_rect(x, y, length, 1, value)
            elif count >= width:
                rows = count // width
                fb.fill_rect(0, y, width, rows, value)
                length = rows * width
            else:
                length = count
                fb.fill_rect(0, y, length, 1, value)
            position += length
            count -= length
    if position != total:
        raise ValueError("Incomplete arrow sprite pixels")


def native_arrow_constructor(original, framebuf, color_roles, colors):
    class NativeDecodedArrow(original):
        def _decode(self):
            decode_rle_into(
                self.data, self.pixels, self.w, self.h, framebuf, color_roles, colors
            )

    return NativeDecodedArrow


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
