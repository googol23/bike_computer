# Touch-stall diagnosis and experimental arrow optimization

## Confirmed bottleneck

Per-widget and arrow substage timing identified the deployed turn-arrow blit
as a major existing dashboard cost: **~830 ms per redraw**, with or without
the offline map. The original implementation assigns 128 rows into the large
LCD bytearray using Python slices. Changing touch polling cannot make that
synchronous copy responsive. The exact low-level cost of those assignments
was not profiled; no PSRAM or memmove mechanism is asserted as proven.

Initial diagnostic logs:

- `control-widget-profile-5hz.log`: production route-trace widget, not the map.
- `map-widget-profile-5hz.log`: experimental offline map.

Both had substantial physical touch interaction (12 and 8 accepted taps,
respectively), including panel changes. They are **not a clean aggregate A/B**.
Nevertheless, directly measured arrow-copy calls were 830–859 ms in the control
and 830–834 ms with the map. This demonstrates that the slow arrow path also
exists without the map. TURN_DESCRIPTION peak was ~13–15 ms in these runs;
it was not the main source of the ~1-second instruction redraws.

The no-map control retains an unused allocated map/replay buffer for harness
metadata but does not render/read map frames. It is not a minimal-production
heap or uninstrumented timing baseline. Other simulation, write guards and
profiling remain in place.

## Experimental change only

`fast_arrow.py` contains:

- `NativeArrow`: wraps pixels from the unchanged, deployed RLE decoder in a
  persistent RGB565 FrameBuffer, then uses display.blit / native C framebuf
  clipping instead of Python row-slice assignment.
- `OneArrowCache`: retains only the last decoded sprite, keyed by sign,
  dimensions, theme signature and display identity. It drops the old entry
  before decoding a replacement and never reuses stale pixels after failure.

The harness opt-in is `--fast-arrows`. No production arrow, display, app,
settings or main file is changed. The deployed decoder remains authoritative
for file validation, theme colors and pixel contents. One retained 128×128
RGB565 arrow costs 32,768 bytes plus small wrappers/framebuffer metadata;
this is deliberately bounded, not an all-sign cache. New signs still incur
~140–154 ms decode work. The native copy avoids large transient row slices;
payload sent to LCD is not reduced by this change.

## Paired 5 Hz hardware comparison

Logs `arrow-baseline-5hz.log` and `arrow-native-cache-5hz.log`: same ~500 m,
360-sample, 8-anchor pack in internal flash, CPU 240 MHz, initial brightness 65,
automated panel occlusion/reopen, unchanged profiler and configured tasks.
**Zero physical taps in both logs.** One baseline and one optimized run only;
no statistical distribution or CPU/power measurement is claimed.

| Metric                                            |            Baseline | Native copy + one-entry cache |
| ------------------------------------------------- | ------------------: | ----------------------------: |
| Total arrow blit wall time (6 calls)              |        4,982.161 ms |                     29.256 ms |
| Peak arrow blit                                   |          831.540 ms |                      5.047 ms |
| Arrow decodes / cache hits                        |               6 / 0 |                         5 / 1 |
| Total decode wall time                            |          852.586 ms |                    713.773 ms |
| Whole-UI draw wall time                           |        9,135.783 ms |                  3,932.745 ms |
| Peak turn-panel render                            |        1,060.684 ms |                    235.981 ms |
| Peak instruction-description render               |           15.469 ms |                     15.477 ms |
| Peak map-delivery latency                         |        1,313.495 ms |                    493.850 ms |
| Peak 20 ms heartbeat delay                        |        1,241.883 ms |                    422.009 ms |
| Replay scheduling overruns                        |                   6 |                             2 |
| Coalesced samples                                 |                   6 |                             2 |
| Visible map deliveries                            |                 352 |                           356 |
| Hidden deliveries                                 |                   2 |                             2 |
| Visible delivery misses                           |                   6 |                             8 |
| Whole-UI LCD pixel bytes                          |          15,699,462 |                    15,773,852 |
| Peak whole-UI flush                               |          127.756 ms |                    130.286 ms |
| Total elapsed                                     |            77.575 s |                      72.845 s |
| Uncaught task errors                              |                   0 |                             0 |
| GC allocated before / after explicit GC snapshots | 562,816 / 593,776 B |           562,816 / 626,688 B |

Arrow copy is about **165× faster**, with equivalent intended pixel data and
clipping. The extra ~32.9 KiB retained allocation is consistent with the bounded
cache. Full physical visual equivalence still requires user observation.
Whole-UI draw wall time fell ~57%; these are wall timings, **not CPU load**.
The map read/draw totals were essentially unchanged (~433 ms reads and ~601 ms
draw over all anchors/updates), isolating the improvement away from map logic.

**Deadline acceptance still fails.** Faster execution reduces coalescing, so
more samples reach the display; raw delivery-miss counts are not monotonic
with better responsiveness and must be considered with coalesced updates.
Optimized late samples include startup, new arrow decodes, panel reopening,
anchor transitions and one subsequent sample delayed by preceding work.
Eight misses and a 494 ms peak still exceed the 200 ms target. No physical
touch acceptance is claimed for this paired test. Live-HR-associated stalls
from the earlier interactive run remain a separate unresolved issue.

## Scripted panel switch clarified

The user observed Ride appear briefly, at approximately 35 s in one pass and
26 s in another. Both paired logs explicitly contain `PANEL_TEST Ride` then
`PANEL_TEST Dashboard` and zero accepted taps: this was intentional occlusion
exercise, **not a phantom touch**. It triggers at sample 120, nominally 24 s
into 5 Hz replay, then returns at sample 122. Blocking work and different
stopwatch/startup reference points affect perceived time. Those old events
were not timestamped, so exact reported seconds cannot be reconstructed.

To prevent surprise, the runner now defaults to **manual panel switching**.
`--interactive` is retained as a compatible spelling of this default.
Automatic Ride/Dashboard switching requires explicit `--panel-test`; it is
mutually exclusive with `--interactive`. Future scripted events include origin,
sample index and elapsed milliseconds. This CLI/logging change is host-tested;
no new automatic run was started after the user's report.

## Optimized physical touchscreen retest

`optimized-touch-5hz.log`: latest harness with `--fast-arrows --interactive`.
No PANEL_TEST events occurred; all panel changes were physical accepted taps.
13 accepted taps produced 13 subsequent nonempty flushes, with no pending or
coalesced taps at completion. This is accepted-tap-to-next-flush latency, not
finger-contact latency or proof that no physical contacts were missed.

| Action                  | Accepted taps | Tap-to-next-flush   |
| ----------------------- | ------------: | ------------------- |
| Open HR                 |             1 | 143.188 ms          |
| HR Connect              |             1 | 117.005 ms          |
| HR Rescan               |             2 | 117.540, 132.455 ms |
| HR Back                 |             1 | 470.182 ms          |
| Return from HR to map   |             1 | 390.850 ms          |
| Open Ride               |             1 | 211.343 ms          |
| Brightness              |             5 | 174.867–262.948 ms  |
| Return from Ride to map |             1 | **157.027 ms**      |

Ride-to-map response is much shorter than the previous ~1,260–1,269 ms
observations. This is one action in a different interactive sequence, not a
statistical controlled tap comparison. Timer pause/resume was not exercised:
all logged timer_paused values were False and no timer target was logged.
HR scan controls were exercised but no successful watch connection or received
HR measurements were established by the log.

Elapsed 75.288 s, 360 replay samples: 101 visible map deliveries, 254 hidden,
5 coalesced, 1 visible delivery miss (startup), 5 replay scheduling overruns,
and zero uncaught task errors. Much of the replay occurred while HR or Ride
covered the map, so this is not evidence of one-miss performance with the map
continuously visible. Five anchors loaded; peak read 61.032 ms. Two arrow
decodes and two cache hits; peak native arrow blit 5.017 ms.

Remaining issues: peak heartbeat delay **1,967.804 ms**, first reported after
HR opening; peak whole-UI flush **417.203 ms**, first reported around HR Back;
worst map delivery 523.227 ms. These timings identify unresolved responsiveness
limits but do not isolate BLE startup, scanning, panel rendering or SPI as
causes. Brightness changed to 100/30/65 and ended at 30, so no equal-brightness
power comparison is possible. No power or CPU utilization was measured.
No production file or saved ride writes were performed by the harness. The
finite test ended normally with a static display. User feedback on perceived
improvement is pending; overall touch acceptance remains open, not passed.

## Validation and next gates

12 host tests pass, including native-copy pixel/dirty-region parity against
the actual deployed reference algorithm for normal, negative, edge and fully
offscreen positions (host framebuffer model), cache invalidation for sign,
size/theme/display and decode failure, write guards and source configuration.
Both physical baseline/optimized runs completed. The subsequent physical
interactive run also verified manual-only switching with the current runner;
new timestamped scripted-event output itself has not been rerun on device.

Reproduce the previous automated pair by explicitly adding `--panel-test`:

```sh
.venv/bin/python run_dashboard_bench.py --pack long-5hz.omap --panel-test \
  --log results/2026-12-21/next-baseline.log
.venv/bin/python run_dashboard_bench.py --pack long-5hz.omap --panel-test \
  --fast-arrows --log results/2026-12-21/next-native.log
```

For user touch testing omit `--panel-test`, retain `--fast-arrows`, and use a
new log path. Recording/route switching remain disabled. The run is finite;
reset restores normal firmware. Next priorities: physical touch reacceptance,
bounded preparation of new-sign decoding outside urgent rendering, remaining
flash+LCD budget and HR/task startup stalls, then 1 Hz optimized and repeated
longer runs. SD, CPU utilization and electrical power remain unmeasured.
Production integration is still blocked pending review.
