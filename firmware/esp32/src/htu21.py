import asyncio
from machine import I2C, Pin
import time

class HTU21:

    ADDRESS = 0x40

    CMD_TEMP = 0xF3       # No Hold Master
    CMD_HUM = 0xF5
    CMD_RESET = 0xFE

    def __init__(self, scl_pin:int, sda_pin:int, temp_offset=0.0, hum_offset=0.0):
        
        self.i2c = I2C(
            0,
            scl=Pin(scl_pin),
            sda=Pin(sda_pin),
            freq=50000
        )
        self.temp_offset = temp_offset
        self.hum_offset = hum_offset

    def reset(self):
        self.i2c.writeto(self.ADDRESS, b'\xFE')
        time.sleep_ms(20)

    def _read_raw(self):
        data = self.i2c.readfrom(self.ADDRESS, 3)
        return ((data[0] << 8) | data[1]) & 0xFFFC

    def _temperature(self, raw):
        return -46.85 + 175.72 * raw / 65536 + self.temp_offset

    def _humidity(self, raw):
        rh = -6 + 125.0 * raw / 65536
        return max(0, min(100, rh)) + self.hum_offset

    def read_temperature(self):
        self.i2c.writeto(self.ADDRESS, bytes((self.CMD_TEMP,)))
        time.sleep_ms(60)
        return self._temperature(self._read_raw())

    def read_humidity(self):
        self.i2c.writeto(self.ADDRESS, bytes((self.CMD_HUM,)))
        time.sleep_ms(20)
        return self._humidity(self._read_raw())

    def read(self):
        return self.read_temperature(), self.read_humidity()

    async def read_async(self):
        self.i2c.writeto(self.ADDRESS, bytes((self.CMD_TEMP,)))
        await asyncio.sleep_ms(60)
        temperature = self._temperature(self._read_raw())
        self.i2c.writeto(self.ADDRESS, bytes((self.CMD_HUM,)))
        await asyncio.sleep_ms(20)
        return temperature, self._humidity(self._read_raw())
