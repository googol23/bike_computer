# Bike Computer

A work-in-progress bike computer for an **ESP32-S3 N16R8** running MicroPython. The firmware combines a 320 × 480 ST7796 touchscreen dashboard with GPX route selection, a glanceable turn-and-speed dashboard, route previews, reminders, and a GPX ride recorder. Drivers for UBX GNSS, an HTU21 sensor, and BQ25185 charger status are included.

> **Current behavior:** The UI, touch handling, and reminders run at startup. `firmware/esp32/src/settings.py` sets `POSITION_SOURCE = "none"` by default; the dashboard shows `GPS off` and `--` for speed, and recording is disabled. Set it to `"gnss"` for physical GNSS or `"gpx_sim"` for a finite sample-route dashboard simulation (which does **not** record a ride). Sensor reading and the BLE GPS server remain inactive. Wrist HR starts only when its panel is selected.

## Hardware

The active wiring is defined in [`firmware/esp32/src/config.py`](firmware/esp32/src/config.py); check it against your own board before powering or flashing it.

| Device                                        | Current connections                                         |
| --------------------------------------------- | ----------------------------------------------------------- |
| Shared SPI bus (display, touch, SD interface) | SCK GPIO10, MISO GPIO11, MOSI GPIO18                        |
| ST7796 display                                | CS GPIO21, reset GPIO15, DC GPIO16, backlight GPIO12        |
| XPT2046 touch                                 | CS GPIO13, IRQ GPIO14; shared SPI bus                       |
| SD interface                                  | CS GPIO17; shared SPI bus (not mounted by the startup code) |
| GNSS UART                                     | ESP32 TX GPIO7, RX GPIO6; UART2 at 115200 baud              |
| BQ25185 status                                | STAT1 GPIO4, STAT2 GPIO5                                    |
| HTU21 sensor (I²C)                            | SDA GPIO47, SCL GPIO48                                      |

`firmware/esp32/src/main.py` uses `ST7796DisplayPSRAM`, which allocates a **307,200-byte RGB565 framebuffer**; use an ESP32-S3 MicroPython build with adequate PSRAM. The supplied `firmware/images/ESP32_GENERIC_S3-SPIRAM_OCT-20260406-v1.28.0.bin` is the S3/PSRAM image in this repository. A generic ESP32 image is also present but is **not** the matching choice for this startup configuration.

## Getting started

1. Flash an appropriate MicroPython image for your board, if one is not already installed. Confirm the board, flash layout, PSRAM, and serial port before flashing; the upload script **does not flash firmware**.
2. Install host tools: `mpremote` (`python -m pip install mpremote`), Python 3.9 or newer, Bash, and optionally picocom for the serial monitor.
3. Review `firmware/esp32/src/config.py` and connect the hardware. Use `mpremote connect list` to identify the serial port. The script defaults to `/dev/ttyACM0`; override it with `DEVICE` if needed.
4. From the repository root, run:

   ```bash
   bash tools/deploy/upload_run.sh --dry-run
   bash tools/deploy/upload_run.sh --no-monitor
   ```

Run from the repository root. Dry-run lists device paths without accessing the board or writing files. A real upload prepares route caches on the host first, uploads changed application files, and resets the board. Use `--device` for a different serial port, `--force` for a fresh filesystem, and omit `--no-monitor` to open `picocom`. The deployer refuses to write saved ride paths. See [the project guide](docs/PROJECT.md) for deployment details.

## Dashboard appearance

Buttons use rounded corners and keep their full rectangular touch targets. Set `UI_THEME` in `firmware/esp32/src/settings.py` to `dark` (default), `light`, or `debug`. Debug adds red, green, blue, and white reference swatches without changing control behavior. Edit `firmware/esp32/src/theme.py` to customize the shared palette. See [the device handoff](docs/DEVICE_TEST_HANDOFF.md) for what has been verified on hardware and what is still pending.

## Routes and controls

- While stopped, tap **Routes**, choose a GPX, and tap **Go** after its preview appears. **Prev** and **Next** change pages; **Back** also cancels preparation. GPX files go in `routes/samples/` before upload. The main dashboard shows a route trace, next-turn arrow, and approximate straight-line distance to the maneuver; it does not calculate reroutes.
- Idle display: dim after 60 seconds, screen off after three minutes. Tap once to wake. **Ride → Sleep** requests a deep-sleep reboot with a 15-second test fallback, or screen-only standby during protected activities. See [power management and wake testing](docs/PROJECT.md#power-management--hardware-acceptance-pending) before enabling indefinite sleep.
- Tap **Ride** for recording and brightness controls, then **Dashboard** to go back. Brightness cycles through 30%, 65%, and 100%. Select a view while stopped. With a valid GNSS fix reporting motion, Routes, HR, and Ride lock; a picker or Ride panel closes, but a selected HR view stays live. Without a real fix the device cannot infer motion.
- With `POSITION_SOURCE = "gnss"`, the recorder can start while waiting for a fix, but it shows `Rec: No GPS` until fixes arrive. Stop and save to write `routes/ride.gpx` via a `.part` file. Empty rides aren't saved; a successful save replaces the previous `ride.gpx`, so export it before saving another ride if you want to keep it.
- Deployment prepares `<name>.bin`, `.nav`, and `.sha256` caches on the host. The device validates them against the GPX and can rebuild them while keeping touch responsive. Turn instructions need `<rtept>` data; a track-only GPX can still show a route trace.
- `tools/routes/gpx_downloader.py` converts GraphHopper route JSON into a GPX track and instruction-bearing route. Its current `__main__` reads a local `route.json`; the live API call is commented out. `tools/routes/route_gen.py` is a separate OpenRouteService/Overpass experiment, not the on-device GPX upload workflow. These desktop scripts have their own Python dependencies and API-key configuration; keep credentials private.

## Garmin wrist heart rate

Disable Tactical Stealth Mode and start **Broadcast Heart Rate** on the watch. While stopped, tap **HR** to replace the navigation map and turn information with BPM. The timer, speed, distance, GPS and recording status, and alarms remain visible. Tap **Dashboard**, **Routes**, or **Ride** to leave HR and disconnect. Reopening reconnects; HR also works with GPS off or simulated.

`firmware/esp32/src/settings.py` enables HR by default. `HR_ENABLED = False` restores the two-button dashboard without importing HR code. `HR_DEVICE_NAME` selects the exact advertised watch name; `HR_ZONES` accepts five contiguous, inclusive cycling BPM ranges. With no configured ranges, BPM still appears alongside **Set zones**. The latest valid value is shown every five seconds by default. See [the HR acceptance checklist](docs/PROJECT.md#hr-acceptance-pending) for hardware status.

To change sensors, start broadcast on the new watch and tap **HR → Connect** while stopped. Tap a discovered sensor to connect, **Next** for more results, **Rescan** to refresh, or **Back** to return without choosing. The picker shows up to six connectable HR broadcasters and uses the address suffix to distinguish identical names. Devices that hide the HR service in their advertisement are listed only if their name matches the configured fallback. A selection overrides the default for this boot and survives leaving and reopening HR; after restart the saved configuration is used again.

## Project layout

| Path | Purpose |
| --- | --- |
| `firmware/esp32/src/` | MicroPython application, settings, drivers, widgets, and GPX modules |
| `firmware/esp32/assets/`, `firmware/images/` | Runtime assets and reference MicroPython binaries, respectively |
| `routes/samples/` | GPX route sources included in deployment |
| `tools/deploy/`, `tools/routes/`, `tools/graphics/` | Host upload, route preparation and conversion, and graphics tools |
| `tests/host/`, `tests/fixtures/` | Host tests and retained data fixtures |
| `experiments/` | Inactive implementations and reference outputs; never uploaded by the manifest |
| `build/` | Ignored host caches, graphics output, and deployment state |

For active tasks, integration details, limitations, and file pointers, see [`PROJECT.md`](docs/PROJECT.md).

## License

[PolyForm Noncommercial License 1.0.0](LICENSE). This is a noncommercial license, not an unrestricted open-source license.
