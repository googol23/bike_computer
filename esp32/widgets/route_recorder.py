import os

from events import EventType
from gpx.route_recorder import RouteRecorder

from .buttom import Buttom
from .buttom_bar import ButtomBar
from .widget import Widget


class RouteRecorderWidget(Widget):
    def __init__(self, name, x, y, w, h, recorder: RouteRecorder):
        super().__init__(name, x, y, w, h)

        self.recorder = recorder

        self.visible = False
        self.dirty = True

        self.background_color = 0x0000
        self.text_color = 0xFFFF
        self.font_size = 30
        self.padding = 5
        self.row_height = self.font_size + 2 * self.padding

        # Control panel
        control_panel_h = 66
        control_panel_w = self.w
        control_panel_y = self.y + self.h - control_panel_h

        self.buttom_bar = ButtomBar(
            "RouteRecorder_ButtomBar",
            self.x,
            control_panel_y,
            control_panel_w,
            control_panel_h,
            layout="horizontal",
        )

        self.buttom_start = Buttom(
            "RouteRecorder_ButtomStart",
            1,
            1,
            1,
            1,
            on_push=self._on_start,
            color=0x4208,
            text="Start",
        )

        self.buttom_pause = Buttom(
            "RouteRecorder_ButtomPause",
            1,
            1,
            1,
            1,
            on_push=self._on_pause_resume,
            color=0x4208,
            text="Pause",
        )

        self.buttom_stop = Buttom(
            "RouteRecorder_ButtomStop",
            1,
            1,
            1,
            1,
            on_push=self._on_stop,
            color=0x4208,
            text="Stop",
        )

        self.buttom_save = Buttom(
            "RouteRecorder_ButtomSave",
            1,
            1,
            1,
            1,
            on_push=self._on_save,
            color=0x4208,
            text="Save",
        )
        self.buttom_bar.add_buttom(self.buttom_start)
        self.buttom_bar.add_buttom(self.buttom_pause)
        self.buttom_bar.add_buttom(self.buttom_stop)
        self.buttom_bar.add_buttom(self.buttom_save)

        # Information pannel
        information_h = self.h - control_panel_h

        self.widgets = [self.buttom_bar]

    def _state_text(self):
        state = self.recorder.state

        if state == RouteRecorder.READY:
            return "READY"
        elif state == RouteRecorder.RECORDING:
            return "RECORDING"
        elif state == RouteRecorder.PAUSED:
            return "PAUSED"
        elif state == RouteRecorder.STOPPED:
            return "STOPPED"
        elif state == RouteRecorder.SAVED:
            return "SAVED"

        return "UNKNOWN"

    def _on_start(self):
        if self.recorder.start():
            self._mark_all_dirty()

    def _on_pause_resume(self):
        if self.recorder.state == RouteRecorder.RECORDING:
            changed = self.recorder.pause()

        elif self.recorder.state == RouteRecorder.PAUSED:
            changed = self.recorder.resume()

        else:
            changed = False

        if changed:
            self.buttom_pause.text.set_text(
                "Resume" if self.recorder.state == RouteRecorder.PAUSED else "Pause"
            )
            self._mark_all_dirty()

    def _on_stop(self):
        if self.recorder.stop():
            self._mark_all_dirty()

    def _on_save(self):
        if self.recorder.save():
            self._mark_all_dirty()

    def handle_touch(self, point, event_type):
        if not self.visible:
            return

        super().handle_touch(point, event_type)

    def render(self, display):
        if not self.visible or not self.dirty:
            return

        display.fill_rect(
            self.x,
            self.y,
            self.w,
            self.h,
            self.background_color,
        )

        display.text(
            self.x + self.padding,
            self.y + self.padding,
            self.w - 2 * self.padding,
            24,
            "Recorder: " + self._state_text(),
            self.text_color,
            bg=self.background_color,
            font_size=16,
        )
        self.buttom_bar.render(display)

        self.dirty = False
