from events import EventType

from .text import TextWidget
from .widget import Widget


class Buttom(Widget):
    def __init__(
        self,
        name,
        x,
        y,
        w,
        h,
        on_push=None,
        color=None,
        text: str | None = None,
        font_size=16,
        text_padding=4,
    ):
        super().__init__(name, x, y, w, h)
        self.on_push = on_push
        self.enabled = True
        self.color = color if color else 0xFFFF

        self.text = (
            TextWidget(
                name + "_text",
                x,
                y,
                w,
                h,
                text=text,
                font_size=font_size,
                align="center",
                padding=text_padding,
            )
            if text
            else None
        )

    def touch_target(self, point):
        if (
            self.visible
            and self.enabled
            and self.on_push
            and self.contains_point(point)
        ):
            return self
        return None

    def handle_touch(self, point, event_type):
        if event_type == EventType.SINGLE_TAP and self.touch_target(point) is self:
            self.on_push()

    def render(self, display):
        display.fill_rect(
            self.x,
            self.y,
            self.w,
            self.h,
            self.color if self.enabled else 0x2104,
        )
        if self.text:
            self.text.x = self.x
            self.text.y = self.y
            self.text.w = self.w
            self.text.h = self.h
            self.text.vcenter = True
            self.text.background = self.color if self.enabled else 0x2104
            self.text.render(display)
        self.dirty = False
