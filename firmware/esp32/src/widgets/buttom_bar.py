from .buttom import Buttom
from .widget import Widget


class ButtomBar(Widget):
    LAYOUTS = ["horizontal", "vertical"]

    def __init__(
        self,
        name,
        x,
        y,
        w,
        h,
        buttons: list[Buttom] | None = None,
        layout: str = "horizontal",
    ):
        super().__init__(name, x, y, w, h)

        self.widgets = buttons if buttons is not None else []
        self.padding = 5
        self.layout = layout

        self._recalculate_buttoms()

    @property
    def n_buttoms(self) -> int:
        return len(self.widgets)

    def add_buttom(self, buttom: Buttom):
        self.widgets.append(buttom)
        self._recalculate_buttoms()

    def set_layout(self, layout: str) -> None:
        if layout not in self.LAYOUTS:
            raise ValueError(f"Invalid layout: {layout}")
        self.layout = layout
        self._recalculate_buttoms()

    def _recalculate_buttoms(self) -> None:
        if self.n_buttoms == 0:
            return

        self._mark_all_dirty()
        if self.layout == "horizontal":
            buttom_w = (self.w - (self.n_buttoms + 1) * self.padding) // self.n_buttoms

            buttom_h = self.h - 2 * self.padding

            for i, buttom in enumerate(self.widgets):
                buttom.w = buttom_w
                buttom.h = buttom_h
                buttom.x = self.x + self.padding + i * (buttom_w + self.padding)
                buttom.y = self.y + self.padding

        elif self.layout == "vertical":
            buttom_w = self.w - 2 * self.padding

            buttom_h = (self.h - (self.n_buttoms + 1) * self.padding) // self.n_buttoms

            for i, buttom in enumerate(self.widgets):
                buttom.w = buttom_w
                buttom.h = buttom_h
                buttom.x = self.x + self.padding
                buttom.y = self.y + self.padding + i * (buttom_h + self.padding)
