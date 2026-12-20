from machine import Pin


class BQ25185:
    POLL_MS = 50
    # Indexed by STAT1:STAT2. Both high was also observed without input power.
    STATES = ("unknown", "fault", "charging", "idle_or_full")

    def __init__(self, stat_1_pin: int, stat_2_pin: int):
        self.stat_1 = Pin(stat_1_pin, Pin.IN)
        self.stat_2 = Pin(stat_2_pin, Pin.IN)
        self.state = None
        self._candidate = None
        self._matches = 0
        self._edges = []
        self._sample = 0

    def pin_state(self):
        return self.stat_1.value(), self.stat_2.value()

    def poll(self):
        """Return (state, STAT1, STAT2) only on initial confirmation or change."""
        a, b = self.pin_state()
        raw = (a << 1) | b
        self._sample += 1
        if raw != self._candidate:
            if self._candidate is not None:
                self._edges.append(self._sample)
            self._candidate = raw
            self._matches = 1
        elif self._matches < 41:
            self._matches += 1

        # Four transitions in 40 polls; require a quiet window before recovery.
        if self._edges and self._sample - self._edges[0] >= 40:
            self._edges.pop(0)
        if len(self._edges) >= 4:
            new = "unstable"
        elif self._matches < (41 if self.state == "unstable" else 6):
            return None
        else:
            new = self.STATES[raw]
        if new != self.state:
            self.state = new
            return new, a, b

    def is_charging(self):
        return self.state == "charging"

    def is_full(self):
        # No independent power-present signal to confirm charge completion.
        return None if self.state != "charging" else False

    def has_fault(self):
        return self.state == "fault"
