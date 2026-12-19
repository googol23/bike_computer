"""The central HR panel and its display cadence."""

import time

import settings
from ble_hr_client import HeartRateClient, _MAX_MS
from theme import COLORS, HR_ZONE_SEGMENTS

from .buttom import Buttom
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
        self._picking = False
        self._page = 0
        self._controls_enabled = True
        self.connect_button = Buttom("HR_CONNECT", x + 5, y + 168, 90, 34,
                                     on_push=self._open_picker, text="Connect", text_padding=2)
        self._rows = [
            Buttom("HR_SENSOR", x + 5, y + 30 + 40 * i, w - 10, 36,
                   on_push=lambda i=i: self._choose(i), text="Sensor")
            for i in range(3)
        ]
        self._back = Buttom("HR_BACK", x + 5, y + 168, 90, 34,
                            on_push=self._leave_picker, text="Back")
        self._rescan = Buttom("HR_RESCAN", x + 105, y + 168, 90, 34,
                              on_push=self._open_picker, text="Rescan")
        self._next = Buttom("HR_NEXT", x + 205, y + 168, 90, 34,
                            on_push=self._next_page, text="Next")
        self._picker_buttons = tuple(self._rows) + (self._back, self._rescan, self._next)
        self._sync_controls()

    def open(self):
        super().open()
        self._full = True
        self._fields = self.BPM_DIRTY | self.STATUS_DIRTY | self.ZONE_DIRTY
        self.status = "Searching"
        self._picking = False
        self._sync_controls()
        self.client.start()

    def close(self):
        super().close()
        self.client.stop()
        self._picking = False
        self._sync_controls()
        self._published_ms = None
        self._set_bpm(None)
        self.dirty = False

    def _sync_controls(self):
        self.connect_button.visible = not self._picking
        self.connect_button.enabled = self._controls_enabled
        self.connect_button.dirty = True
        self.widgets = self._picker_buttons if self._picking else (self.connect_button,)
        count = len(self.client.candidates)
        for i, button in enumerate(self._rows):
            index = self._page * len(self._rows) + i
            button.visible = self._picking and index < count
            button.enabled = self._controls_enabled
        self._next.enabled = self._controls_enabled and count > len(self._rows)
        self._rescan.enabled = self._controls_enabled and self.status != "Searching"
        self._back.enabled = self._controls_enabled

    def _render_sensor_row(self, display, button, index):
        device, name = self.client.candidates[index]
        address = getattr(device, "addr", b"")
        suffix = " [%02X%02X%02X]" % tuple(address[-3:]) if len(address) >= 3 else ""
        name = (name or "HR sensor")[:24]
        available = button.w - 2 * button.text.padding
        while name and display.text_width(name + suffix, button.text.font_size) > available:
            name = name[:-1]
        button.text.set_text(name + suffix)
        button.render(display)

    def set_controls_enabled(self, enabled):
        if enabled != self._controls_enabled:
            self._controls_enabled = enabled
            if self._picking and not enabled:
                self._leave_picker()
            else:
                self._sync_controls()
                if self.visible:
                    self.dirty = True
                    self.request_render()

    def _open_picker(self):
        if not self._controls_enabled:
            return
        self.client.stop()
        self._picking = True
        self._page = 0
        self._set_bpm(None)
        self._set_status("Searching")
        self._refresh_picker()
        self.client.start(pick=True)

    def _refresh_picker(self):
        self._sync_controls()
        self._full = self.dirty = True
        self.request_render()

    def _leave_picker(self):
        self.client.stop()
        self.open()
        self.request_render()

    def _next_page(self):
        self._page = 1 - self._page
        self._refresh_picker()

    def _choose(self, row):
        index = self._page * len(self._rows) + row
        if self._controls_enabled and index < len(self.client.candidates):
            device, _ = self.client.candidates[index]
            self.client.select_device(device)
            self._leave_picker()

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
        if self._picking:
            self._refresh_picker()
            return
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
        width = (self.w - 124) // 5
        x = self.x + 105 + index * (width + 4)
        y = self.y + 177
        outline = COLORS["text"] if index == self.zone else COLORS["background"]
        display.fill_rect(x, y, width, 18, outline)
        display.fill_rect(x + 2, y + 2, width - 4, 14, HR_ZONE_SEGMENTS[index])

    def render(self, display):
        if not self.visible or not self.dirty:
            return
        if self._picking:
            if self._full:
                display.fill_rect(self.x, self.y, self.w, self.h, COLORS["background"])
                status = "First 6 sensors" if self.client.more_sensors else self.status
                self._line(display, 4, 24, status, 16, False)
                for i, button in enumerate(self._rows):
                    if button.visible:
                        self._render_sensor_row(display, button, self._page * len(self._rows) + i)
                for button in (self._back, self._rescan, self._next):
                    button.render(display)
            self._full = self.dirty = False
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
        if self.connect_button.dirty:
            self.connect_button.render(display)
        self._full = self.dirty = False
        self._fields = 0
