# Physical-device attempt — 2026-12-21

**Current status: latest two visible-map 5 Hz runs delivered all 360 fixes with zero misses, 160/191 ms peak delivery; optimized 1 Hz also passed before the final UI gate. Startup is explicitly prepared/reported. Earlier failures and borderline misses are preserved. SD testing is blocked by the empty slot. Newest physical acceptance and production review remain open; no production integration is approved.**

Latest: [DEADLINE_RESULTS.md](DEADLINE_RESULTS.md) records native RLE expansion,
GC slack scheduling, redundant trace bypass, urgent-aware UI coalescing,
all timing stages and a safely recovered upload verification failure.

Earlier: [HR_STALL_RESULTS.md](HR_STALL_RESULTS.md) documents cold dependency
preparation and 16-row packed SPI transfers. First scripted HR opening fell
from ~2.24 s to ~171 ms, but full-fix physical acceptance and remaining
~0.4 s dashboard/loop delays are still open. No production integration.

See [ARROW_RESULTS.md](ARROW_RESULTS.md) for the earlier confirmed bottleneck
and experimental improvement: native arrow copying + bounded cache reduced
peak 5 Hz delivery to ~0.49 s, but deadlines still failed at that stage. Optimized physical
touch acceptance is pending. Automatic panel switching is now opt-in.
See [DASHBOARD_RESULTS.md](DASHBOARD_RESULTS.md) for earlier coexistence
measurements and failed physical touch acceptance.

See [FLASH_RESULTS.md](FLASH_RESULTS.md) for completed measurements and upload
verification logs. The sections below preserve the earlier failed attempts in
chronological context; their unavailable-measurement table is historical.

Started from clean `5ed7240` on master. Physical USB device `/dev/ttyACM0`, serial `5C38039851`, reported MicroPython 1.28.0, `ESP32_GENERIC_S3-SPIRAM_OCT`, Generic ESP32S3 with Octal-SPIRAM. CPU frequency measured: 240 MHz. Benchmark backlight setting: 65. No network services or downloads were used.

## Checkpoint before renewed device testing

The user confirms an external power supply is being used for feature testing.
Supply voltage, current limit, wiring and rail stability have not been measured
by the agent. External power does not establish the cause of the earlier
brownout or demonstrate that it is resolved. Resume with read-only device and
SD checks; stop again on brownouts or storage errors.

This report, the failed-attempt logs, experimental implementation and host tests
are checkpointed together in Git before renewed hardware testing. `5ed7240` is
the original experimental baseline. To undo the checkpoint later, prefer
`git revert <checkpoint-commit>` on a clean working tree; do not reset or restore
over subsequent work. No firmware deployment, flashing, production integration
or saved-ride changes are part of this checkpoint. Device filesystem changes
are not undone by Git: the temporary paths listed below require separate,
explicit cleanup once power/storage are reliable.

## External-power retest after checkpoint `2670d72`

Read-only inspection succeeded: the root and `/routes` directories were
listable, including `/routes/ride.gpx`. This establishes directory visibility,
not full ride-content integrity. The temporary SD driver is 8,634 bytes and
the temporary flash pack is still zero bytes. No files were copied or removed.

Running the checkpointed standalone script again initialized the display at
240 MHz, but failed at SD CMD0 with the same `OSError: no SD card`.
See `external-power-retest.log`. No brownout appeared during this short retest;
this is not a sustained power-stability test. No mode or timing comparison ran.
The script turned off the backlight on exit; reset the device to resume the
normal dashboard. Check card presence, seating and wiring with power off before
another SD attempt. No formatting, SD clock increase or flash-write fallback
was attempted in this retest.

## Reconnection retest

After the user confirmed device connection, `mpremote connect list` again
identified `/dev/ttyACM0`, serial `5C38039851`. Another standalone run initialized
the display but failed at SD CMD0 with `OSError: no SD card`; see
`reconnect-retest.log`. No files were copied to the device and no rendering
modes ran. USB connectivity is confirmed; SD availability remains unconfirmed.
Card presence/seating and wiring require physical inspection before retrying.

## Timeout investigation

See [TRANSFER_DIAGNOSIS.md](TRANSFER_DIAGNOSIS.md) for read-only measurements.
The installed mpremote 0.4.0 sends 256-byte chunks as separate escaped Python
commands. Actual-payload commands without flash writes took about 100 ms each;
507 chunks project to 50.79 seconds before flash-write overhead. The latest
30-second host cutoff was therefore too short to establish a transfer stall.
Earlier EOF errors and the observed brownout remain separate incidents.

## Authorized internal-flash fallback after SD absence confirmed

The user confirmed that the SD slot is empty and authorized the internal-flash
fallback. SD errors are therefore expected; SD latency remains out of scope
until a card is installed.

Under the reported external supply, a 19-byte write/read/delete probe at
`/_offline_bench_probe.tmp` succeeded with exact readback
`b'offline-bench-probe'`. Free flash before transfer was 3,166 blocks of
4,096 bytes (12,967,936 bytes), sufficient for the small pack.

`mpremote fs cp` of the 129,656-byte 1 Hz pack to
`/_offline_bench.omap` reached a reported 54% before the host's 30-second
command limit killed the command. A subsequent read-only stat succeeded and
reported 70,912 bytes. This is a partial pack, not a valid benchmark input.
No explicit brownout or device-side write error appeared in this attempt;
the timeout alone does not distinguish slow transfer from a stalled write.
No additional writes or rendering runs followed. A longer bounded transfer
may be appropriate with user approval; do not treat this attempt as evidence
of measured flash-read or rendering performance. The 5 Hz pack was not copied.
Production files and saved rides were not written.

## Observations (actual, not estimates)

- Standalone benchmark initialized the deployed display driver successfully. Before-display GC allocated/free: 21,584 / 7,970,736 bytes. After-display: 327,840 / 7,972,192 bytes. These include expandable GC capacity; they are not independent physical heap regions. See `hardware-initial.log` for stack and IDF region snapshots.
- SD driver initialization failed at CMD0 with `OSError: no SD card`. This does not distinguish absent card, wiring, power or incompatible card. No mount, SD read measurement, formatting or clock increase followed.
- Documented internal-flash fallback: built two 155×208 zoom-16 packs from existing local RGB565 tiles and saved `routes/samples/arheilgen_to_ludwigsturm.gpx`, 25 km/h, 100 m, 70 m anchors. 1 Hz: 2 frames, 15 samples, 129,656 bytes, nominal 15 s/mode. 5 Hz: 2 frames, 73 samples, 130,120 bytes, nominal 14.6 s/mode. These are preparation outputs, **not device performance measurements**. Local `hessen-261220.osm.pbf` and 34 MiB of tiles were present; tile provenance/visual correctness was not independently verified in this attempt.
- Both `mpremote fs cp` attempts failed with `timeout waiting for first EOF reception`. Subsequent runs encountered an empty/truncated temporary pack and failed before mode execution (`ValueError: buffer too small`). Logs named `baseline-*` are failed attempts, not valid baselines.
- An additional 512-byte temporary-file write attempt emitted `E BOD: Brownout detector was triggered`, followed by reset/boot output and normal dashboard startup messages. The host command timed out after 15 s. No further device writes or benchmark attempts were made. Brownout suggests unstable supply, but its cause was not isolated.

| Requested measurement                        | Result                                       |
| -------------------------------------------- | -------------------------------------------- |
| RAM                                          | Startup snapshots only, above and in raw log |
| CPU utilization / runtime statistics support | Not reached; unknown                         |
| SD read latency                              | Blocked at card initialization               |
| Flash read latency                           | Blocked by failed pack transfer              |
| LCD transfer latency / refresh rate          | Not collected                                |
| Idle/full/cached comparison, 1 Hz and 5 Hz   | Not collected                                |
| Deadline misses                              | Not collected; cannot claim zero             |
| Power/current, flicker, marker trails        | Not measured/visually verified               |

## Experimental changes, hardware validation pending

`MarkerRestore` reuses a 242-byte 11×11 RGB565 scratch framebuffer. Two clipped C `framebuf.blit` calls replace the Python per-row restore loop and its temporary memoryview slices. This trades a small persistent allocation for fewer transient objects and Python operations. Original restore helper remains as a reference. Actual speed, heap and power improvement are **unproven** until paired hardware runs.

Summary output now distinguishes replay update Hz from nonempty LCD refresh Hz/count (idle should have no measured refreshes after setup). Short headers have a specific error instead of an unpack exception. Active wall time still includes blocking I/O, excludes some accounting/logging overhead, and is **not CPU utilization**. FreeRTOS snapshots need supported counters and valid per-task/total deltas before CPU utilization can be reported; no support claim is made here.

Host validation: four `test_bench` tests passed, including repeated scratch-buffer reuse and exact pixel restoration at center/edges using a host framebuffer model. `py_compile` passed for pack.py and device_bench.py. The model is not a substitute for MicroPython clipping and LCD visual validation.

## Architecture and recommendations

Existing production app uses asyncio and one UI rendering/flush loop. Display, touch and SD share SPI; the PSRAM driver uses dirty horizontal bands, swaps native RGB565 bytes for LCD transfer, and performs per-row transfers for partial-width rectangles. Preserve this ownership model when integration is eventually reviewed. Synchronous anchor loads can stall touch/GNSS even if average rendering time is low; peak load+draw+flush must fit the 200 ms 5 Hz budget alongside production tasks.

1. Stabilize device power/cable/supply first. Confirm the normal firmware and saved rides remain readable after the observed brownout. No production file or saved-ride write was requested, but filesystem integrity after brownout has not been verified.
2. Insert/check a compatible FAT SD card while powered off. Repeat read-only initialization at 1.32 MHz; stop on errors. Copy packs using a host card reader, avoiding device flash writes.
3. Once stable, inspect/remove only `/_offline_bench.omap` and `/_offline_map_sdcard.py` (temporary experiment paths). Their final state is not guaranteed. Production files were not replaced. Do not remove any ride or route files.
4. Capture baseline and optimized full logs at both periods, identical route extent, brightness, CPU frequency and storage. Use a longer 500 m replay and repeat runs; test both 155 and 310 widths later. Verify map alignment, trails and attribution physically.
5. Prioritize cached marker updates, no transfer for unchanged integer positions, one reusable frame buffer, and bounded replay state. The current whole replay table is 8 bytes/sample and capped at 100,000 samples: long-route production integration needs streaming/bounded buffers, not this full-table allocation.
6. Measure read latency separately from display latency; LCD payload excludes command overhead and SD SPI traffic. Consider reducing per-row driver calls or coalescing transfers only in a separate reviewed experiment. Do not infer bus savings solely from elapsed time.
7. Sleeping between updates reduces runnable work but does not demonstrate low power. With an inline supply meter, compare idle/full/cached with logging disabled and equal peripheral conditions; separately compare production workload. No battery-life estimate is justified yet.
8. Keep north-up, offline-only, no rotation and no rerouting. Do not integrate until stable SD benchmarks, CPU-stat availability, visual acceptance and production-load deadline tests have been reviewed.
