from arrow_sprites import SIGN_TO_FILE, ArrowSprites
from gpx.navigation import NavigationStreamer
from gpx.utils import distance_2d_m

from theme import COLORS

from .area import AreaWidget
from .text import TextWidget
from .widget import Widget


class NavigationInfoWidget(Widget):
    ARROW_WIDTH = 128
    ARROW_HEIGHT = 128

    def __init__(self, name, x, y, w, h):
        super().__init__(name, x, y, w, h)

        self.nav_streamer: NavigationStreamer | None = None
        self.position_status = None
        self._sign = None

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

        distance_h = 24 if text_h >= 48 else 0
        self.distance = TextWidget(
            "NavInfo.distance", text_x, text_y, text_w, distance_h, "", 24, padding=0
        )
        self.distance.dirty = False
        self.desc = TextWidget(
            "NavInfo.desc",
            text_x,
            text_y + distance_h,
            text_w,
            text_h - distance_h,
            "No route selected",
            16,
        )

        self.widgets = [
            AreaWidget(
                "area",
                self.x,
                self.y,
                self.w,
                self.h,
                COLORS["background"],
            ),
            self.desc,
        ]

    def update(self, values):
        sign = None
        distance_text = ""
        if self.nav_streamer is None:
            text = "No route selected"
        elif self.position_status is not None:
            text = self.position_status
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
                sign = instruction.get("sign")
                if values is not None and "lat" in instruction and "lon" in instruction:
                    metres = distance_2d_m(
                        values[0], values[1], instruction["lat"], instruction["lon"]
                    )
                    distance_text = (
                        f"{metres / 1000:.1f} km"
                        if metres >= 1000
                        else f"{int((metres + 5) // 10) * 10} m"
                    )

        if sign != self._sign or text != self.desc.text:
            self._sign = sign
            self.desc.set_text(text)
            self.widgets[0].dirty = True
            self.desc.dirty = True
        self.distance.set_text(distance_text)
        self.dirty = self.dirty or self.widgets[0].dirty or self.distance.dirty

    def render(self, display):
        redraw_arrow = self.widgets[0].dirty
        super().render(display)
        if self.distance.dirty or (redraw_arrow and self.distance.text):
            self.distance.render(display)
        sign = self._sign
        if not redraw_arrow or not self.show_arrow or sign not in SIGN_TO_FILE:
            return
        try:
            arrow = ArrowSprites(display, sign)
        except (OSError, ValueError) as exc:
            print("Navigation arrow unavailable:", exc)
            return
        arrow.blit(self.arrow_sprite_x, self.arrow_sprite_y)
