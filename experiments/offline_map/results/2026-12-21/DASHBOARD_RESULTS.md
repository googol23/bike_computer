# Full-dashboard offline map simulation

## Current status

Experimental in-memory dashboard test completed on the connected ESP32-S3 at
1 Hz and 5 Hz. **Integration performance fails the desired deadline goal.**
The isolated benchmark's zero-miss result does not generalize to the dashboard.
Production files/settings and saved rides were not written. CPU utilization,
power consumption and visual/touch acceptance remain unverified.

## What the user sees and what runs

The harness executes deployed `main.py` startup, with AppManager temporarily
subclassed in RAM. The offline map replaces only the left navigation subwidget
at (5,174), 155×208. Speed, elapsed timer, distance, GPS/recording status,
right-side navigation instructions/arrows, controls and reminder footer remain.
Runtime status says Simulation, fixes follow the saved
arheilgen_to_ludwigsturm.gpx at 25 km/h, and the same distance sampling used by
the frame pack supplies map markers. Map and replay table are from internal
flash. No SD card, live GNSS/UART or automatic rerouting is involved.

The deployed UI render/flush, touch polling, timer/status/reminder, charger and
configured sensor coroutines run concurrently. Logs confirm one sensor object
and touch enabled, not successful physical touch input or sensor accuracy.
HR controls remain present but a live HR connection was not exercised. Route
switching is deliberately disabled because the map pack is specific to one
route. Recorder controls are disabled and builtins.open plus an OS-reference
proxy reject writes/rename/remove/mkdir/rmdir. This guard covers the application
filesystem APIs used here; it is not an OS-level read-only mount/security
sandbox. Each run is finite. Reset restores unmodified production startup.

At one-third of replay, the harness selects Ride for two samples then returns
to Dashboard through the real panel selector (2 s at 1 Hz, 0.4 s at 5 Hz).
Reopening forces a complete map redraw, not marker-only restoration over an
occluding panel. Attribution is drawn in the map viewport, adding some traffic
relative to the isolated benchmark. User-reported visual correctness is still
needed; the agent has no camera/screenshot of the LCD.

## Method and interpretation

1 Hz pack: 8 frames, 72 samples, 517,184 verified bytes, nominal 72 s replay.
5 Hz pack: 8 frames, 360 samples, 519,488 verified bytes, nominal 72 s replay.
Both are approximately 500 m. Deployed CPU is 240 MHz, initial brightness 65,
external supply reported by user. No new brownout appeared in these logs.

`DASH_SAMPLE` reports every ~5 s. A 20 ms asyncio heartbeat samples heap and
maximum scheduling delay. Render and flush wrappers run inside the sole
production UI loop. Delivery time is nominal sample due time through completed
UI flush with that map sample painted. `delivery_misses` counts visible
samples delivered after one replay period, including startup; `coalesced`
counts pending samples superseded before delivery. Hidden samples during panel
occlusion are counted separately, not silently counted as visible successes.
These are not equivalent to the isolated benchmark's per-loop deadline metric.
The replay resets its schedule after an overrun instead of bursting catch-up.
All instrumentation/logging adds overhead. No latency percentile distribution
or true instantaneous heap minimum is claimed.

FreeRTOS runtime statistics remain unavailable. UI draw time includes map
reads and other blocking work; it is **not CPU busy time**. Heartbeat delay
shows cooperative scheduler unavailability, not measured physical touch lag.
No electrical power/battery-life measurement was performed.

## Actual measurements

| Metric                                    | Dashboard 1 Hz | Dashboard 5 Hz | Profiled repeat 5 Hz |
| ----------------------------------------- | -------------: | -------------: | -------------------: |
| Elapsed from scheduling through finish    |       72.579 s |       77.551 s |             77.438 s |
| Replay samples                            |             72 |            360 |                  360 |
| Visible map deliveries                    |             70 |            352 |                  352 |
| Hidden deliveries (Ride panel)            |              2 |              2 |                    2 |
| Coalesced samples                         |              0 |              6 |                    6 |
| Visible delivery misses                   |              7 |              7 |                    8 |
| Replay scheduling overruns                |              0 |              6 |                    6 |
| Worst map-delivery latency                |   1,565.351 ms |   1,351.183 ms |         1,303.202 ms |
| Worst heartbeat scheduling delay          |   1,226.907 ms |   1,267.501 ms |         1,231.475 ms |
| Nonempty whole-UI flushes                 |            144 |            422 |                  420 |
| Whole-UI LCD pixel bytes                  |      5,490,736 |     15,779,706 |           15,672,542 |
| Whole-UI draw wall time                   |   8,547.643 ms |   9,003.335 ms |         8,927.911 ms |
| Whole-UI flush wall time                  |   4,770.477 ms |  13,729.164 ms |        14,077.470 ms |
| Peak whole-UI flush                       |     129.220 ms |     145.464 ms |           177.015 ms |
| Map loads, including initial              |              8 |              8 |                    8 |
| Total map flash-read wall time            |     419.495 ms |     429.411 ms |           429.412 ms |
| Peak map flash read                       |      55.490 ms |      56.768 ms |            56.774 ms |
| Total map draw wall time (excludes reads) |     191.397 ms |     602.568 ms |           597.402 ms |
| Peak on_gpx callback                      |     124.012 ms |      75.580 ms |            75.488 ms |
| Minimum sampled GC free                   |    6,950,768 B |    7,209,536 B |          7,210,288 B |
| Uncaught task errors                      |              0 |              0 |                    0 |

The 1 Hz run used the original task-launching arrangement; the final harness
explicitly owns/cancels every task before releasing write guards. Profiled
5 Hz additionally wraps ArrowSprites construction. Do not treat the small
run-to-run miss-count difference as a regression or statistical significance.

GC allocated snapshots (after explicit collection): 1 Hz 537,344 -> 567,984 B;
5 Hz 554,592 -> 585,360 B; profiled repeat 555,440 -> 586,464 B. These snapshots
include startup-to-live lazy widget/font/cache state and running tasks, before
final resource cleanup. They do not prove a leak. Different expandable GC
capacity explains why comparing absolute free heap across boots can mislead.
Saved ride size was 162 bytes before and after the dashboard runs; full
pre/post content identity was not independently checked. Writes were guarded.

## Findings and next diagnostic priorities

- Approximately 1-second **whole-UI drawing** stalls recur at instruction or
  panel redraws, not just at initial map loading. In the profiled 5 Hz run,
  slow samples 0, 2, 114, 122, 227 and 233 coincide with arrow construction.
- Arrow construction/decode took 138.433–153.731 ms, six calls totalling
  851.126 ms. Surrounding UI draws took roughly 991–1,135 ms. Construction
  therefore explains only part of those stalls. Profile arrow blitting,
  instruction text layout/glyph rendering and panel clearing independently
  before attributing the remainder or changing production code.
- Full-dashboard traffic is much larger than marker-only traffic because speed,
  timer, distance, instructions, status, metrics and panel redraws share dirty
  display bands. At 5 Hz a 177 ms flush leaves little of a 200 ms period.
  Profile dirty-band merging across map/right panel and changing text fields.
- 8 anchor reads over each replay validate repeated loads rather than the
  single transition in the earlier short test. Flash-read peaks are ~57 ms;
  SD remains unmeasured and could change the budget substantially.
- Heartbeat stalls over 1 s indicate potential touch responsiveness problems.
  Actual tap-to-LCD latency and input loss require physical interaction tests.
- Next: bounded instruction sprite/text caching or improved blitting in a
  separate experimental patch, paired dashboard baseline/optimized runs; then
  live touch, reminder, sensor and optional HR interactions. Do not integrate
  the map into production until deadline/visual acceptance is reviewed.

## Reproduction

From experiments/offline_map, prepare packs using pack.py at 25 km/h, width
155, zoom 16, distance 500, period 1000 or 200. Upload with upload_bench.py
under a host Python that has mpremote 0.4. Allow **240 seconds** for each long
pack upload plus full readback: observed 157.911/159.193 seconds total.
Then, with the offline-map venv Python (Pillow needed for GPX/pack validation):

```sh
.venv/bin/python run_dashboard_bench.py --pack long-5hz.omap \
  --log results/2026-12-21/dashboard-next-5hz.log
```

The runner derives finite replay duration + 90 seconds of setup allowance,
validates pack dimensions/size and relative projected sample alignment to the
fixed GPX, and sends a temporary host script with mpremote. It creates no
firmware file on the device. Log paths must be new (exclusive creation).
Pack format v1 does not store global anchor origins/route identity: use only
the specified GPX and freshly verified matching pack, not a translated route
that happens to have the same relative pixels. No internet is used.

## Repeat requested for user observation

`dashboard-5hz-observed-repeat.log` records a further complete run of the same
profiled harness after the user requested another opportunity to watch it.
Elapsed 77.428 s, 360 samples, 352 visible map deliveries, 2 hidden deliveries,
6 coalesced updates, 7 delivery misses, 6 replay scheduling overruns, zero
uncaught task errors. Peak delivery latency 1,303.203 ms, heartbeat delay
1,231.479 ms, whole-UI flush 197.023 ms, map flash read 56.784 ms. Both automatic
panel transitions ran. After observing this repeat, the user reported: "it
ran ok. I did not test touch". Record this as a positive general visual
observation, not a detailed map-alignment/trails/flicker acceptance checklist.
Physical touch interaction remains explicitly untested. This observation does
not override the measured deadline misses or clear production integration.
The finite test ended normally and the display remains static until reset or
a new run. No firmware or ride writes were performed by the harness.

## Interactive touchscreen run

`dashboard-5hz-touch.log`: finite 5 Hz run with `--interactive`, automatic
panel switching disabled. The user physically operated the screen. The harness
logs accepted target taps and state after each handler, then measures through
the next nonempty LCD flush. This is **accepted-tap-to-next-flush latency**,
not finger-contact-to-photon timing: it omits polling/debounce/queue delay before
acceptance, and does not prove a specific feedback pixel reached the panel.
Ignored or missed physical contacts cannot be counted without an independent
input reference. Nine accepted taps had nine subsequent flushes, with no tap
coalescing or pending tap at completion.

| Target/action                  | Accepted taps | Tap-to-next-flush latency             |
| ------------------------------ | ------------: | ------------------------------------- |
| HR toggle                      |             1 | 143.617 ms                            |
| Ride open                      |             2 | 293.026, 194.686 ms                   |
| Dashboard return (Ride toggle) |             2 | **1,260.495, 1,268.796 ms**           |
| Brightness                     |             4 | 208.581, 190.649, 191.913, 176.453 ms |

Logs confirm brightness 65 -> 100 -> 30 -> 65 -> 100. No timer-target tap was
logged; timer pause/resume is still untested. HR panel opening is exercised,
but there is no evidence here of a successful watch connection or received HR
measurements. The 2,172.476 ms heartbeat maximum appeared after HR selection;
causality within BLE/panel/other work has not been isolated.

Elapsed 80.068 s, 360 replay samples: 116 visible deliveries, 237 hidden,
7 coalesced, 4 visible delivery misses, 7 replay scheduling overruns, and zero
uncaught task errors. Worst map-delivery latency 1,341.175 ms; peak LCD flush
144.999 ms; 10,802,160 whole-UI pixel bytes. Only five anchors were loaded
because the map was hidden for much of the run. These figures are not a fair
map-performance comparison to runs with the map visible throughout. Brightness
changes also invalidate any equal-brightness power comparison (none measured).
GC allocated snapshots were 556,448 -> 610,368 bytes, including newly opened
panels; this is not evidence by itself of a leak.

BQ25185 emitted transitions to `unstable` during the run, including near
brightness changes. No brownout or uncaught task error was logged; charger
status is not a rail-voltage/current measurement and does not establish a
power fault or a causal link to brightness. Preserve this observation for a
separate hardware investigation if it recurs.

No production files were deployed and ride writes remained blocked. The finite
test ended normally. The user subsequently reported: "touch was significantly
delayed". **Touch responsiveness acceptance: failed.** This corroborates the
measured return-to-dashboard latency, but does not identify which contacts were
delayed or establish a precise finger-contact latency. No ignored-tap count was
reported. Production integration remains blocked. Next diagnostic work should
profile whole-UI rendering by widget and arrow blitting/text layout separately,
then compare the unchanged dashboard without the map against the map harness
to distinguish existing dashboard costs from map-induced contention. Do not
assume that changing touch polling intervals will fix synchronous UI stalls.
To reproduce, append `--interactive` to the runner command above and use a new
log filename. Plan panel/brightness taps while the simulation is running; avoid
Sleep. Recording and route switching remain disabled.

## Retained earlier continuation artifacts

`restore-reference-5hz.log` versus `restore-scratch-5hz.log`: paired isolated
cached-mode run of the same small 73-sample pack. Both sent 81,376 pixel bytes,
with zero isolated deadline misses. Original Python row restore accumulated
5,734.469 ms draw / 41.438% active wall; scratch restore accumulated 46.144 ms
draw / 2.453% active wall. Logged ordinary moved-marker draw was ~88–93 ms
versus ~0.58 ms. This improvement is real in this setup but does not solve the
separate whole-dashboard stalls. No power or CPU-utilization claim follows.

`long-flash-1hz.log` is the user-interrupted isolated longer test. It contains
only the idle summary, not a completed full/cached comparison. Do not use it as
a successful all-mode long benchmark. `dashboard-1hz.log` is the initial harness
failure before display startup: native os functions could not be reassigned.
The proxy-based guard fixed that compatibility issue; successful retry logs
and host guard tests are retained.
