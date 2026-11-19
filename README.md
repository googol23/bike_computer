# Bike Computer

A work-in-progress bike computer for an **ESP32-S3 N16R8** running MicroPython. The firmware combines a 320 × 480 ST7796 touchscreen dashboard with GPX route selection, route previews and navigation instructions, ride statistics, alarms, and a GPX ride recorder. Drivers for UBX GNSS, an HTU21 sensor, and BQ25185 charger status are included.

> **Current behavior:** The UI, touch handling, and alarms run at startup. `esp32/settings.py` sets `POSITION_SOURCE = "none"` by default, so speed, distance, position-driven navigation, and recording do not receive automatic location updates. Set it to `"gnss"` for physical GNSS or `"gpx_sim"` for a finite sample-route dashboard simulation (which does **not** record a ride). Sensor reading and BLE remain inactive.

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
3. Review `esp32/config.py` and connect the hardware. From `esp32/`, adjust the `device=/dev/ttyACM0` setting in `upload_run.sh` if your serial port differs.
4. From the firmware directory, run:

   ```bash
   cd esp32
   bash upload_run.sh
   ```

The script uploads its explicit list of files and directories (including navigation sprites) to the device filesystem, skips unchanged entries using `.mpremote_hashes`, resets the board, then opens `picocom` at 115200 baud. Run it **from `esp32/`** because its paths are relative to the working directory. It uploads `dev_controler/htu21/htu21.py` as `htu21.py` on the device, matching the import in `main.py`. Check that the required `routes/` directory is available on the device: it is used by the route list and recorder. For upload troubleshooting, consult [`PROJECT.md`](PROJECT.md).

## Routes and controls

- GPX files go in `esp32/routes/` and are uploaded by the script. The navigation screen has a route list: long-press the navigation area to open it, tap a route to preview it, then tap `Go` to load it (`X` closes the list; `<`/`>` change pages). A tap on the route panel cycles map scales (50 m, 100 m, 500 m).
- A left swipe across the navigation area switches to the recorder panel; a right swipe there returns to navigation. The recorder shows its current state and has start, pause/resume, stop, and save controls; saving writes `routes/ride.gpx`, but it will contain ride points **only if location fixes have been supplied**.
- GPX track points and route instructions are cached on-device as `cache/routes/<name>.bin`, `.nav`, and `.sha256` when a route is loaded. Instruction display depends on GPX route-point (`<rtept>`) data; a track-only GPX can still provide a route trace. Cache creation needs writable device storage.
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
