# Bike Computer

A work-in-progress bike computer for an **ESP32-S3 N16R8** running MicroPython. The firmware combines a 320 × 480 ST7796 touchscreen dashboard with GPX route selection, a glanceable turn-and-speed dashboard, route previews, reminders, and a GPX ride recorder. Drivers for UBX GNSS, an HTU21 sensor, and BQ25185 charger status are included.

> **Current behavior:** The UI, touch handling, and reminders run at startup. `esp32/settings.py` sets `POSITION_SOURCE = "none"` by default; the dashboard shows `GPS off` and `--` for speed, and recording is disabled. Set it to `"gnss"` for physical GNSS or `"gpx_sim"` for a finite sample-route dashboard simulation (which does **not** record a ride). Sensor reading and BLE remain inactive.

## Hardware

The active wiring is defined in [`esp32/config.py`](esp32/config.py); check it against your own board before powering or flashing it.

| Device                                        | Current connections                                         |
| --------------------------------------------- | ----------------------------------------------------------- |
| Shared SPI bus (display, touch, SD interface) | SCK GPIO10, MISO GPIO11, MOSI GPIO18                        |
| ST7796 display                                | CS GPIO21, reset GPIO15, DC GPIO16, backlight GPIO12        |
| XPT2046 touch                                 | CS GPIO13, IRQ GPIO14; shared SPI bus                       |
| SD interface                                  | CS GPIO17; shared SPI bus (not mounted by the startup code) |
| GNSS UART                                     | ESP32 TX GPIO7, RX GPIO6; UART2 at 115200 baud              |
| BQ25185 status                                | STAT1 GPIO4, STAT2 GPIO5                                    |
| HTU21 sensor (I²C)                            | SDA GPIO47, SCL GPIO48                                      |

`esp32/main.py` uses `ST7796DisplayPSRAM`, which allocates a **307,200-byte RGB565 framebuffer**; use an ESP32-S3 MicroPython build with adequate PSRAM. The supplied `esp32/ESP32_GENERIC_S3-SPIRAM_OCT-20260406-v1.28.0.bin` is the S3/PSRAM image in this repository. A generic ESP32 image is also present but is **not** the matching choice for this startup configuration.

## Getting started

1. Flash an appropriate MicroPython image for your board, if one is not already installed. Confirm the board, flash layout, PSRAM, and serial port before flashing; the upload script **does not flash firmware**.
2. Install host tools: `mpremote` (`python -m pip install mpremote`), plus `bash`, `sha256sum`, and `picocom` for the provided deployment script.
3. Review `esp32/config.py` and connect the hardware. Use `mpremote connect list` to identify the serial port. The script defaults to `/dev/ttyACM0`; override it with `DEVICE` if needed.
4. From the firmware directory, run:

   ```bash
   cd esp32
   FORCE_UPLOAD=1 bash upload_run.sh
   ```

Run the script **from `esp32/`**. It uploads the firmware, routes, navigation sprites, and host-prepared route caches, then resets the board and opens `picocom` at 115200 baud. Use `MONITOR=0` to reset and exit without opening a monitor. Leave `FORCE_UPLOAD=1` off for normal incremental uploads; keep it for a fresh or erased board. The upload skips `routes/ride.gpx` so it won't overwrite a saved ride. See [`PROJECT.md`](PROJECT.md) for the hardware checklist.

## Dashboard appearance

Buttons use rounded corners and keep their full rectangular touch targets. Set `UI_THEME` in `esp32/settings.py` to `dark` (default), `light`, or `debug`. Debug adds red, green, blue, and white reference swatches without changing control behavior. Edit `esp32/theme.py` to customize the shared palette. See [the device handoff](DEVICE_TEST_HANDOFF.md) for what has been verified on hardware and what is still pending.

## Routes and controls

- While stopped, tap **Routes**, choose a GPX, and tap **Go** after its preview appears. **Prev** and **Next** change pages; **Back** also cancels preparation. GPX files go in `esp32/routes/` before upload. The main dashboard shows a route trace, next-turn arrow, and approximate straight-line distance to the maneuver; it does not calculate reroutes.
- Tap **Ride** for recording and brightness controls, then **Dashboard** to go back. Brightness cycles through 30%, 65%, and 100%. With a valid GNSS fix reporting motion, route and ride controls are disabled and the dashboard returns automatically. Without a fix the device can't detect motion, so use these controls only while stopped.
- With `POSITION_SOURCE = "gnss"`, the recorder can start while waiting for a fix, but it shows `Rec: No GPS` until fixes arrive. Stop and save to write `routes/ride.gpx` via a `.part` file. Empty rides aren't saved; a successful save replaces the previous `ride.gpx`, so export it before saving another ride if you want to keep it.
- Deployment prepares `<name>.bin`, `.nav`, and `.sha256` caches on the host. The device validates them against the GPX and can rebuild them while keeping touch responsive. Turn instructions need `<rtept>` data; a track-only GPX can still show a route trace.
- `route_gen/gpx_downloader.py` converts GraphHopper route JSON into a GPX track and instruction-bearing route. Its current `__main__` reads a local `route.json`; the live API call is commented out. `route_gen/route_gen.py` is a separate OpenRouteService/Overpass experiment, not the on-device GPX upload workflow. These desktop scripts have their own Python dependencies and API-key configuration; keep credentials private.

## Project layout

| Path                                                              | Purpose                                                |
| ----------------------------------------------------------------- | ------------------------------------------------------ |
| `esp32/main.py`, `esp32/app.py`                                   | Hardware startup and async HUD/event loops             |
| `esp32/config.py`, `esp32/settings.py`                            | Wiring and gesture/event timing                        |
| `esp32/st7796_psram.py`, `esp32/xpt2046.py`                       | Display and touch drivers used by startup              |
| `esp32/widgets/`, `esp32/hud.py`                                  | Dashboard and route/recorder UI                        |
| `esp32/gpx/`, `esp32/routes/`                                     | Route parsing, caches, navigation, recording, GPX data |
| `esp32/gnss.py`, `esp32/bq25185.py`, `esp32/dev_controler/htu21/` | Peripheral drivers                                     |
| `route_gen/`                                                      | Host-side route experiments and GPX export             |

For active tasks, integration details, limitations, and file pointers, see [`PROJECT.md`](PROJECT.md).

## License

[PolyForm Noncommercial License 1.0.0](LICENSE). This is a noncommercial license, not an unrestricted open-source license.
