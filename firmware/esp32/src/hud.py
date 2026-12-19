from events import EventType


class Hud:
    def __init__(self, display):
        self.widgets = {}
        self.display = display
        self.modal = None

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

    def render(self):
        for widget in self.widgets.values():
            if widget.dirty:
                widget.render(self.display)
