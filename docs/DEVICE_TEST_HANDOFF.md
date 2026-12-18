# Device test handoff

Device: ESP32-S3 with MicroPython 1.28.0 (Octal PSRAM). The board is on `POSITION_SOURCE = "none"` and the GNSS module is not wired.

## GUI deployment status

- Rounded dashboard, picker, and recorder controls were deployed. The owner verified that debug swatches read **red, green, blue, white** and the button fill appears pale blue after the ST7796 RGB565 byte-order fix. The board was then returned to `dark` mode.
- The full-widget palette expansion was deployed in `dark` mode with the restructured repository’s manifest. All 82 planned device files matched the host by SHA-256. A second deployment uploaded zero files and reset cleanly. The dashboard initialized, an existing 1,436-point route cache was read, and the saved ride matched its backup. Dark/light contrast, selected rows, and navigation graphics still need visual checks.
- **Slow-rendering fix:** On-board profiling showed that RGB565 flush, not widget drawing, caused the pause. With the native aligned byte swap deployed, the Routes picker flush dropped from 1,044 ms to 101 ms for the same 145,984 bytes, and full-screen flush dropped from about 2,075 ms to 113–114 ms. The RGBW wire bytes and odd-pixel boundaries were checked on the board. These are serial-driven measurements, not physical tap latency. The owner confirmed that the visible slowdown was resolved and the GUI worked normally after deployment.
- Garmin HR has been rebased onto the current repository layout on `feature/garmin-wrist-hr`. The rebased HR firmware has not been deployed; the phone broadcast checks passed in both modes.

## Power-supply retest

With the replacement power setup, the two rounded-button application files uploaded and matched their host SHA-256 hashes. The board restarted with `POSITION_SOURCE = "none"`; no brownout or traceback was seen during the three-second serial observation. The notes below about the original supply are historical; this short test does not establish a measured power margin.

- **Cold-cache backend passed:** Closed the preparation generator after six checkpoints without leaving artifacts, then built an isolated cache for `Darmstadt_to_Heidelberg` on the board: 1,436 points and 100 yield checkpoints in 4,675 ms. Removed the scratch cache afterwards; existing route caches were untouched. Visual progress, Back cancellation, retry preview, and invalid-GPX behavior still need touchscreen checks.
- **Recorder backend passed with synthetic fixes:** Wrote and read a scratch GPX on the board. Paused input was rejected, the two recording points were saved, and an empty ride could not replace the scratch GPX. The saved `routes/ride.gpx` matched its backup byte-for-byte. Live GNSS recording remains untested.
- **Still pending:** Visually check rounded corners in every panel. Further touch calibration is deferred and does not block GNSS checks. GNSS fix, motion/fix recovery, navigation with a live fix, and real recording require wired GNSS and physical testing. Garmin HR remains parked on `feature/garmin-wrist-hr`, not deployed as part of this retest.

## Touch checks before wiring GNSS

- [x] **Drag out and back:** On the dashboard, press **Routes**, slide off the button, slide back onto it without lifting, then release. The picker should stay closed. A subsequent normal tap should open it once. Run this while stationary. The owner confirmed this passed on the board.
- [ ] **Future touch calibration (non-blocking):** The owner reports that faster polling improved detection and the display responds promptly once a tap registers, but short taps sometimes go undetected and a longer press helps. Leave the current settings in place for now. When revisiting, compare quick and deliberate taps at the center and edges and inspect raw touch samples before changing calibration or debounce. Recheck drag-out-and-back after any change.

## After wiring GNSS: read-only checks first

- [ ] **Fix acquisition:** With the antenna in view of the sky, run with `POSITION_SOURCE = "gnss"` (prefer a RAM-only override while power is unresolved). Confirm **Waiting for GPS** and `--` before a fix, then **GPS ready** and a stationary speed near zero after a fix. A real stationary receiver can report small nonzero speed.
- [ ] **Motion and recovery:** In a controlled area, confirm motion above the configured 3 km/h threshold closes the route picker or Ride panel and disables their entry buttons. Once stopped, they should be available again. If reception can be interrupted without disconnecting powered wiring, check that after about three seconds the status reports **GPS fix lost**, speed changes to `--`, and the active turn disappears. Restore reception and check recovery without a jump in accumulated distance.
- [ ] **Track-only route with a live fix:** While stopped, load `arheilgen_to_Bessungen`. Expect a route trace and **No instructions available**, without an old turn arrow. Loading this route without a fix was already verified.

## Remaining cache UI and recording checks

- [ ] **Cold-cache build and cancel:** With a verified supply, use a scratch route without a prebuilt cache. Check that **Preparing route…** appears, **Back** cancels, and retry produces a usable preview. Select an invalid GPX and confirm the previously loaded route stays active.
- [ ] **Real recording:** Back up `routes/ride.gpx` and any `.part` file first. With GNSS active, record a short track with a pause and resume, stop, save, then download and inspect the GPX. Confirm there are no points recorded while paused and that an empty recording cannot replace a saved ride. Use a disposable file for any failed-save test.

**Original power issue (historical):** Serial reads and a two-byte temporary flash write/read/delete passed. A cold-cache build repeatedly reset the board with `Brownout detector was triggered`, including at 30% brightness; one instrumented run reached six yield checkpoints before resetting. The cause has not been isolated. Prebuilt caches are the workaround. Do not erase or reflash to troubleshoot this symptom. The existing 162-byte ride was backed up during testing.

## Already passed

- Dashboard booted with **GPS off** and `--`; timer ran.
- Normal tap, drag-off cancellation, route-picker modality, and navigation back to the dashboard.
- Brightness presets changed visibly without a restart; the route remained active when returning from the Ride panel.
- Cached route selection through preview and **Go**, loading a track-only route, preserving the active route on **Back**, and four repeated route replacements without visible slowdown or stale graphics.
- RAM-only simulation: steady simulated speed, increasing distance, changing turn instructions, recording disabled, and end-of-simulation cleanup. Reset restored the saved GPS-off configuration.

Detailed profiling (physical tap latency, SPI traffic, heap trend, and current draw) remains optional after the smoke tests. See [the project hardware checklist](PROJECT.md#connected-device-checklist).
