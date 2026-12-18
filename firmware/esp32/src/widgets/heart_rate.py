"""The central HR panel and its display cadence."""

import time

import settings
from ble_hr_client import HeartRateClient, _MAX_MS
from theme import COLORS, HR_ZONE_SEGMENTS

from .widget import Widget


def refresh_interval_ms(rate):
    if type(rate) not in (int, float) or not 0 < rate < float("inf"):
        return 5000
    if rate < 1000 / _MAX_MS:
        return _MAX_MS
    return max(200, int(1000 / rate))


def validate_zones(ranges):
    if not isinstance(ranges, (tuple, list)) or len(ranges) != 5:
        return None
    result = []
    for bounds in ranges:
        if not isinstance(bounds, (tuple, list)) or len(bounds) != 2:
            return None
        low, high = bounds
        if (
            type(low) is not int
            or type(high) is not int
            or not 0 < low <= high
            or (result and low != result[-1][1] + 1)
        ):
            return None
        result.append((low, high))
    return tuple(result)


def zone_for(bpm, zones):
    if zones is None or bpm < zones[0][0]:
        return None
    for index, (_, high) in enumerate(zones):
        if bpm <= high:
            return index
    return None


class HeartRateWidget(Widget):
    BPM_DIRTY = 1
    STATUS_DIRTY = 2
    ZONE_DIRTY = 4

    def __init__(self, name, x, y, w, h, request_render):
        super().__init__(name, x, y, w, h)
        super().close()
        self.request_render = request_render
        self.client = HeartRateClient(self._state_changed)
        self.interval_ms = refresh_interval_ms(settings.HR_REFRESH_HZ)
        self.zones = validate_zones(settings.HR_ZONES)
        self.bpm = self.zone = self._published_ms = None
        self.zone_text = self.range_text = ""
        self.status = "Searching"
        self._fields = 0
        self._full = False
        self._painted_zone = None

    def open(self):
        super().open()
        self._full = True
        self._fields = self.BPM_DIRTY | self.STATUS_DIRTY | self.ZONE_DIRTY
        self.status = "Searching"
        self.client.start()

    def close(self):
        super().close()
        self.client.stop()
        self._published_ms = None
        self._set_bpm(None)
        self.dirty = False

    def _set_bpm(self, bpm):
        if bpm == self.bpm:
            return
        self.bpm = bpm
        self._fields |= self.BPM_DIRTY
        zone = None if bpm is None else zone_for(bpm, self.zones)
        bounds = ""
        if bpm is None:
            label = ""
        elif self.zones is None:
            label = "Set zones"
        elif zone is None:
            label = "Below Z1" if bpm < self.zones[0][0] else "Above Z5"
        else:
            label = "Z%d" % (zone + 1)
            low, high = self.zones[zone]
            bounds = "%d-%d BPM" % (low, high)
        if label != self.zone_text or bounds != self.range_text:
            self.zone, self.zone_text, self.range_text = zone, label, bounds
            self._fields |= self.ZONE_DIRTY
        self.dirty = True

    def _set_status(self, status):
        if status != self.status:
            self.status = status
            self._fields |= self.STATUS_DIRTY
            self.dirty = True

    def _state_changed(self, status):
        if not self.visible or status == "Live":
            return
        self._set_bpm(None)
        self._set_status(status)
        if self.dirty:
            self.request_render()

    def tick(self, now):
        self.client.expire(now)
        bpm = self.client.bpm
        if bpm is None:
            return
        if (
            self.bpm is None
            or time.ticks_diff(now, self._published_ms) >= self.interval_ms
        ):
            self._published_ms = now
            self._set_bpm(bpm)
            self._set_status("Live")
            if self.dirty:
                self.request_render()

    def _line(self, display, top, height, text, size, erase=True):
        y = self.y + top
        if erase:
            display.fill_rect(self.x, y, self.w, height, COLORS["background"])
        if text:
            width = min(self.w, display.text_width(text, size))
            display.text(
                self.x + (self.w - width) // 2, y + (height - size) // 2,
                width, size, text, COLORS["text"],
                bg=COLORS["background"], font_size=size,
            )

    def _segment(self, display, index):
        width = (self.w - 24) // 5
        x = self.x + 4 + index * (width + 4)
        y = self.y + 174
        outline = COLORS["text"] if index == self.zone else COLORS["background"]
        display.fill_rect(x, y, width, 18, outline)
        display.fill_rect(x + 2, y + 2, width - 4, 14, HR_ZONE_SEGMENTS[index])

    def render(self, display):
        if not self.visible or not self.dirty:
            return
        if self._full:
            display.fill_rect(self.x, self.y, self.w, self.h, COLORS["background"])
            self._line(display, 79, 20, "BPM", 16, False)
        if self._fields & self.STATUS_DIRTY:
            self._line(display, 4, 24, self.status, 16, not self._full)
        if self._fields & self.BPM_DIRTY:
            self._line(
                display, 29, 50, "--" if self.bpm is None else str(self.bpm),
                24 if self.bpm is None else 48, not self._full,
            )
        if self._fields & self.ZONE_DIRTY:
            self._line(display, 104, 35, self.zone_text, 30, not self._full)
            self._line(display, 140, 27, self.range_text, 24, not self._full)
            for index in range(5):
                if self._full or index == self.zone or index == self._painted_zone:
                    self._segment(display, index)
            self._painted_zone = self.zone
        self._full = self.dirty = False
        self._fields = 0
