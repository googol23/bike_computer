from arrow_sprites import SIGN_TO_FILE, ArrowSprites
from gpx.navigation import NavigationStreamer

from .area import AreaWidget
from .text import TextWidget
from .widget import Widget


class NavigationInfoWidget(Widget):
    ARROW_WIDTH = 128
    ARROW_HEIGHT = 128

    def __init__(self, name, x, y, w, h):
        super().__init__(name, x, y, w, h)

        self.nav_streamer: NavigationStreamer | None = None

        margin = 2

        text_x = self.x + margin
        text_y = self.y + margin
        text_w = self.w - 2 * margin

        # On small panels, show the description rather than an overlapping arrow.
        self.show_arrow = (
            self.w >= self.ARROW_WIDTH
            and self.h >= self.ARROW_HEIGHT + 3 * margin + 24 + 8
        )
        text_h = (
            self.h - self.ARROW_HEIGHT - 3 * margin
            if self.show_arrow
            else self.h - 2 * margin
        )

        self.arrow_sprite_x = self.x + (self.w - self.ARROW_WIDTH) // 2

        self.arrow_sprite_y = self.y + self.h - self.ARROW_HEIGHT - margin

        self.desc = TextWidget(
            "NavInfo.desc", text_x, text_y, text_w, text_h, "No route selected", 24
        )

        self.widgets = [
            AreaWidget(
                "area",
                self.x,
                self.y,
                self.w,
                self.h,
                0x0000,
            ),
            self.desc,
        ]

    def update(self, values):
        if self.nav_streamer is None:
            text = "No route selected"
        else:
            instruction = self.nav_streamer.get_current()
            if instruction is None:
                text = (
                    "Navigation complete"
                    if self.nav_streamer.nav_pts
                    else "No instructions available"
                )
            else:
                text = instruction.get("desc") or "Instruction unavailable"

        self.desc.text = text
        # Clearing the entire panel also removes an arrow from the previous instruction.
        self.widgets[0].dirty = True
        self.desc.dirty = True
        self.dirty = True

    def render(self, display):
        super().render(display)

        if not self.show_arrow or self.nav_streamer is None:
            return
        instruction = self.nav_streamer.get_current()
        if instruction is None:
            return
        sign = instruction.get("sign")
        if sign not in SIGN_TO_FILE:
            return
        try:
            arrow = ArrowSprites(display, sign)
        except (OSError, ValueError) as exc:
            print("Navigation arrow unavailable:", exc)
            return
        arrow.blit(self.arrow_sprite_x, self.arrow_sprite_y)
