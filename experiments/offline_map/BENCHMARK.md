# ESP32-S3 offline map benchmark

The isolated `device_bench.py` runs on the real device with its deployed config and ST7796
driver. It is not the production dashboard: it uses the real 320×480 LCD,
the existing 155×208 map rectangle (or optional 310×208), a fixed GNSS replay,
and identical backlight and CPU frequency between modes. It does not import
or replace main.py or app.py. No GNSS, BLE, touch polling or sensors run.
Reset to resume normal firmware.

## Full-dashboard coexistence test

See [DASHBOARD_RESULTS.md](results/2026-12-21/DASHBOARD_RESULTS.md) for completed
~500 m simulations with deployed dashboard startup, map, turn information,
timer, speed/distance, touch polling, charger and configured sensor task.
The map is substituted in RAM only; production files are not deployed/changed.
Recording and filesystem mutations are blocked. The runner is
`run_dashboard_bench.py`; it requires a matching, verified 25 km/h narrow pack.

**Latest:** [DEADLINE_RESULTS.md](results/2026-12-21/DEADLINE_RESULTS.md)
records two continuously visible-map 5 Hz runs with all 360 fixes delivered,
zero missed deadlines/dropped fixes/task errors and 160/191 ms peak delivery.
An optimized 1 Hz run also had zero misses (before the final UI event gate).
Earlier borderline/failing runs remain documented. Cold BLE/UI preparation is
reported separately, not silently counted as zero-cost startup. Newest options
are `--native-rle --prepare-ui --idle-gc --packed-nav --coalesce-ui` in addition
to the earlier optimizations. See the report for their finite-replay-only
limitations, measured startup and GC costs, and required physical reacceptance.
Production integration remains deferred; these short runs are not guarantees.

Historical progression: original full-dashboard runs missed deadlines at both
1 Hz and 5 Hz; the user confirmed significantly delayed physical touch.
See [ARROW_RESULTS.md](results/2026-12-21/ARROW_RESULTS.md): profiling confirmed
~830 ms turn-arrow copying even without the map. Experimental `--fast-arrows`
(native copy + bounded cache) reduced peak arrow copying to ~5 ms and peak
5 Hz map delivery from ~1.31 s to ~0.49 s, but that stage still missed deadlines.
See [HR_STALL_RESULTS.md](results/2026-12-21/HR_STALL_RESULTS.md) for subsequent
fixes: cold BLE dependency work is prepared before replay (`--prepare-ble`),
and packed 16-row transfers (`--fast-lcd`) cut accumulated flush wall time by
~58% in controlled runs using 10 KiB scratch. First scripted HR opening fell
from ~2.24 s to ~171 ms, but ~0.4 s stalls and deadline misses remained at
that stage. Preparation itself takes ~1.94 s and is not included in replay metrics.
A watch connection was subsequently user-confirmed. Newest-option physical
touch acceptance, sustained live HR traffic, power and SD remain outstanding.

The runner now defaults to manual panel switching. Automatic Ride/Dashboard
occlusion testing requires explicit `--panel-test`; it is not a phantom touch.
`--interactive` remains a compatible spelling of manual mode. `--hr-test`
separately opts into scripted HR/scan actions; `--lock-input` intentionally
ignores physical controls and is allowed only with that HR diagnostic.
Neither flag belongs in a physical acceptance test. For a manual run:

```sh
.venv/bin/python run_dashboard_bench.py --pack long-5hz.omap --fast-arrows \
  --native-rle --prepare-ble --fast-lcd --prepare-ui --idle-gc --packed-nav \
  --coalesce-ui --log results/2026-12-21/next-touch-test.log
```

This runs a finite simulation and then leaves a static display. No new run
starts just by reading this command.

## Isolated physical-device results

See [completed flash results](results/2026-12-21/FLASH_RESULTS.md) and
[attempt history](results/2026-12-21/RESULTS.md). Verified internal-flash uploads
and idle/full/cached runs completed at 1 Hz and 5 Hz with zero missed deadlines
in short ~100 m tests. The SD slot is empty; these are not SD measurements.
Runtime CPU statistics are unavailable. No power or visual acceptance claim
is made, and no production integration is approved.

For the installed mpremote 0.4 host package, the experimental uploader avoids
256-byte escaped-literal copy overhead and verifies every uploaded byte:

```sh
# From experiments/offline_map; allow at least 120 seconds on the host.
python3 upload_bench.py bench-1hz.omap --device /dev/ttyACM0
```

This only targets `/_offline_bench.omap`, stages under `.upload`, and caps input
at 512 KiB. Failed verification does not replace the previous destination.
Use the existing flash fallback below with PACK_PATH set locally to
`/_offline_bench.omap`; keep upload and benchmark time budgets separate.
Run `python -m unittest -v test_bench test_upload_bench` for host validation.

## Design

For this first hardware study, trade SD storage for low CPU and heap usage.
The desktop composites OSM tiles and the GPX route once per map anchor
(70 m maximum, or sooner if the marker approaches an edge). Each anchor is a
raw little-endian RGB565 image. The pack also contains one compact 8-byte
marker sample per simulated GNSS update. The ESP32 reads the background
straight into one reusable bytearray, blits via the existing C framebuf
implementation, and restores just the previous 11×11 marker rectangle on
most updates (using dirty bands in the existing display driver). No PNG
decoder, per-pixel Python rendering, GIS or floating-point projection on
device. The 155×208 background is 64,480 bytes; the 310×208 version is
128,960 bytes. Frames and file offsets are 512-byte aligned for SD reads
(64,512 or 129,024 allocated bytes, respectively). This is in addition to the existing 307,200-byte LCD framebuffer
and replay table. At 70 m anchors the narrow pack costs roughly 0.88 MiB/km
per zoom, potentially more when extra edge anchors are necessary.

This is a route-specific proof of concept, not a general tile navigator.
Real GNSS-to-anchor selection, off-route handling, current dashboard and
sensor integration still need testing. It deliberately omits rotation and
rerouting. Pre-rendered frames can provide the minimum-work benchmark; later
compare a general tile cache before choosing the production storage format.

## 1. Prepare on desktop

From the repository root:

```sh
git pull
cd experiments/offline_map
source .venv/bin/activate
python pack.py --route ../../routes/samples/arheilgen_to_ludwigsturm.gpx \
    --tiles tiles --zoom 16 --distance 500 --output offline_map.omap
python -m unittest -v test_bench
```

This reuses the already-generated RGB565 tiles from sim.py. If missing,
run the preparation command in README.md first. Default replay is 25 km/h,
1 Hz, 500 m (about 72 seconds per mode). Use --distance 0 for the complete
single-segment track, --width 310 to test the wider map, or --period 200 to
test 5 Hz. Repack separately for each zoom. Files are read-only on the device.
Host pack generation also succeeded with existing local map tiles and a saved
GPX during the physical-device attempts linked above; short internal-flash
replays completed. Tile provenance and visible alignment still need verification.

## 2. Run on ESP32 (SD preferred)

Use a known-good compatible FAT SD card, and copy offline_map.omap to the
card root on your computer. Safely eject it and insert it into the device
while powered off. No formatting is required or performed by the script.
Close any serial monitor. Wake the device before connecting. From
experiments/offline_map (adjust /dev/ttyACM0 to your real device):

```sh
# Install mpremote in the host venv if needed.
pip install mpremote
# Copy the existing experimental SD driver under a unique temporary name.
mpremote connect /dev/ttyACM0 soft-reset fs cp ../esp32/sdcard/sdcard.py :/_offline_map_sdcard.py
# Interrupt the dashboard, clear the Python heap and run the standalone script.
mpremote connect /dev/ttyACM0 soft-reset run device_bench.py | tee benchmark-z16.log
```

The driver and script are separate from the deployed firmware. The shared
SPI bus is explicitly set to SD_BAUD (initially 1.32 MHz) before SD reads;
the display driver restores the display's 40 MHz before flushing. The SD
mount is read-only. The SD driver has not been validated in this setup.
If mounting fails, stop and send the traceback; do not format the card or
increase the clock until basic operation is verified.

If you do not have an SD card, use a small pack instead (e.g. --distance 100);
check free device flash first with
mpremote exec "import os; print(os.statvfs('/'))", copy the pack using
mpremote fs cp offline_map.omap :/offline_map.omap, and set the local
device_bench.py PACK_PATH to "/offline_map.omap". This measures internal
flash, not SD performance. Do not copy any large packs to flash.

After the benchmark, reset the board (EN/reset button). To remove the
temporary SD driver once you finish testing, use mpremote fs rm
:/_offline_map_sdcard.py. No production firmware file or saved ride is
overwritten. The benchmark turns off the backlight on exit; reset
restores the regular interface.

## 3. What to collect

The serial output has three phases, each replaying the same number of
samples at the same interval:

- idle: static map, no per-fix drawing or display transfer (after initial frame).
- full: every sample redraws and transfers the map viewport, reading from
  disk only when the anchor changes.
- cached: same anchor loads, but marker-only restore/transfer between them.

SAMPLE columns: mode, index, SD/file read us, draw us, LCD flush us,
total active us, LCD pixel-data bytes, sampled GC free bytes.

SUMMARY includes replay `update_hz`, nonempty LCD `lcd_refreshes` and
`lcd_refresh_hz` (excluding setup), the elapsed time, total and peak times, map loads,
deadline misses, total transmitted LCD payload, and minimum sampled free
Python heap. MEM prints GC allocated/free, MicroPython memory details and
ESP-IDF heap-region snapshots when supported. GC values are sampled, not
true instantaneous minima, and IDF heap regions must not simply be added to
GC heap values. TASKS prints real FreeRTOS runtime snapshots if the firmware
exposes them; some builds do not enable runtime counters. Active wall-time
percentage includes synchronous SPI/SD waits, so it is **not CPU load**.
Do not infer CPU utilization or battery current directly from that number.

For later power estimation run one mode at a time (edit MODES in the local
script, e.g. ("cached",)) with LOG_EVERY=0, identical brightness and CPU Hz,
and record average supply current over the START to SUMMARY interval with
a suitable inline power meter at the device supply (not just software timing).
Compare idle/full/cached and separately measure normal firmware under the
same peripheral conditions. Average power is supply voltage × average
current; battery estimates need battery-side energy and regulator losses.

Send the complete log and report whether the on-device map is visibly
correct, any flicker or marker trails, SD card model, and power instrument
if available. First target: zero missed 1 Hz deadlines, no corrupted tiles,
no growing heap allocation after collection, and substantially lower LCD
payload for cached mode than full. Then test 5 Hz / longer journeys and
compare with the production workload before changing firmware.
