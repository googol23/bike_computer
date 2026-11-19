# Position source: "none" (default), "gnss" (UART), or "gpx_sim" (sample route).
# Simulation updates the dashboard only; it does not record a ride.
POSITION_SOURCE = "none"

# Touch gesture settings

TOUCH_POLL_MS = 30

LONG_PRESS_MS = 800
DOUBLE_TAP_INTERVAL_MS = 200
SWIPE_MIN_DISTANCE_PX = 100

# Maximum movement allowed while still treating the gesture as a tap.
TOUCH_MOVE_TOLERANCE_PX = 25

# Event queue expiration times
TOUCH_EVENT_MAX_AGE_MS = 500
BUTTON_EVENT_MAX_AGE_MS = 1000

# None means the event does not expire.
ALARM_EVENT_MAX_AGE_MS = None
CHARGING_EVENT_MAX_AGE_MS = None
