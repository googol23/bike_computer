# Project guide — Bike Computer

Technical handoff for the current working tree. For a quick introduction and deployment steps, see [README.md](../README.md). This document describes the code as wired today, not a completed product roadmap.

## Runtime at a glance

- **Platform:** MicroPython on ESP32-S3 N16R8 with PSRAM; the startup path uses a 320 × 480 ST7796 RGB565 framebuffer (`firmware/esp32/src/st7796_psram.py`, approximately 300 KiB), shared SPI, and an XPT2046 touch controller.
- **Entry point:** `firmware/esp32/src/main.py` creates the GNSS UART only for `gnss`, plus the BQ25185 status reader, HTU21 I²C sensor, SPI bus, display, touch controller, and `AppManager`, then calls `asyncio.run(main())`. `firmware/esp32/src/htu21.py` is uploaded to the device root as `htu21.py`.
- **Scheduled in `AppManager.run()`:** debounced touch polling, an event-driven HUD render/flush task, and a timer/reminder status task. The elapsed timer starts there. The framebuffer remains in PSRAM, and the driver transfers only dirty bands; contiguous full-width bands still transfer together.
- **Position source:** `firmware/esp32/src/settings.py` defaults `POSITION_SOURCE` to `"none"`. `"gnss"` schedules `_gnss_loop()`; `"gpx_sim"` schedules a finite sample-route simulator that yields to the UI and does not feed the recorder. The optional HTU21 hardware diagnostics task is independent of the position source. The BLE server is implemented in `ble_gps_server.py` but is not instantiated or run by `main.py`. The SD card is deselected on the SPI bus but not mounted. The LED status controller is not initialized. The BQ25185 task polls every 50 ms and logs confirmed changes over serial with uptime and raw STAT1/STAT2. Six matching samples confirm a state. Four transitions in 40 polls signal `unstable` until 40 quiet intervals pass. `idle_or_full` (1,1) cannot distinguish absent input from charge completion; (0,0) remains `unknown`.
- **Effect:** Touch and the dashboard work without GNSS. Speed stays `--` without a fresh fix. A three-second gap in valid fixes clears live speed and the maneuver, breaks the distance anchor, and reports `GPS fix lost`. Live speed/navigation do not depend on the elapsed timer being paused. Recording only receives real GNSS fixes.

## Active hardware mapping

The source of truth is `firmware/esp32/src/config.py` (not older pinout notes). SPI bus 1 runs at a configured 40 MHz; the touch controller reconfigures the shared bus as needed.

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

Included binaries: `firmware/images/ESP32_GENERIC_S3-SPIRAM_OCT-20260406-v1.28.0.bin` and `firmware/images/ESP32_GENERIC-20260406-v1.28.0.bin` (both named as MicroPython v1.28.0 builds). The S3/PSRAM image matches the active display path; verify compatibility with the physical board before flashing. No firmware-flashing command is included in `upload_run.sh`.

## Code map and data flow

| Area              | Files and responsibilities                                                                                                                                                                                                                                                         |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Startup and app   | `main.py` wires peripherals; `app.py` owns tasks, ride stats, timer, route recorder, alarms, and touch events.                                                                                                                                                                     |
| Display and input | `st7796_psram.py` is the active framebuffer driver; `st7796.py` is an alternative. `xpt2046.py`, `touch_handler.py`, `events.py`, `settings.py`, `hud.py`, and `widgets/` implement input and rendering.                                                                           |
| Routes            | `gpx/streamer.py` serves route points; `gpx/route_cache.py` builds/loads binary route and navigation caches; `gpx/navigation.py` selects instructions; `gpx/route_recorder.py` writes rides. `widgets/navigation.py` combines route, elevation, instruction, and route-list views. |
| Peripherals       | `gnss.py` parses UBX NAV-PVT via UART2; `bq25185.py` reads charger status pins; `firmware/esp32/src/htu21.py` reads temperature/humidity; `led_status_manager.py` and `ble_gps_server.py` are present but not active.                                                              |
| Host utilities    | `tools/routes/gpx_downloader.py` exports GraphHopper JSON as GPX; `tools/routes/route_gen.py` fetches ORS/Overpass geometry for an unrelated text/plot output.                                                                                                                     |

`GNSSModule.poll()` returns only a freshly parsed NAV-PVT fix with `gnssFixOK`. The dictionary carries `lat`, `lon`, `alt` (height above mean sea level), `h_acc`, `v_acc`, `speed` in m/s, `heading`, `sats`, and `fix`. The app accepts 3D fixes with `h_acc < 50 m` and displays km/h. Distance accumulates only with the timer running, and duplicate coordinates do not add distance. Speed is still updated when coordinates are unchanged. The optional simulator is a finite pass over `routes/arheilgen_to_ludwigsturm.gpx` and never feeds the recorder.

The **Routes** picker is modal. The touch handler requires two stable press samples and two release samples; only the original visible target can receive the tap. Buttons highlight on the first valid contact and return to normal on release or cancellation; a highlight alone does not mean the gesture passed debounce. The route picker checks a source signature and shows preparation progress before yielding through cache work. The previous route remains active if loading a replacement fails. Track data goes in `.bin`, `<rtept>` instructions in `.nav`, and the signature in `.sha256`; due to the parser revision, older signatures are rebuilt. Navigation chooses the closest maneuver on the initial fix and advances forwards; the displayed distance is straight-line, not remaining road distance. **Ride** opens recorder and backlight controls. Saving a non-empty ride renames `routes/ride.gpx.part` to `routes/ride.gpx`; a failed rename leaves it available for retry.

## Hardware telemetry

The HTU21 is a hardware diagnostic, not a ride metric. `HTU21_SERIAL = True` (off by default) streams `HTU21 temp_c=23.72 humidity_rh=45.45` on the application serial console at the configured `HTU21_PERIOD_MS` interval (default 5 seconds). `HTU21_OSD = True` adds a small live readout at the right of the bottom strip, leaving reminders on the left. The OSD is enabled by default; for serial-only diagnostics enable serial and disable the OSD. Disable both to skip sensor initialization and polling. Missing reads are reported once per failure streak and the overlay clears until valid data returns. Samples are not added to GPX or written to flash. RGB LED controls and pin assignments are unchanged.

## GUI themes

Set `UI_THEME` in `firmware/esp32/src/settings.py` and restart. `dark` uses a black dashboard with white text and blue-gray buttons. `light` uses a white dashboard with dark text and pale blue-gray buttons. `debug` uses the dark palette plus four reference swatches below button labels, left to right: **red, green, blue, white**. Widget colors, selection highlights, map and elevation traces, and navigation arrow colors are defined in `firmware/esp32/src/theme.py`. Palettes use logical RGB565; the ST7796 driver handles SPI byte order. The owner verified the correct RGBW order on the physical panel after the driver fix.

## Deployment and development notes

From the repository root, run `bash tools/deploy/upload_run.sh --dry-run` to list the planned device destinations without touching the board. Run `bash tools/deploy/upload_run.sh --no-monitor` to upload with `python3`, `mpremote`, and a connected board; omit `--no-monitor` to start `picocom`. Use `--device` to override `/dev/ttyACM0`, or `--force` for a fresh filesystem. The first upload after the repository move does not reuse the old script's hash state, so it recopies the application once.

`tools/deploy/manifest.json` maps sources to their existing device paths. It does not install dependencies, reflash MicroPython, delete device files, or upload `ride.gpx` or `ride.gpx.part`. `tools/routes/prepare_routes.py` builds and reuses route caches in `build/route-cache/`. A real deployment fails before device access if host preparation fails. `--no-cache` is an explicit opt-out for tests; it does not remove existing device caches. Upload state lives under `build/deploy/`. The retained files in `experiments/` and `tests/fixtures/` are not deployed.

The BLE module imports `aioble` and `bluetooth` and expects an appropriate MicroPython build/packages **if enabled**. Its service UUID is `19b10000-e8f2-537e-4f6c-d104768a1214`; the writable GPS characteristic is `19b10001-e8f2-537e-4f6c-d104768a1214` with a 20-byte little-endian `<ffffI` payload (latitude, longitude, velocity, direction, counter). The GPS server remains inactive. The separate `ble_hr_client.py` loads `bluetooth`, `aioble-central` and `aioble-client` on demand. The target board previously imported both aioble components successfully; the manifest uploads application code, not aioble packages. `framebuf` and `neopixel` are used by the display and optional LED code respectively.

Desktop route helpers have no shared pinned requirements file. `gpx_downloader.py` needs `requests` and a locally supplied `keys.py` with `GH_API_KEY`; its current main block reads `route.json` rather than requesting a route. `route_gen.py` imports `requests`, `polyline`, `shapely`, `pyproj`, and `matplotlib`, and contains a placeholder ORS API key. Treat API responses and keys as local/private data. Its output is not directly the GPX expected by the firmware. A GraphHopper GPX export with `<trkpt>` and `<rtept>` elements is the relevant navigation format.

## When working on this project

- State the board and MicroPython image, PSRAM availability, serial port, and whether position updates come from real GNSS, simulation, or BLE.
- For startup/display faults, inspect `main.py`, `config.py`, `st7796_psram.py`, and serial output. For unchanging ride statistics, first check `settings.POSITION_SOURCE`, then GNSS fix quality, timer state, and the position-update path.
- For route faults, include the GPX path, whether it has `<rtept>` instructions, available device storage, and cache/serial messages. Cache paths use the device filesystem, not a desktop route-service cache.
- Avoid assuming optional hardware integrations are running merely because their drivers exist. Test behavior on the actual board when changing hardware-dependent code.

## GUI verification status

Run the host suite from the repository root: `python3 -B -m unittest discover -s tests/host -p 'test_*.py'`. It covers touch debounce and modality, cache build/cancel/repair, GNSS freshness, recorder failure/retry, and the display driver's glyph and SPI transfer paths with stubs. See [the device test handoff](DEVICE_TEST_HANDOFF.md) for hardware results. The RGBW order and display speed fix were verified on the board. The owner verified live HR, cycling zones, and connection through the sensor picker on the device.

### Connected-device checklist

1. Identify the port with `mpremote connect list`, confirm the ESP32-S3 PSRAM firmware, and back up any `routes/ride.gpx` or `.part` file before testing recording. Use `--force` only when intentionally replacing all deployable files; use `--no-monitor` when collecting logs separately.
2. Boot with `POSITION_SOURCE = "none"`. Check corner and edge targets, all labels, contrast, the three brightness levels, drag-off cancellation, and modal Back. If touch coordinates are off, sample the XPT2046 raw corners and tune `TOUCH_RAW_BOUNDS` and the orientation flags in `firmware/esp32/src/config.py`. Check gloved and damp-screen handling while stationary.
3. Open and cancel preparation for an uncached route. Verify a cached route, a track-only route, and a bad GPX; the previous route should survive failures. With `gpx_sim`, verify maneuver changes, end of simulation, and disabled recording.
4. With `gnss`, verify waiting, 0 km/h with a valid fix, real motion, fix loss/recovery, and recorder start/pause/stop/save. Download the saved GPX and inspect its points. Test a failed save without risking an existing ride.
5. Set `UI_PROFILE = True` for LCD-byte counts, SPI flush time, and **debounced** tap-to-LCD time. For physical release-to-feedback, use a video/touch trace and check the initial p95 target of 150 ms. Compare screen current at the same brightness before/after, and free heap before/after repeated route changes. Disable profiling afterwards.

Physical button events, charging UI, the BLE GPS server, SD mounting, and LED status remain deferred.

### Power management — hardware acceptance pending

`power_manager.py` runs from the touch task. In an idle session the backlight dims to 10% at 60 seconds and the ST7796 sleeps at 180 seconds. Tap once to restore the prior brightness; release before tapping a control. Screen standby suspends LCD transfers and HTU21 sampling. The XPT2046 stays powered and uses its active-low PENIRQ (GPIO 14). The app, timer and charger monitor continue running. UI metrics and HTU21 serial streaming default to off.

**Ride → Sleep** requests deep sleep. With GNSS or simulation configured, a loaded route, route preparation, a modal, HR activity, a paused timer, recording, unsaved points or a recorder error, this control only sleeps the display and automatic dim/off is suppressed. The elapsed timer starts at boot, so a running timer alone does not block deep sleep. **Deep sleep reboots the app, resetting elapsed time and other RAM state**; the brightness preset is retained in RTC memory. The charger hardware remains autonomous. Skipping GNSS UART setup does not power down a receiver wired to 3.3 V. No button wake is configured.

**Verified on the board:** Manual deep sleep recovered on the 15-second timer (wake reason `4`). Touch woke the board via GPIO 14 (reason `2`) before and after startup optimization. The owner confirmed idle dimming, screen standby and tap-to-resume. Startup speed is accepted for now; one software reset showed the startup message at 1.68 s and first dashboard frame at 5.02 s from `main.py` entry, not from a physical tap.

**Deferred — resume here.** Keep `SLEEP_FALLBACK_MS = 15_000` and `AUTO_DEEP_SLEEP_MS = 0` until reliability is verified.

1. With the faulty battery isolated and stable power, use `POSITION_SOURCE = "none"`, no route and a fresh dashboard. Run the first five consecutive **Ride → Sleep** cycles (not yet run). Wait three seconds each time, then tap once: center, top left, top right, bottom left, bottom right.
2. Extend to 20 cycles total. Record wake reason `2` versus timer fallback `4` for each. Check for immediate reboots, accidental actions, lost brightness settings and boot loops. Verify GPIO 14 stays high when released.
3. Check screen standby during recording, resume and confirm uninterrupted GPX data. Reopen HR after closing it and verify BLE reconnects.
4. **Only after reliable touch wake**, set `SLEEP_FALLBACK_MS = 0` for indefinite sleep. Optionally set `AUTO_DEEP_SLEEP_MS = 600_000` for automatic deep sleep after ten idle minutes (default `0`, disabled). Keep dim < display off < automatic deep sleep. Verify no unexpected wake overnight. Battery measurements remain deferred.

### BQ25185 hardware acceptance pending

**Monitor deployed; battery transitions still need verification.** The dashboard logged `idle_or_full` (1,1) with charger input powered and the faulty battery isolated. This is not a charge-completion test. A temporary GPIO probe saw STAT1/STAT2 (GPIO 4/5) at (1,1) for 150 unplugged samples and (1,0) for 201 consecutive powered samples after initial fluctuations. On disconnect the LED went out and the screen stayed on, but the probe was no longer running. The LED also flickered when the battery cable moved. The cause of the GPIO fluctuations is unconfirmed.

1. Repair and verify the intermittent battery connection before powered testing. Do not reproduce the fault by moving a live cable; use `tests/host/test_charger.py` for instability and recovery tests.
2. Passively monitor serial output without interrupting the dashboard. With ESP32 USB attached and charger input disconnected, expect one `idle_or_full` report (1,1).
3. With a battery that needs charging, connect charger input and check for `charging` (1,0). Disconnect input and verify return to `idle_or_full` (1,1). Record timestamps, raw pins and LED behavior. Check for no duplicate reports while stable and responsive touch/display throughout.
4. Charge completion and fault indications remain unverified on hardware. Do not infer a full battery from (1,1) alone.

### HR acceptance pending

- **Phone test passed:** The owner saw `0x2A37` notifications during standalone broadcast and Bike recording in nRF Connect. The observed advertised name is `Instinct 2X Tactical`; cycling zones are configured from the owner's 192 BPM max HR and 50/60/70/80/90% cutoffs. Disconnect the phone before connecting the ESP32.
- **Board status:** The configured Garmin connected and displayed BPM and the configured cycling zones. The owner confirmed that the in-panel **Connect** picker found and connected to the watch. It scans once per request and does not connect until a sensor is selected. Runtime selection is not written to flash; closing HR still stops its worker, and the HR extension can be disabled without importing it.
- The owner confirmed automatic reconnection after stopping and restarting watch broadcast without leaving HR. Check both themes and verify motion lock once GNSS is wired. For profiling, temporarily enable `UI_PROFILE` and compare SPI bytes, tap latency and warmed-up idle heap over 20 open/close cycles.

## License

[PolyForm Noncommercial License 1.0.0](../LICENSE).
