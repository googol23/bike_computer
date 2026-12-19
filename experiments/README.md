# Retained experiments

These files are not included in the ESP32 deployment manifest.

- **esp32/** — alternate display and legacy navigation code, SD-card and sensor demos, and older utilities. The active replacement for the HTU21 driver is in the firmware source tree. Historical scripts may depend on their original standalone working directory or older MicroPython APIs.
- **graphics/** — historical render frames and generated images, kept for reference. Current source images and generators are in **tools/graphics/**; their output goes to **build/graphics/**.
