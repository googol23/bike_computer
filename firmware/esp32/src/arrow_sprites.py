from theme import ARROW_COLOR_ROLES, COLORS


ARROW_SIZE = 128

SIGN_TO_FILE = {
    0: "up",
    1: "slight_right",
    2: "right",
    3: "sharp_right",
    -1: "slight_left",
    -2: "left",
    -3: "sharp_left",
    7: "keep_right",
    -7: "keep_left",
}


class ArrowSprites:
    def __init__(self, display, sign, w=128, h=128):
        if sign not in SIGN_TO_FILE:
            raise ValueError("Unsupported navigation sign: {}".format(sign))
        path = "nav_icons/{}.rle".format(SIGN_TO_FILE[sign])
        self.display = display
        self.w = w
        self.h = h

        with open(path, "rb") as f:
            self.data = f.read()

        self.pixels = bytearray(w * h * 2)

        self._decode()

    def _decode(self):
        i = 0
        j = 0

        if len(self.data) % 4:
            raise ValueError("Incomplete arrow sprite data")

        while i < len(self.data):
            count = int.from_bytes(self.data[i : i + 2], "little")
            value = int.from_bytes(self.data[i + 2 : i + 4], "little")
            role = ARROW_COLOR_ROLES.get(value)
            if role is not None:
                value = COLORS[role]
            i += 4
            if j + count * 2 > len(self.pixels):
                raise ValueError("Arrow sprite exceeds its dimensions")

            for _ in range(count):
                self.pixels[j] = value & 0xFF
                self.pixels[j + 1] = value >> 8
                j += 2
        if j != len(self.pixels):
            raise ValueError("Incomplete arrow sprite pixels")

    def blit(self, x, y):
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.display.w, x + self.w)
        y1 = min(self.display.h, y + self.h)
        if x0 >= x1 or y0 >= y1:
            return

        row_bytes = (x1 - x0) * 2
        for dst_y in range(y0, y1):
            src = ((dst_y - y) * self.w + x0 - x) * 2
            dst = (dst_y * self.display.w + x0) * 2
            self.display.buffer[dst : dst + row_bytes] = self.pixels[
                src : src + row_bytes
            ]

        self.display._mark_dirty(x0, y0, x1 - x0, y1 - y0)
