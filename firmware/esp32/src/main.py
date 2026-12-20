import time

boot_start = time.ticks_ms()

import config
import settings
from machine import SPI, Pin
from power_manager import SLEEP_PINS, boot_brightness
from st7796_psram import ST7796DisplayPSRAM
from theme import COLORS
from config import TFT_HEIGHT, TFT_WIDTH


def start_display():
    for number, value in SLEEP_PINS:
        try:
            Pin(number, Pin.OUT, value=value, hold=False)
        except TypeError:
            # Older builds without GPIO hold must still boot the dashboard.
            Pin(number, Pin.OUT, value=value)
    brightness_index = boot_brightness()

    # Shared SPI bus for Display, SDCard reader, display touch controls
    shared_spi = SPI(
        config.SPI_BUS_ID,
        baudrate=config.SPI_BAUDRATE,
        polarity=config.SPI_POLAROTY,
        phase=config.SPI_PHASE,
        sck=Pin(config.SPI_BUS_SCK),
        mosi=Pin(config.SPI_BUS_MOSI),
        miso=Pin(config.SPI_BUS_MISO),
    )

    display = ST7796DisplayPSRAM(TFT_WIDTH, TFT_HEIGHT, shared_spi)
    display.clear(COLORS["background"])
    # Use the built-in font before loading the dashboard and larger fonts.
    label = "Starting..."
    width = len(label) * 8
    display.text((TFT_WIDTH - width) // 2, TFT_HEIGHT // 2 - 4, width, 8,
                 label, COLORS["text"], bg=COLORS["background"], font_size=8)
    display.flush()
    display.set_backlight(settings.BACKLIGHT_PRESETS[brightness_index])
    print("Boot: display ms", time.ticks_diff(time.ticks_ms(), boot_start))
    display.clear(COLORS["background"])
    return shared_spi, display, brightness_index


async def main(shared_spi, display, brightness_index):
    import bq25185
    from app import AppManager
    from xpt2046 import XPT2046

    print("Boot: imports ms", time.ticks_diff(time.ticks_ms(), boot_start))
    # --- GNSS init ---
    gnss_module = None
    if settings.POSITION_SOURCE == "gnss":
        import gnss

        gnss_module = gnss.GNSSModule(config.GNSS_PIN_TX, config.GNSS_PIN_RX)

    # --- Charger init ---
    charger = bq25185.BQ25185(
        stat_1_pin=config.CHARGE_PIN_STAT1, stat_2_pin=config.CHARGE_PIN_STAT2
    )

    sensors = []
    if settings.HTU21_SERIAL or settings.HTU21_OSD:
        from htu21 import HTU21

        try:
            sensors.append(
                HTU21(scl_pin=config.TEMP_SENSOR_SCL, sda_pin=config.TEMP_SENSOR_SDA)
            )
        except OSError as exc:
            if settings.HTU21_SERIAL:
                print("HTU21 unavailable:", exc)

    # --- Touch screen init ---
    touch = XPT2046(
        spi=shared_spi,
        width=TFT_WIDTH,
        height=TFT_HEIGHT,
        cs_pin=config.TOUCH_PIN_CS,
        irq_pin=config.TOUCH_PIN_IRQ,
        swap_xy=config.TOUCH_SWAP_XY,
        invert_x=config.TOUCH_INVERT_X,
        invert_y=config.TOUCH_INVERT_Y,
    )

    # --- App manager ---
    app_man = AppManager(
        display=display,
        charger=charger,
        gnss_module=gnss_module,
        sensors=sensors,
        touch_gui=touch,
        brightness_index=brightness_index,
    )

    await app_man.run(boot_start)


hardware = start_display()
import asyncio

asyncio.run(main(*hardware))
