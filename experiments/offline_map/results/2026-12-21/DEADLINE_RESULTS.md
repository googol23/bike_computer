# Follow-up: visible-map deadlines, allocation jitter and UI scheduling

## Current result and scope

The latest two continuously visible-map 5 Hz replays each delivered all 360
samples with **zero deadline misses, zero superseded samples, zero scheduling
overruns and zero uncaught task errors**. Peaks were 159.948 and 190.931 ms.
The latter leaves only ~9 ms of a 200 ms period: this is **not** a production
real-time guarantee. One earlier otherwise optimized repeat missed by ~3 ms.
All intermediate successes and failures remain in Git, not discarded.

A 1 Hz run of the same ~500 m route, using native expansion/packed map/idle GC
but before the last UI-event coalescer, delivered all 72 samples with zero
misses and 168.667 ms peak. This distinction matters: the final event-gate
option has been hardware-tested at 5 Hz, not at 1 Hz.

These are finite physical ESP32-S3 tests with internal-flash map data,
240 MHz CPU, backlight initially 65, deployed dashboard, touch polling, timer,
speed/distance, instruction updates, configured sensor and charger tasks.
No physical taps or automatic panel actions occurred in the reported visible-
map runs. BLE dependencies were prepared but live-watch traffic was not active.
The clarified disconnect-on-leaving-HR policy is unchanged and not treated as
a new bug. No production firmware/settings or saved rides were written.

## Findings and changes

### Native RLE expansion (`--native-rle`, requires `--fast-arrows`)

The original arrow constructor still expanded runs with a Python loop over
every pixel. New `decode_rle_into` expands an RLE run using at most three C
framebuffer fill rectangles: a partial row, complete rows, and a final partial
row. It preserves the same file format, theme remapping, completeness and
bounds checks. Memory remains one decoded 32 KiB cache entry, not all signs.

`native-rle-parity.log` proves **byte-for-byte equality for all nine real
on-device sprites**, 32,768 bytes each, with the current theme. Original full
construct/decode times were 137–157 ms; native versions 29–46 ms. Host tests
also compare malformed/truncated/overflow RLE rejection and alternate theme
colors. This does not independently verify every future theme/asset on LCD.

### Explicit initial frame (`--prepare-ui`)

Cold timer/font/first instruction/map work exceeded the first 200 ms budget.
The harness now can paint the initial real dashboard/first map position before
starting replay deadlines, reporting `DASH_UI_PREPARE` duration and work
separately. Warm buffers persist; active render/transfer/map/decode counters
are reset afterward. It does not pretend cold initialization takes zero time.

Final 5 Hz preparation: BLE ~2.016 s plus UI ~0.677 s, in addition to normal
hardware/import/cache startup and GC calibration. Those phase times exclude
each other, but are **not a complete boot-time total**. The first map anchor is
loaded during preparation; active summaries therefore report 7 more loads,
8 total. Simulated timer starts after preparation. A real GNSS integration
needs its own ready/first-fix contract rather than blindly seeding a GPX fix.

### Collection jitter (`--idle-gc`, requires `--prepare-ui`)

Phase timings occasionally gained ~80–90 ms while heap usage dropped. The
experiment measures a startup GC duration, temporarily disables automatic GC,
and requests explicit collection only after 256 KiB net allocation growth
and sufficient measured replay slack (125% of worst observed GC cost + 20 ms).
Collection pauses are still synchronous and included in heartbeat delay.
Original GC enabled/disabled mode is restored on exit; a read-only device
check afterward confirmed `GC_ENABLED True`.

Final runs collected 8 times, ~649 ms total, ~81 ms peak, deferring 19/21 polls
rather than starting too close to a fix deadline. This supports collection
jitter as a contributor; it is not an allocator/CPU trace proving every earlier
outlier was GC. This finite, predictable replay policy is **not** a safe general
replacement for automatic GC in an indefinite production/BLE workload. Long
insufficient-slack periods could grow allocation; no production emergency-GC
or admission-control policy is implemented. An ~80 ms GC pause also still
blocks touch and must be considered in physical acceptance and power tests.

### Redundant route trace (`--packed-nav`, map packs only)

Timed legacy `_reload_visible_route` work measured ~46–50 ms, sometimes
~129–131 ms with allocation jitter. The pack already contains map and GPX
geometry, and its route widget's projection method was already a no-op.
The adapter now skips rebuilding the unused legacy local trace, while keeping
position/anchor/dirty bookkeeping. The existing NavigationWidget.update still
updates the separate NavigationStreamer and right-side instruction widget.

Peak on_gpx fell from ~55 ms with slack GC to ~6–10 ms in final 5 Hz runs.
This shortcut is only valid for this fixed, route-specific pre-rendered map;
it must not be used by the production trace widget or a future general map
renderer that needs those streamed points. Route switching remains disabled.

### Sensor hypothesis checked, not patched

The ~203 ms anchor miss occurred near periodic status/sensor work. Instrumented
I2C calls did **not** support blaming the sensor: 59–60 successful calls per
run, ~47 ms total, maximum ~1.0–1.4 ms, zero errors. The configured sensor task
remains enabled. Its bus wrapper is removed during cleanup.

### Nonurgent UI coalescing (`--coalesce-ui`)

Timer/status-only redraws close to the next replay fix can cause back-to-back
UI transfers and delay the fix. The last experimental event adapter defers
only nonurgent UI requests within a 100 ms window to merge with the upcoming
navigation frame. Pending fixes, accepted taps, active touch/press feedback
and completion bypass it; a new urgent request interrupts the wait through a
separate event. It does not alter the production UI loop, draw outside that
loop, or hold the SPI bus across an await.

This mechanism is tested as an event/wakeup policy and by hardware timing;
the exact preceding-frame cause of the earlier ~203 ms miss was not fully
traced, so no unique causal attribution is claimed. Final runs merged 42/45
nonurgent requests, reducing nonempty UI flushes from ~424 to 381. Pixel bytes
changed slightly with dirty-band coalescing; no guaranteed wire/power saving
factor is claimed. Production live-GNSS arrival timing is not predictable in
the same way as this replay, so this policy needs redesign/revalidation there.

## Actual measured progression (5 Hz, visible throughout)

All rows use ~500 m, 360 samples. These are sequential experimental stages,
not a statistically controlled factorial experiment. Startup boundaries differ
where explicitly indicated; missed samples are not silently excluded.

| Stage/log prefix | Visible deliveries | Misses | Superseded fixes | Peak delivery | Peak heartbeat delay |
| --- | ---: | ---: | ---: | ---: | ---: |
| remaining-baseline-visible | 358 | 5 | 2 | 491.648 ms | 415.387 ms |
| remaining-native-rle-visible | 360 | 3 (samples 0–2) | 0 | 371.873 ms | 295.393 ms |
| ready-native-rle-visible (initial frame prepared) | 360 | 2 | 0 | 283.174 ms | 253.552 ms |
| ready-idle-gc-visible | 360 | 1 | 0 | 205.806 ms | 153.481 ms |
| ready-packed-nav-visible | 360 | 1 | 0 | 203.098 ms | 154.170 ms |
| ready-sensor-profile-visible | 360 | 0 | 0 | 170.023 ms | 150.716 ms |
| ready-sensor-profile-repeat | 360 | 1 | 0 | 203.031 ms | 150.646 ms |
| ready-coalesced-visible | 360 | **0** | **0** | **159.948 ms** | 155.817 ms |
| ready-coalesced-repeat-visible | 360 | **0** | **0** | **190.931 ms** | 154.044 ms |

Final active-replay rows:
- elapsed 72.118 / 72.120 s, including the 100 ms finish drain;
- whole-UI draw wall 2,833.806 / 2,829.293 ms;
- whole-UI flush wall 8,482.627 / 8,504.985 ms;
- peak flush 71.300 / 62.423 ms;
- 15,208,932 / 15,222,318 LCD pixel bytes;
- 381 nonempty whole-UI flushes, not a panel scan-out refresh measurement;
- 7 active map loads ~375.5 ms total, peak ~55.9 ms;
- minimum sampled GC free 7,341,872 / 7,345,616 bytes (expandable GC capacity,
  not independent physical memory to add to IDF snapshots).

Read/flush/draw times are blocking wall times, **not CPU utilization**. Runtime
counters remain unavailable, and no supply-current/battery-life measurement
was performed. User-perceived touch acceptance with the newest native-RLE,
GC, trace bypass and event gate has not yet been performed.

## 1 Hz result

`ready-native-visible-1hz.log`: 72 fixes, all displayed, no hidden/superseded
samples, no replay/delivery misses or task errors; peak delivery 168.667 ms,
heartbeat delay 158.562 ms, flush 62.160 ms. UI preparation 676.054 ms, BLE
preparation 1,982.646 ms. Three explicit collections totalled 238.776 ms with
79.749 ms peak. 60 I2C calls, no errors. UI event gate not enabled in this run.

## Upload verification incident and recovery

The later 5 Hz upload passed writing/size checks but failed a 3,072-byte
base64 readback comparison and then lost raw REPL synchronization. The old
verified 1 Hz destination remained 517,184 bytes; the staged 5 Hz file was
519,488 bytes. **No benchmark ran against that unverified staging file.**

`upload_bench.py` now reads verification in 768-byte pieces (at most 1,024-byte
base64 responses), retains 3 KiB writes, reports mismatch offsets, and preserves
the primary error even if closing a desynchronized REPL fails. `--finish-staged`
reads every byte of the existing staging file before promoting it; it never
rewrites data and never promotes on mismatch. The same staged file subsequently
matched the host pack byte-for-byte, verified/promoted in **81.823 s**, without
new pack data writes. Exact transport/REPL failure cause remains unisolated;
this is not evidence that the earlier stored pack was corrupt. Failure and
recovery logs are retained. The final device pack is verified 5 Hz again.

## Validation and safe next step

29 host tests pass, including the actual reference decoder, GC thresholds/slack/
restore/failure behavior, packed-map bookkeeping, urgent render-event bypass
and new-tap wakeup, bounded LCD wire-byte parity, staged verification without
rewriting and primary-error preservation. Actual device sprite parity covered
all nine assets. Final GC top-level restoration guard is host-compiled/tested;
core mechanisms were exercised in the hardware runs above.

Production firmware, settings, saved rides and HR connection policy remain
unchanged. No network, heading rotation or rerouting. All code remains under
experiments/offline_map. Current device: verified long 5 Hz pack, finite test
ended, display static; reset restores ordinary production startup. A subsequent
read-only check confirmed GC enabled and ride.gpx still 162 bytes; this is not
full pre/post ride-content verification.

For the newest manual touch test (no scripted panel actions/input lock):

```sh
.venv/bin/python run_dashboard_bench.py --pack long-5hz.omap --fast-arrows \
  --native-rle --prepare-ble --fast-lcd --prepare-ui --idle-gc --packed-nav \
  --coalesce-ui --interactive --log results/2026-12-21/next-ready-touch.log
```

Allow the explicitly reported preparation phases before treating the dashboard
as ready. Test timer pause/resume and HR/Ride/Dashboard interactions, preferably
without Sleep. Then repeat longer journeys, wider maps, realistic BLE traffic,
SD access when available and power measurements. **Production integration is
still deferred pending review; two zero-miss runs are not sufficient acceptance.**
