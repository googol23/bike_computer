from theme import COLORS

from .widget import Widget

class AreaWidget(Widget):
    def __init__(self, name, x, y, w, h, color=None):
        super().__init__(name, x, y, w, h)
        self.color = COLORS["background"] if color is None else color

    def render(self, display):
        display.fill_rect(self.x, self.y, self.w, self.h, self.color)
        self.dirty = False
