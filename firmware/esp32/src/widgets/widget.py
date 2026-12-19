import os

from events import EventType


class Widget:
    def __init__(self, name: str, x: int, y: int, w: int, h: int, value=None):
        self.widgets: list = []
        self.name = name

        self.x = x
        self.y = y
        self.w = w
        self.h = h

        self.values: tuple = ()
        self.dirty = True
        self.visible = True

    def _mark_all_dirty(self):
        self.dirty = True
        for w in self.widgets:
            w._mark_all_dirty()

    def open(self):
        self.visible = True
        self._mark_all_dirty()

    def close(self):
        self.visible = False
        self.dirty = False

    def toggle(self):
        if self.visible:
            self.close()
        else:
            self.open()

    def contains_point(self, point: tuple[int, int] | None) -> bool:
        if point:
            return (
                self.x <= point[0] < self.x + self.w
                and self.y <= point[1] < self.y + self.h
            )
        return False

    def touch_target(self, point):
        if self.visible and self.contains_point(point):
            for widget in self.widgets:
                target = widget.touch_target(point)
                if target is not None:
                    return target
        return None

    def handle_touch(self, point: tuple[int, int], event_type: EventType | None):
        if self.visible:
            for w in self.widgets:
                w.handle_touch(point, event_type)

    def update(self, values):
        if values != self.values:
            self.values = values
            self.dirty = True

    def render(self, display):
        # print(f"rendering widget: {self.name}")

        for widget in self.widgets:
            if widget.dirty:
                # print(f"rendering widget: {widget.name}")
                widget.render(display)

        self.dirty = False
