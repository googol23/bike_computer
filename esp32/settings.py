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
HYDRATION_INTERVAL_S = 15 * 60
FOOD_INTERVAL_S = 45 * 60
UI_PROFILE = False
UI_THEME = "dark"  # "debug" (RGBW references), "dark", or "light".

# Event queue expiration times
TOUCH_EVENT_MAX_AGE_MS = 500
BUTTON_EVENT_MAX_AGE_MS = 1000

# None means the event does not expire.
ALARM_EVENT_MAX_AGE_MS = None
CHARGING_EVENT_MAX_AGE_MS = None
