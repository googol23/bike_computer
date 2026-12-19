class TouchHandler:
    """Turn two stable contact samples and two release samples into one tap."""

    def __init__(self, hit_test, on_tap, on_press=None):
        self.hit_test = hit_test
        self.on_tap = on_tap
        self.on_press = on_press
        self._reset()

    @property
    def active(self):
        return bool(self._samples)

    def _reset(self):
        self._target = None
        self._samples = 0
        self._released = 0
        self._cancelled = False
        self._last_point = None

    def _feedback(self, pressed):
        if self.on_press is not None and self._target is not None:
            self.on_press(self._target, self._last_point, pressed)

    def _cancel(self):
        if not self._cancelled:
            self._feedback(False)
            self._cancelled = True

    def update(self, point):
        if point is None:
            if not self._samples:
                return
            self._released += 1
            if self._released < 2:
                return
            target = (
                self._target if self._samples >= 2 and not self._cancelled else None
            )
            point = self._last_point
            if not self._cancelled:
                self._feedback(False)
            self._reset()
            if target is not None and self.hit_test(point) is target:
                self.on_tap(point)
            return

        self._released = 0
        if point is False:
            self._samples = 1
            self._cancel()
            return
        if self._cancelled:
            return
        target = self.hit_test(point)
        if not self._samples:
            self._target = target
            self._samples = 1
            self._last_point = point
            self._feedback(True)
        elif target is not self._target:
            self._cancel()
        else:
            self._samples = 2
        self._last_point = point
