from events import EventType
from widgets.buttom import Buttom


class Hud:
    def __init__(self, display):
        self.widgets = {}
        self.display = display
        self.modal = None
        self._button_feedback = None

    def add_widget(self, widget):
        self.widgets[widget.name] = widget

    def touch_target(self, point):
        if self.modal is not None and self.modal.visible:
            return self.modal.touch_target(point)
        for widget in self.widgets.values():
            target = widget.touch_target(point)
            if target is not None:
                return target
        return None

    def tap(self, point):
        if self.modal is not None and self.modal.visible:
            self.modal.handle_touch(point, EventType.SINGLE_TAP)
            return
        target = self.touch_target(point)
        if target is not None:
            target.handle_touch(point, EventType.SINGLE_TAP)

    def set_button_pressed(self, target, point, pressed):
        if not isinstance(target, Buttom) or target.pressed == pressed:
            return False
        target.pressed = pressed
        self._button_feedback = (target, point)
        return True

    def render(self):
        for widget in self.widgets.values():
            if widget.dirty:
                widget.render(self.display)
        # Nested buttons need feedback without repainting the entire picker
        # or recorder. Recheck ownership in case a modal or panel replaced it.
        if self._button_feedback is not None:
            target, point = self._button_feedback
            self._button_feedback = None
            if self.touch_target(point) is target:
                target.render(self.display)
