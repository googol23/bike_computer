# Position source: "none" (default), "gnss" (UART), or "gpx_sim" (sample route).
# Simulation updates the dashboard only; it does not record a ride.
POSITION_SOURCE = "none"
GNSS_POLL_MS = 250
GPS_FIX_TIMEOUT_MS = 3000
MOVING_SPEED_KMH = 3

# Two stable samples debounce contact and release. Poll sooner so short
# taps are more likely to produce both samples without weakening debounce.
TOUCH_POLL_MS = 15
TOUCH_IDLE_POLL_MS = 20

BACKLIGHT_PRESETS = (30, 65, 100)
BACKLIGHT_START_PRESET = 1
DISPLAY_DIM_MS = 60_000
DISPLAY_OFF_MS = 180_000
DIM_BRIGHTNESS = 10
# Enable only after verifying PENIRQ wake on the assembled board.
AUTO_DEEP_SLEEP_MS = 0  # Suggested: 600_000; zero disables automatic reboot.
SLEEP_FALLBACK_MS = 15_000  # Set to zero for touch-only wake after validation.
HYDRATION_INTERVAL_S = 15 * 60
FOOD_INTERVAL_S = 45 * 60
UI_PROFILE = False
UI_METRICS_OSD = False  # Updates/s, draw time and LCD flush time.
UI_THEME = "dark"  # "debug" (RGBW references), "dark", or "light".

# HTU21 hardware diagnostics; no ride data or GPS dependency.
HTU21_SERIAL = False
HTU21_OSD = True
HTU21_PERIOD_MS = 5000

# Event queue expiration times
TOUCH_EVENT_MAX_AGE_MS = 500
BUTTON_EVENT_MAX_AGE_MS = 1000

# None means the event does not expire.
ALARM_EVENT_MAX_AGE_MS = None
CHARGING_EVENT_MAX_AGE_MS = None

# Wrist HR is connected only while its dashboard panel is selected.
HR_ENABLED = True
HR_REFRESH_HZ = 0.2
HR_STALE_MS = 10000
HR_SCAN_MS = 3000
HR_RETRY_MS = 15000
HR_RETRY_MAX_MS = 60000
# Garmin cycling zones: max HR 192; lower percent cutoffs rounded up.
HR_ZONES = ((96, 115), (116, 134), (135, 153), (154, 172), (173, 192))
HR_DEVICE_NAME = (
    "Instinct 2X Tactical"  # Exact advertised name; None selects by service.
)
