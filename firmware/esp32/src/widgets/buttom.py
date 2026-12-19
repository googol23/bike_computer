from events import EventType
from theme import REFERENCE_SWATCHES, button_palette, palette_for, selected_mode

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
        corner_radius=12,
    ):
        super().__init__(name, x, y, w, h)
        self.on_push = on_push
        self.enabled = True
        self.pressed = False
        self.corner_radius = corner_radius
        mode = selected_mode()
        fill, self.foreground, self.disabled_color, self.disabled_foreground = button_palette(mode)
        self.color = fill if color is None else color
        self.pressed_color = palette_for(mode)["button_pressed_fill"]
        self.show_reference = mode == "debug"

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

    def _fill(self, display, color, radius):
        x, y, w, h = self.x, self.y, self.w, self.h
        display.fill_rect(x, y + radius, w, h - 2 * radius, color)
        # Sample the quarter circle at pixel centers. Mirroring each row
        # rounds all four corners without a mask or per-pixel drawing.
        inset = radius
        diameter = 2 * radius
        for row in range(radius):
            dy = diameter - 2 * row - 1
            while inset and (diameter - 2 * inset + 1) ** 2 <= diameter * diameter - dy * dy:
                inset -= 1
            display.fill_rect(x + inset, y + row, w - 2 * inset, 1, color)
            display.fill_rect(x + inset, y + h - 1 - row, w - 2 * inset, 1, color)

    def render(self, display):
        if not self.enabled:
            color = self.disabled_color
        elif self.pressed:
            color = self.pressed_color
        else:
            color = self.color
        radius = max(0, min(self.corner_radius, (self.w - 1) // 2, (self.h - 1) // 2))
        if self.text:
            # TextWidget paints a background, so keep its full box inside
            # the square-sided center band and leave the corner rows alone.
            label_height = self.text.font_size + 2 * self.text.padding
            radius = min(radius, max(0, (self.h - label_height) // 2))
        self._fill(display, color, radius)
        if self.text:
            self.text.x = self.x
            self.text.y = self.y + radius
            self.text.w = self.w
            self.text.h = self.h - 2 * radius
            self.text.vcenter = True
            self.text.background = color
            self.text.foreground = self.foreground if self.enabled else self.disabled_foreground
            self.text.render(display)
        if self.show_reference and self.w >= 56 and self.h >= 50:
            # Paint after the label so its background cannot erase the strip.
            width = min(24, (self.w - 24) // len(REFERENCE_SWATCHES))
            x = self.x + (self.w - width * len(REFERENCE_SWATCHES)) // 2
            for swatch in REFERENCE_SWATCHES:
                display.fill_rect(x, self.y + self.h - 14, width, 8, swatch)
                x += width
        self.dirty = False
