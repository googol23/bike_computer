# Project guide — Bike Computer

Technical handoff for the current working tree. For a quick introduction and deployment steps, see [README.md](README.md). This document describes the code as wired today, not a completed product roadmap.

## Runtime at a glance

- **Platform:** MicroPython on ESP32-S3 N16R8 with PSRAM; the startup path uses a 320 × 480 ST7796 RGB565 framebuffer (`esp32/st7796_psram.py`, approximately 300 KiB), shared SPI, and an XPT2046 touch controller.
- **Entry point:** `esp32/main.py` creates the GNSS UART, BQ25185 status reader, HTU21 I²C sensor, SPI bus, display, touch controller, and `AppManager`, then calls `asyncio.run(main())`. `dev_controler/htu21/htu21.py` is uploaded to the device root as `htu21.py`.
- **Scheduled in `AppManager.run()`:** touch polling, event dispatch, HUD rendering/flush, and alarms. The ride timer starts there.
- **Position source:** `esp32/settings.py` defaults `POSITION_SOURCE` to `"none"`. `"gnss"` schedules `_gnss_loop()`; `"gpx_sim"` schedules a finite sample-route simulator that yields to the UI and does not feed the recorder. `_sensor_reading()` remains unscheduled. The BLE server is implemented in `ble_gps_server.py` but is not instantiated or run by `main.py`. The SD card is deselected on the SPI bus but not mounted. LED status code is imported but not started. The charger is initialized, but the charging event logic is commented out.
- **Effect:** The UI can render and respond to touch without a location source. Speed/distance statistics and position-dependent navigation require calls to `AppManager.on_gpx()` from an active source; the recorder additionally needs GNSS fixes passed to `RouteRecorder.add_point()` while recording.

## Active hardware mapping

The source of truth is `esp32/config.py` (not older pinout notes). SPI bus 1 runs at a configured 40 MHz; the touch controller reconfigures the shared bus as needed.

| Function                                         | GPIO / interface  |
| ------------------------------------------------ | ----------------- |
| SPI SCK / MISO / MOSI                            | 10 / 11 / 18      |
| Display CS / RST / DC / LED                      | 21 / 15 / 16 / 12 |
| Touch CS / IRQ                                   | 13 / 14           |
| SD CS (interface only)                           | 17                |
| GNSS UART2 TX / RX                               | 7 / 6             |
| Charger STAT1 / STAT2                            | 4 / 5             |
| HTU21 I²C SDA / SCL                              | 47 / 48           |
| Soft-power button (defined, not used by startup) | 20                |

Included binaries: `esp32/ESP32_GENERIC_S3-SPIRAM_OCT-20260406-v1.28.0.bin` and `esp32/ESP32_GENERIC-20260406-v1.28.0.bin` (both named as MicroPython v1.28.0 builds). The S3/PSRAM image matches the active display path; verify compatibility with the physical board before flashing. No firmware-flashing command is included in `upload_run.sh`.

## Code map and data flow

| Area              | Files and responsibilities                                                                                                                                                                                                                                                         |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Startup and app   | `main.py` wires peripherals; `app.py` owns tasks, ride stats, timer, route recorder, alarms, and touch events.                                                                                                                                                                     |
| Display and input | `st7796_psram.py` is the active framebuffer driver; `st7796.py` is an alternative. `xpt2046.py`, `touch_handler.py`, `events.py`, `settings.py`, `hud.py`, and `widgets/` implement input and rendering.                                                                           |
| Routes            | `gpx/streamer.py` serves route points; `gpx/route_cache.py` builds/loads binary route and navigation caches; `gpx/navigation.py` selects instructions; `gpx/route_recorder.py` writes rides. `widgets/navigation.py` combines route, elevation, instruction, and route-list views. |
| Peripherals       | `gnss.py` parses UBX NAV-PVT via UART2; `bq25185.py` reads charger status pins; `dev_controler/htu21/htu21.py` reads temperature/humidity; `led_status_manager.py` and `ble_gps_server.py` are present but not active.                                                             |
| Host utilities    | `route_gen/gpx_downloader.py` exports GraphHopper JSON as GPX; `route_gen/route_gen.py` fetches ORS/Overpass geometry for an unrelated text/plot output.                                                                                                                           |

`GNSSModule.poll()` returns the most recent parsed fix dictionary (`lat`, `lon`, `alt`, `h_acc`, `v_acc`, `speed`, `heading`, `sats`, `fix`). `speed` is parsed in **m/s** in `gnss.py`; `_process_gnss_fix()` converts it to **km/h** before sending it to the speed and average-speed widgets. The existing `_gnss_loop()` accepts 3D fixes with `h_acc < 50` and calls both `on_gpx()` and `recorder.add_point()`. `on_gpx()` accepts speed in km/h, updates stats only while the timer is running and not paused, and ignores duplicate coordinates. A timer pause clears the previous-position anchor so distance travelled during the pause is not counted on resume. The optional simulator is a finite pass over `routes/arheilgen_to_ludwigsturm.gpx` and does not feed the recorder.

The navigation widget starts with no route loaded. Long-press its area to open the route list; tap a route for a preview, then `Go` to load it. Failed GPX/cache loading keeps the list open and shows an error. A successful load initializes `GPXStreamer` and `NavigationStreamer`. GPX track points become `cache/routes/<name>.bin`; `<rtept>` instructions become `.nav`; `.sha256` records the source signature. Cache files are regenerated when needed. A track-only GPX has no turn instructions. `NavigationStreamer.update_position()` initially chooses the closest instruction, then advances near a turn (default 15 m) or when another instruction is significantly closer (5 m hysteresis). The recorder UI is reachable with a left swipe and saves to `routes/ride.gpx` via a `.part` file; it does not create fixes itself.

## Deployment and development notes

From `esp32/`, run `bash upload_run.sh` with `mpremote`, `picocom`, `sha256sum`, and a connected board. The script assumes `/dev/ttyACM0`; change its `device` variable if needed. It uploads a **fixed list**, tracks hashes in `.mpremote_hashes`, resets the board, and starts a 115200-baud serial monitor. New runtime files must be added to that list to reach the device; `arrow_sprites.py` and `nav_icons/` are listed for navigation. Its hash state is local to the host: if the device filesystem has been erased while hashes remain unchanged, unchanged files may be skipped; remove or refresh that local state before re-uploading. The script does not install MicroPython or third-party on-device packages.

The BLE module imports `aioble` and `bluetooth` and expects an appropriate MicroPython build/packages **if enabled**. Its service UUID is `19b10000-e8f2-537e-4f6c-d104768a1214`; the writable GPS characteristic is `19b10001-e8f2-537e-4f6c-d104768a1214` with a 20-byte little-endian `<ffffI` payload (latitude, longitude, velocity, direction, counter). No BLE client/server integration is active in startup. `framebuf` and `neopixel` are used by the display and optional LED code respectively.

Desktop route helpers have no shared pinned requirements file. `gpx_downloader.py` needs `requests` and a locally supplied `keys.py` with `GH_API_KEY`; its current main block reads `route.json` rather than requesting a route. `route_gen.py` imports `requests`, `polyline`, `shapely`, `pyproj`, and `matplotlib`, and contains a placeholder ORS API key. Treat API responses and keys as local/private data. Its output is not directly the GPX expected by the firmware. A GraphHopper GPX export with `<trkpt>` and `<rtept>` elements is the relevant navigation format.

## When working on this project

- State the board and MicroPython image, PSRAM availability, serial port, and whether position updates come from real GNSS, simulation, or BLE.
- For startup/display faults, inspect `main.py`, `config.py`, `st7796_psram.py`, and serial output. For unchanging ride statistics, first check `settings.POSITION_SOURCE`, then GNSS fix quality, timer state, and the position-update path.
- For route faults, include the GPX path, whether it has `<rtept>` instructions, available device storage, and cache/serial messages. Cache paths use the device filesystem, not a desktop route-service cache.
- Avoid assuming optional hardware integrations are running merely because their drivers exist. Test behavior on the actual board when changing hardware-dependent code.

## GUI verification status

Host-side regression tests in `esp32/tests/` cover controls, route-loading failures, navigation states, sprites, position-source selection, speed conversion, and a synthetic GPX recording. Run from the repository root with `python3 -B -m unittest discover -s esp32/tests -p 'test_*.py'`. A clean-device upload and touchscreen walkthrough have **not** been performed here; verify real display, touch calibration, GNSS wiring, cache writes, and timing on the target board before treating the GUI as hardware-validated. Physical button/charging events, sensor display, BLE, SD mounting, and LED status are deferred integrations, not enabled GUI functions.

## License

[PolyForm Noncommercial License 1.0.0](LICENSE).
