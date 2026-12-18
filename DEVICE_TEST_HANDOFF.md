# Device test handoff

Tested on the ESP32-S3 with MicroPython 1.28.0 (Octal PSRAM), using the GUI changes through `0afdc5b`. The board was last reset to the saved `POSITION_SOURCE = "none"` configuration. The GNSS module is not wired. No cold-cache or recording write tests should be repeated on the current power setup.

## Next: one test before wiring GNSS

- [ ] **Drag out and back:** On the dashboard, press **Routes**, slide off the button, slide back onto it without lifting, then release. The picker should stay closed. A subsequent normal tap should open it once. Run this while stationary.

## After wiring GNSS: read-only checks first

- [ ] **Fix acquisition:** With the antenna in view of the sky, run with `POSITION_SOURCE = "gnss"` (prefer a RAM-only override while power is unresolved). Confirm **Waiting for GPS** and `--` before a fix, then **GPS ready** and a stationary speed near zero after a fix. A real stationary receiver can report small nonzero speed.
- [ ] **Motion and recovery:** In a controlled area, confirm motion above the configured 3 km/h threshold closes the route picker or Ride panel and disables their entry buttons. Once stopped, they should be available again. If reception can be interrupted without disconnecting powered wiring, check that after about three seconds the status reports **GPS fix lost**, speed changes to `--`, and the active turn disappears. Restore reception and check recovery without a jump in accumulated distance.
- [ ] **Track-only route with a live fix:** While stopped, load `arheilgen_to_Bessungen`. Expect a route trace and **No instructions available**, without an old turn arrow. Loading this route without a fix was already verified.

## Blocked: resume only after the power issue is resolved

- [ ] **Cold-cache build and cancel:** With a verified supply, use a scratch route without a prebuilt cache. Check that **Preparing route…** appears, **Back** cancels, and retry produces a usable preview. Select an invalid GPX and confirm the previously loaded route stays active.
- [ ] **Real recording:** Back up `routes/ride.gpx` and any `.part` file first. With GNSS active, record a short track with a pause and resume, stop, save, then download and inspect the GPX. Confirm there are no points recorded while paused and that an empty recording cannot replace a saved ride. Use a disposable file for any failed-save test.

**Blocker evidence:** Serial reads and a two-byte temporary flash write/read/delete passed. A cold-cache build repeatedly reset the board with `Brownout detector was triggered`, including at 30% brightness; one instrumented run reached six yield checkpoints before resetting. The cause has not been isolated. Prebuilt caches are the workaround. Do not erase or reflash to troubleshoot this symptom. The existing 162-byte ride was backed up during testing.

## Already passed

- Dashboard booted with **GPS off** and `--`; timer ran.
- Normal tap, drag-off cancellation, route-picker modality, and navigation back to the dashboard.
- Brightness presets changed visibly without a restart; the route remained active when returning from the Ride panel.
- Cached route selection through preview and **Go**, loading a track-only route, preserving the active route on **Back**, and four repeated route replacements without visible slowdown or stale graphics.
- RAM-only simulation: steady simulated speed, increasing distance, changing turn instructions, recording disabled, and end-of-simulation cleanup. Reset restored the saved GPS-off configuration.

Detailed profiling (physical tap latency, SPI traffic, heap trend, and current draw) remains optional after the smoke tests. See [the project hardware checklist](PROJECT.md#connected-device-checklist).
