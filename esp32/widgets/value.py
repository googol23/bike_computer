from theme import COLORS

from .area import AreaWidget
from .text import TextWidget
from .widget import Widget


class ValueWidget(Widget):
    def __init__(
        self, name, x, y, w, h, value=0, label=None, units=None, value_font_size=30
    ):
        super().__init__(name, x, y, w, h, value)

        self._last_value = value
        self.label = label if label else name
        self.units = units if units else ""

        label_font_size = 8
        padding = 8

        label_width_pxl = len(self.label) * label_font_size + 10
        label_width_pxl = label_width_pxl if label_width_pxl < self.w else self.w

        # label alignment top-center
        label_x_0 = x + (self.w - label_width_pxl) // 2

        # units alignment top-right
        units_width_pxl = len(units) * label_font_size if units else 0
        units_x_0 = self.x + self.w - units_width_pxl - padding

        # value alignment center-center
        value_x_0 = self.x + padding
        value_y_0 = self.y + label_font_size + padding
        value_width_pxl = self.w - 2 * padding - units_width_pxl
        values_h = h - label_font_size - padding

        self.backg_widget = AreaWidget(
            ("Background " + name), self.x, self.y, self.w, self.h, COLORS["background"]
        )

        self.label_widget = TextWidget(
            ("Label " + name),
            label_x_0,
            self.y,
            label_width_pxl,
            label_font_size + 8,
            self.label,
            font_size=8,
            padding=2,
            align="center",
        )

        self.value_widget = TextWidget(
            ("Value " + name),
            value_x_0,
            value_y_0,
            value_width_pxl,
            values_h,
            "--" if value is None else f"{value:.2f}",
            font_size=value_font_size,
            align="center" if value_font_size >= 48 else "left",
            padding=0,
        )

        self.units_widget = TextWidget(
            ("Units " + name),
            units_x_0,
            value_y_0,
            units_width_pxl,
            label_font_size,
            self.units,
            font_size=8,
            padding=0,
            align="center",
        )

        self.widgets = [
            self.backg_widget,
            self.label_widget,
            self.value_widget,
            self.units_widget,
        ]

        self.formater = None

    def format_value(self, value):
        if value is None:
            return "--"
        return f"{value:.2f}" if self.formater is None else self.formater(value)

    def set_formater(self, formater):
        self.formater = formater
        self.value_widget.text = self.format_value(self._last_value)
        self.value_widget.dirty = True
        self.dirty = True

    def update(self, values):
        value = values[0]
        if self._last_value != value:
            self._last_value = value
            text = self.format_value(value)
            if text != self.value_widget.text:
                self.value_widget.set_text(text)
                self.dirty = True

    def render(self, display):
        super().render(display)
