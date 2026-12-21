# Remaining HR stall origins and experimental fixes

## Status

The user reported that native-arrow touch testing was better but still agreed
with the identified stalls. Targeted phase profiling now identifies two cold
HR dependency loads and substantial row-transfer overhead. Experimental fixes
were tested on the physical ESP32-S3. **Overall 5 Hz deadline/touch acceptance
is not yet passed.** No production firmware/settings or saved rides were
written. The SD slot is empty; all packs remain in internal flash.

## Origins measured, not inferred from symptoms

1. First deployed `_load_ble()` call in the active HR worker: **1,690.557 ms**;
   subsequent calls **63–71 ms**. This is synchronous dependency loading, not
   time spent asynchronously scanning. It directly blocks touch polling.
2. A separate cold `aioble.security` import is reached at first controller
   activation, even after the above loader has run. A focused read-only
   diagnostic measured **233.755 ms** importing it, **20.910 ms** reading saved
   BLE state, and **39.054 ms** ensuring the controller active once imports
   were ready. The controller was disabled afterward. No saved state contents
   were logged and no pairing/security behavior was removed or weakened.
3. LCD region profiling counted over **31,000 pixel-write calls** in a 72 s
   scripted run, primarily partial-width dirty regions sent row by row. SPI
   reconfiguration was only ~1 ms peak; measured native controller active/on
   calls were ~19–21 ms and gap_scan commands <1 ms in these runs. This does
   not characterize all BLE connect/IRQ workloads or prove live HR behavior.
4. The earlier **417 ms** physical-run LCD flush was not reproduced exactly
   in the new controlled scripts. Other outliers remain. Do not claim its
   unique cause is conclusively identified.

Raw logs: `hr-phase-baseline-5hz.log`, `hr-phase-prepared-5hz.log`,
`hr-dependency-subphases.log` and the locked-input comparisons below.

## Experimental implementation

### `hr_probe.py` / `--prepare-ble`

Prepares BLE dependencies before the replay/UI is interactive, displaying
`Preparing HR test...`. It memoizes the successful `_load_ble` result and
preimports the optional security module. A runtime adapter reuses that module
reference instead of importing it again at activation. Saved BLE state is
still reloaded for each transition from inactive to active, and the controller
is still started/stopped by the deployed client/aioble lifecycle. Missing
optional modules retain the original fallback; failed results are not cached.

**Cost moved, not eliminated:** final preparation took **1,940.732 ms**,
including **245.939 ms** for the second module. It runs before DASH_START and
therefore is excluded from active-replay stall metrics. Startup becomes longer;
RAM for modules is retained earlier. The controller was **inactive** at the
end of preparation. Five on/off transitions still occurred in the scripted
final run; no radio keep-alive or suppressed shutdown was used. Cached loader
calls peaked at 71 microseconds. Power/current was not measured.

### `fast_display.py` / `--fast-lcd`

A reusable **10,240-byte** RGB565 scratch buffer packs up to 16 rows from each
dirty region using C framebuf.blit. It byte-swaps the packed payload and writes
one SPI packet per chunk. The original framebuffer is never byte-swapped or
mutated during transfer. No swap-back is needed for scratch pixels: the next
copy overwrites the entire payload. Native chip-select/window behavior is
preserved, and CS is released on exceptions. Transfer remains synchronous,
with no await while the shared SPI bus is selected. This reduces Python/SPI
call overhead; it does not reduce required LCD pixel payload per region.

The cached framebuffer/view metadata is bounded to the current chunk shape,
not an unbounded region cache. Startup and short leftover rows are supported.
All substitutions, display methods, BLE aliases and module OS references are
restored after tasks and HR worker cleanup, including newly imported aliases.
Production files remain unchanged.

## Scripted method and safeguards

`--hr-test` explicitly opts into a fixed sequence for the verified 360-sample
5 Hz pack: open HR, picker, rescan, Back, Dashboard, reopen HR, picker, Back,
Dashboard. Events have sample numbers and `origin scripted`. Normal/manual
runs still do not switch panels automatically.

`--lock-input` is allowed only with `--hr-test`: touch polling remains active,
but physical tap actions/press feedback are ignored for a controlled sequence.
It is a diagnostic lock, **not an interactive acceptance test**. The user was
warned before these runs. Locked logs recorded zero accepted and zero ignored
taps. Omitting both flags restores ordinary physical input.

`HR_ACTION_TO_LCD` is scripted callback-to-next-nonempty-flush wall time,
not physical tap latency. Other profiler durations are synchronous wall times,
not CPU utilization. Nested phase/widget times overlap and must not be added
as independent CPU totals. Measurement wrappers and serial output add overhead.

## Results

The initial cold baseline had first-HR action-to-flush **2,239.437 ms** and
peak heartbeat delay **2,202.405 ms**. Loader-only preparation improved those
to **517.455 ms / 507.709 ms**, but left the second cold module import.

The first packed run (`hr-phase-prepared-packed-5hz.log`) had 12 physical taps
changing visibility, so it is **not** a controlled aggregate comparison.
The following table uses scripted runs with input locked:

| Metric                               | Loader prep + old row transfer | Loader prep + packed transfer | Complete prep + packed transfer |
| ------------------------------------ | -----------------------------: | ----------------------------: | ------------------------------: |
| Log prefix                           |         hr-locked-row-transfer |     hr-locked-packed-transfer |  hr-locked-complete-preparation |
| First HR open                        |                     514.623 ms |                    415.701 ms |                  **170.686 ms** |
| Picker / rescan                      |           179.839 / 185.836 ms |          109.549 / 110.372 ms |            109.157 / 108.633 ms |
| Back                                 |                     196.071 ms |                    133.652 ms |                      131.973 ms |
| First Dashboard return               |                     439.170 ms |                    339.509 ms |                      367.820 ms |
| HR reopen                            |                     279.963 ms |                    165.583 ms |                      168.260 ms |
| Second Back                          |                     231.047 ms |                    151.693 ms |                      168.422 ms |
| Second Dashboard return              |                     543.914 ms |                    408.298 ms |                      398.587 ms |
| Whole-UI flush wall time             |                  15,447.354 ms |              **6,429.678 ms** |                    6,362.338 ms |
| Peak whole-UI flush                  |                     327.493 ms |                    126.323 ms |                      125.968 ms |
| Peak heartbeat delay                 |                     497.094 ms |                    410.610 ms |                      413.045 ms |
| Peak visible map delivery            |                     552.524 ms |                    487.084 ms |                      489.432 ms |
| Visible / hidden / coalesced samples |                  137 / 218 / 5 |                 138 / 219 / 3 |                   138 / 220 / 2 |
| Visible delivery misses              |                              4 |                             3 |                               4 |
| Replay scheduling overruns           |                              5 |                             3 |                               2 |
| Accepted / ignored physical taps     |                          0 / 0 |                         0 / 0 |                           0 / 0 |
| Uncaught task errors                 |                              0 |                             0 |                               0 |

Same GPX, map pack, 240 MHz CPU, initial brightness 65, configured touch/sensor/
charger/status tasks and native-arrow optimization. No supply measurement.
Runs are individual observations, not statistically repeated distributions.
Map visibility and asynchronous coalescing can differ slightly even with the
same scripted action samples. The row-vs-packed comparison isolates transfer
implementation better than the physically disturbed run, but does not justify
an exact steady-state throughput/power improvement factor.

Packed transfer reduced accumulated flush wall time by about **58%** in the
paired loader-prepared runs. 31,129 profiled pixel-write calls became 2,313
packed writes (counts include preparation transfers), with 10 KiB scratch.
Pixel totals vary with dirty-band coalescing/timing; no reduced per-region wire
payload is claimed. Final complete-prep run used 2,323 chunks and reported
four loaded anchors because HR covered the map much of the time. This is not
a continuously visible-map deadline result.

## Remaining bottlenecks and acceptance

The multi-second dependency stalls have been moved out of active interaction,
and LCD overhead is much smaller. Remaining ~0.4 s dashboard-return/loop delays
still need work. Known contributors include 140–155 ms first/new-sign arrow
decoding, up to ~139 ms on_gpx callbacks, ~57 ms map reads and LCD transfers;
not every maximum occurs together. Profile/reduce redundant legacy route
projection/cache work for pre-rendered maps and consider bounded native RLE
expansion/preparation. Do not lower touch debounce or hide deadline misses.

A matched .mpy/frozen dependency build may reduce cold import cost without
forcing imports into all production startups; benchmark compatibility, boot
latency, RAM and energy before choosing that versus explicit preparation.
Preloading everything unconditionally has an energy/RAM cost for users who
never open HR. The subsequent physical retest below includes a user-confirmed
watch connection. Notification timing, successful reconnection after leaving
HR, cancellation timing under real HR traffic, and final acceptance remain
unverified.
CPU runtime counters are unavailable; SD and electrical power remain untested.

## Complete-fix physical touch retest

`complete-fixes-touch-5hz.log`: manual controls enabled, native arrows,
complete BLE preparation and packed LCD transfers. No scripted panel actions
or input lock. Preparation took 1,947.614 ms with BLE inactive at completion.
11 accepted physical target taps had 11 next-nonempty LCD flushes, with no
pending/coalesced tap or ignored tap reported. As before, these timings start
at app tap acceptance, not finger contact; missed contacts cannot be counted.

| Physical action   | Count | Accepted-tap-to-next-flush latency           |
| ----------------- | ----: | -------------------------------------------- |
| HR open           |     4 | 109.306–124.155 ms                           |
| HR to Dashboard   |     3 | 123.382–210.585 ms                           |
| Ride open         |     1 | 178.866 ms                                   |
| Ride to Dashboard |     1 | 171.926 ms                                   |
| Brightness        |     1 | 149.168 ms                                   |
| Sleep request     |     1 | 22.140 ms (not sleep/wake completion timing) |

The Sleep tap was unplanned despite the test instructions; account for this
power-management interaction rather than treating the run as a fully matched
repeat. Simulation is protected from deep sleep by the existing power manager,
but screen standby/wake timing was not instrumented. No reboot appeared in the
continuous log. Timer pause/resume and HR Connect/Rescan were not tapped in this
pass. No scripted panel events occurred.

Elapsed 72.688 s, 360 replay samples: 176 visible map deliveries, 179 hidden,
5 coalesced, 5 visible delivery misses, 2 replay scheduling overruns, zero
uncaught task errors. Peak heartbeat delay 382.234 ms, map-delivery latency
458.465 ms, LCD flush 132.743 ms. No multi-second event-loop stall appeared
in this run, but 200 ms deadline acceptance still fails. Changed brightness
and panel visibility preclude an equal-workload power/throughput comparison.
The finite test ended normally; production files and ride writes were blocked.

### User-confirmed connection and reconnect observation

After this run the user reported that HR connected to the broadcasting watch,
then after returning to Dashboard and reopening HR the connection was gone and
the application was trying to connect again. Record initial watch connection
as **user confirmed**, not independently instrumented handshake/BPM evidence.
The connection loss on leaving HR is the existing intentional policy:
HeartRateWidget.close -> client.stop -> cancellation/disconnect -> aioble.stop.
Opening HR calls client.start, resets status to Searching and begins a fresh
connection session. This policy predates the map/HR performance experiments;
the fixes deliberately preserve it. Brief reconnecting is expected. Whether
this attempt subsequently succeeded or remained stuck is not established by
the user observation or current phase logs. Keeping a connection while the map
is visible would be a separate policy change with radio-power/task contention
tradeoffs; no such change has been made.

## Validation and reproduction

18 host tests passed: packed wire bytes and clipping-equivalent regions,
framebuffer immutability, scratch reuse and SPI exception/CS recovery; dependency
caching/invalidation on failure, no activation during preparation, saved-state
reload per activation and lifecycle preservation, alias restoration; existing
pack, map, arrow and write-guard tests. Compilation and git diff checks passed.
Hardware runs completed at each measured stage. Final alias-cleanup additions
were host-tested after the last hardware run. A subsequent read-only device
check confirmed BLE inactive and unchanged observed sizes for ride.gpx (162 B),
main.py (3,166 B) and settings.py (1,746 B); file-size checks are not complete
content-integrity verification.

From experiments/offline_map, using the existing verified long 5 Hz pack:

```sh
# Explicit scripted diagnostic; controls intentionally locked.
.venv/bin/python run_dashboard_bench.py --pack long-5hz.omap --fast-arrows \
  --hr-test --prepare-ble --fast-lcd --lock-input \
  --log results/2026-12-21/next-hr-diagnostic.log

# Manual physical test: NO --hr-test and NO --lock-input.
.venv/bin/python run_dashboard_bench.py --pack long-5hz.omap --fast-arrows \
  --prepare-ble --fast-lcd --interactive \
  --log results/2026-12-21/next-complete-touch.log
```

Each test is finite and leaves a static display afterward; reset starts the
unchanged production dashboard. No new run starts from this documentation.
Production integration remains blocked until performance/visual review and
physical touch reacceptance.
