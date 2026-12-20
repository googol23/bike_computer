import os

from events import EventType
from gpx.route_recorder import RouteRecorder
from theme import COLORS

from .buttom import Buttom
from .buttom_bar import ButtomBar
from .widget import Widget


class RouteRecorderWidget(Widget):
    def __init__(
        self,
        name,
        x,
        y,
        w,
        h,
        recorder: RouteRecorder,
        can_record=True,
        on_brightness=None,
        brightness=65,
        on_sleep=None,
    ):
        super().__init__(name, x, y, w, h)

        self.recorder = recorder
        self.can_record = can_record
        self.error = None
        self._on_brightness = on_brightness

        self.visible = False
        self.dirty = True

        self.background_color = COLORS["background"]
        self.text_color = COLORS["text"]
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
            text="Start",
        )

        self.buttom_pause = Buttom(
            "RouteRecorder_ButtomPause",
            1,
            1,
            1,
            1,
            on_push=self._on_pause_resume,
            text="Pause",
        )

        self.buttom_stop = Buttom(
            "RouteRecorder_ButtomStop",
            1,
            1,
            1,
            1,
            on_push=self._on_stop,
            text="Stop",
        )

        self.buttom_save = Buttom(
            "RouteRecorder_ButtomSave",
            1,
            1,
            1,
            1,
            on_push=self._on_save,
            text="Save",
        )
        self.buttom_bar.add_buttom(self.buttom_start)
        self.buttom_bar.add_buttom(self.buttom_pause)
        self.buttom_bar.add_buttom(self.buttom_stop)
        self.buttom_bar.add_buttom(self.buttom_save)

        self.widgets = [self.buttom_bar]
        self.brightness_button = None
        if on_brightness is not None:
            self.brightness_button = Buttom(
                "Brightness",
                x + 5,
                y + 90,
                w - 115 if on_sleep else w - 10,
                56,
                on_push=self._change_brightness,
                text=f"Brightness {brightness}%",
            )
            self.widgets.append(self.brightness_button)
        if on_sleep:
            self.widgets.append(
                Buttom(
                    "Sleep",
                    x + w - 105,
                    y + 90,
                    100,
                    56,
                    on_push=on_sleep,
                    text="Sleep",
                )
            )
        self._sync_controls()

    def _change_brightness(self):
        value = self._on_brightness()
        self.brightness_button.text.set_text(f"Brightness {value}%")
        self._mark_all_dirty()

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
        return "ERROR"

    def _sync_controls(self):
        state = self.recorder.state
        has_points = self.recorder.has_points
        self.buttom_start.enabled = self.can_record and (
            state in (RouteRecorder.READY, RouteRecorder.SAVED)
            or (state == RouteRecorder.STOPPED and not has_points)
        )
        active = state in (RouteRecorder.RECORDING, RouteRecorder.PAUSED)
        self.buttom_pause.enabled = self.buttom_stop.enabled = active
        self.buttom_save.enabled = state == RouteRecorder.STOPPED and has_points
        self.buttom_pause.text.set_text(
            "Resume" if state == RouteRecorder.PAUSED else "Pause"
        )

    def show_error(self, message):
        self.error = message
        self._sync_controls()
        self._mark_all_dirty()

    def _apply(self, action, error):
        try:
            if action():
                self.show_error(None)
        except OSError as exc:
            print(error, exc)
            self.show_error(error)

    def _on_start(self):
        self._apply(self.recorder.start, "Could not start recording")

    def _on_pause_resume(self):
        action = (
            self.recorder.resume
            if self.recorder.state == RouteRecorder.PAUSED
            else self.recorder.pause
        )
        self._apply(action, "Could not change recording state")

    def _on_stop(self):
        self._apply(self.recorder.stop, "Stop failed; ride kept as .part")

    def _on_save(self):
        self._apply(self.recorder.save, "Save failed; tap Save to retry")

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
        message = self.error
        if not message and not self.can_record:
            message = "GNSS required to record"
        elif (
            not message
            and self.recorder.state == RouteRecorder.STOPPED
            and not self.recorder.has_points
        ):
            message = "No GPS points to save"
        if message:
            display.text(
                self.x + self.padding,
                self.y + 35,
                self.w - 2 * self.padding,
                54,
                message,
                self.text_color,
                bg=self.background_color,
                font_size=16,
            )
        for widget in self.widgets:
            widget.render(display)

        self.dirty = False
