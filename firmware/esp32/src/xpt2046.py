import config
from machine import Pin


def _median(a, b, c):
    return a + b + c - min(a, b, c) - max(a, b, c)


class XPT2046:
    CMD_X = 0xD0
    CMD_Y = 0x90

    def __init__(
        self,
        spi,
        width=320,
        height=480,
        cs_pin=None,
        irq_pin=None,
        swap_xy=False,
        invert_x=False,
        invert_y=False,
    ):
        self.spi = spi
        self.cs = Pin(cs_pin, Pin.OUT, value=1)
        self.irq = Pin(irq_pin, Pin.IN, Pin.PULL_UP)
        self._tx = bytearray(3)
        self._rx = bytearray(3)
        self.width = width
        self.height = height
        self.swap_xy = swap_xy
        self.invert_x = invert_x
        self.invert_y = invert_y
        self.set_calibration(*config.TOUCH_RAW_BOUNDS)

        self._prepare_spi()
        self._read(self.CMD_X)  # Leave PENIRQ enabled.
        self._read(self.CMD_Y)

    def _prepare_spi(self):
        self.spi.init(baudrate=config.TOUCH_SPI_BAUDRATE, polarity=0, phase=0)

    def _read(self, cmd):
        self._tx[0] = cmd
        self.cs.off()
        try:
            self.spi.write_readinto(self._tx, self._rx)
        finally:
            self.cs.on()
        return ((self._rx[1] << 8) | self._rx[2]) >> 3

    async def wait_for_touch(self):
        # No SPI sampling while asleep. Latch even short taps between checks
        # of the automatic deep-sleep deadline.
        import asyncio

        flag = asyncio.ThreadSafeFlag()
        self.irq.irq(handler=lambda pin: flag.set(), trigger=Pin.IRQ_FALLING)
        try:
            if not self.touched():
                await asyncio.wait_for_ms(flag.wait(), 1000)
            return True
        except asyncio.TimeoutError:
            return self.touched()
        finally:
            self.irq.irq(handler=None)

    def touched(self):
        return self.irq.value() == 0

    def get_raw(self):
        if not self.touched():
            return None
        self._prepare_spi()
        x1 = self._read(self.CMD_X)
        y1 = self._read(self.CMD_Y)
        x2 = self._read(self.CMD_X)
        y2 = self._read(self.CMD_Y)
        x3 = self._read(self.CMD_X)
        y3 = self._read(self.CMD_Y)
        if not self.touched():
            # Contact ended during sampling; debounce this as a release.
            return None
        return _median(x1, x2, x3), _median(y1, y2, y3)

    @staticmethod
    def _scale(value, low, high, size):
        return max(0, min(size - 1, (value - low) * (size - 1) // (high - low)))

    def get_point(self):
        raw = self.get_raw()
        if raw is None or raw is False:
            return raw

        x, y = raw
        margin = config.TOUCH_RAW_EDGE_MARGIN
        if not (
            self.raw_x_min - margin <= x <= self.raw_x_max + margin
            and self.raw_y_min - margin <= y <= self.raw_y_max + margin
        ):
            return False  # Pen down, but this sample cannot activate a control.

        if self.swap_xy:
            x, y = (
                self._scale(y, self.raw_y_min, self.raw_y_max, self.width),
                self._scale(x, self.raw_x_min, self.raw_x_max, self.height),
            )
        else:
            x = self._scale(x, self.raw_x_min, self.raw_x_max, self.width)
            y = self._scale(y, self.raw_y_min, self.raw_y_max, self.height)
        if self.invert_x:
            x = self.width - 1 - x
        if self.invert_y:
            y = self.height - 1 - y
        return x, y

    def set_calibration(self, xmin, xmax, ymin, ymax):
        if not (0 <= xmin < xmax <= 4095 and 0 <= ymin < ymax <= 4095):
            raise ValueError("Invalid XPT2046 calibration bounds")
        self.raw_x_min, self.raw_x_max = xmin, xmax
        self.raw_y_min, self.raw_y_max = ymin, ymax
