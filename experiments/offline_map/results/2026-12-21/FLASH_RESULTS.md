# Completed internal-flash benchmark

## Scope and setup

Actual connected ESP32-S3, MicroPython 1.28.0 octal PSRAM build, CPU 240 MHz,
backlight 65, external supply reported by user. SD slot is empty. All file-read
measurements below are **internal flash, not SD**. No production integration.
North-up, fully offline, no heading rotation or rerouting. Display driver and
config are the deployed versions; GNSS, touch, BLE and production UI tasks are
not running. Physical map appearance/alignment has not been verified by the
agent. Existing local tiles and saved arheilgen_to_ludwigsturm.gpx were used.

Each zoom-16 pack has two 155×208 RGB565 map anchors, 70 m anchor threshold,
25 km/h replay, approximately 100 m. 1 Hz: 15 samples/mode, 15 seconds/mode.
5 Hz: 73 samples/mode, 14.6 seconds/mode. LOG_EVERY=10. Setup/initial frame
transfer is outside mode summaries. There is only one measured anchor load
per moving mode: insufficient to characterize a read-latency distribution.

## Transfer issue resolved

`upload_bench.py` uses the installed mpremote 0.4 Pyboard API, with 3,072-byte
base64 blocks rather than 256-byte escaped Python literals. It uploads to
`/_offline_bench.omap.upload`, closes it, checks size, reads every byte back
for comparison, then renames it to `/_offline_bench.omap`. No hashing or
probabilistic comparison. Local input is capped at 512 KiB and has an OMAP
magic check; benchmark parsing still performs structural validation. A free
flash guard reserves 64 KiB beyond the new pack size. Paths are fixed to the
experiment, with no arbitrary device destination option.

| Pack | Verified bytes | Write/setup wall time | Upload + complete readback wall time |
| --- | ---: | ---: | ---: |
| 1 Hz | 129,656 | 24.080 s | 40.678 s |
| 5 Hz | 130,120 | 24.262 s | 40.940 s |

Use a 120-second host limit for upload/verification, separately from benchmark
execution. Per-command timeout is 20 seconds. Those upload measurements used
the uploader before the subsequent free-space guard was added. Both uploaded
packs passed byte-for-byte verification and device structural validation.
No observed brownout or transfer error in either completed run. The old
uploader was not timed to completion, so no measured end-to-end speedup ratio
is claimed. New uploads complete successfully within an appropriate budget.

## Actual mode measurements

Active wall time includes synchronous flash/LCD waits; **not CPU utilization**.
The build reports runtime stats unavailable for every mode. No CPU utilization
or electrical power/battery-life claim is supported.

| Rate | Mode | Active wall % | Mean active/update | Peak active | LCD pixel bytes | LCD refresh Hz | Missed deadlines |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 Hz | idle | 0.000660 | 0.0066 ms | 0.015 ms | 0 | 0 | 0 |
| 1 Hz | full | 7.556 | 75.561 ms | 119.615 ms | 967,200 | 1.000 | 0 |
| 1 Hz | cached | 1.137 | 11.369 ms | 118.663 ms | 69,126 | 0.933 | 0 |
| 5 Hz | idle | 0.003048 | 0.0061 ms | 0.014 ms | 0 | 0 | 0 |
| 5 Hz | full | 36.447 | 72.891 ms | 178.715 ms | 4,707,040 | 5.000 | 0 |
| 5 Hz | cached | 2.453 | 4.907 ms | 118.649 ms | 81,376 | 4.384 | 0 |

Replay updates maintained approximately 1.000 and 5.000 Hz. Cached refreshes
are fewer than updates because the initial sample and unchanged integer marker
positions require no pixels. Relative to full redraw, cached payload was
92.85% lower at 1 Hz and 98.27% lower at 5 Hz. Pixel bytes exclude LCD commands
and any storage traffic.

| Rate/mode | Flash load (one anchor) | Total draw | Total LCD flush | Peak LCD flush |
| --- | ---: | ---: | ---: | ---: |
| 1 Hz full | 48.550 ms | 140.948 ms | 941.995 ms | 83.821 ms |
| 1 Hz cached | 48.482 ms | 17.173 ms | 103.433 ms | 60.691 ms |
| 5 Hz full | 48.553 ms | 686.142 ms | 4,577.125 ms | 168.123 ms |
| 5 Hz cached | 48.508 ms | 46.441 ms | 256.326 ms | 60.628 ms |

At 5 Hz cached, logged ordinary moved-marker samples were roughly 3.7–3.9 ms
active, versus about 118.6 ms for the anchor transition. Full redraw's peak
178.7 ms leaves little headroom within 200 ms for production tasks. Cause of
the 168.1 ms flush outlier is not isolated; do not assume SPI wire time alone.

## RAM and allocation

Allocated GC memory after display initialization: 328,672 bytes in both runs.
After map buffers: 394,160 bytes at 1 Hz and 394,624 at 5 Hz (replay tables 120
and 584 bytes). Reusable aligned map buffer: 64,512 bytes; marker scratch
pixels: 242 bytes plus framebuffer/object overhead. Existing LCD pixels:
307,200 bytes. GC free includes expandable capacity; do not add it to IDF
regions. Full raw snapshots are retained in flash-1hz.log and flash-5hz.log.

At 5 Hz, sampled GC free fell from roughly 7,947,776 to a minimum 7,683,456
in full mode, versus a 7,913,968 minimum in cached mode. After explicit GC,
full and cached returned to 394,752 allocated bytes, with no retained growth
between those modes. Transient allocations still exist in the display driver,
measurement counters and sample unpacking. This is not a long-run leak test.

## Validation and integration gates

Seven host tests pass: pack/replay/reference restoration, scratch restoration,
uploader roundtrip including non-multiple chunk size and destination replacement,
corrupt readback preserving old pack, invalid input not touching device.
Uploader compiles under host Python; both physical uploads and replays completed.
The marker scratch implementation has not been paired against the original
restore loop on hardware, so its independent speedup is not established.

Prioritize cached/unchanged-marker suppression and bounded allocation. Before
production review: obtain actual SD measurements when a card is installed;
repeat longer runs and test 310-pixel width; validate visual alignment/trails;
measure under production touch/GNSS/BLE workload; investigate flush outliers;
use supported runtime counters for CPU load and an inline meter for power.
No network, heading-up, automatic rerouting or production firmware changes.

Device remains at REPL with backlight off after benchmark cleanup. Reset to
resume production UI. Temporary experimental driver and final verified 5 Hz
pack remain; Git rollback does not remove device files. Saved rides were not
written, though full content-integrity verification was not part of this test.
