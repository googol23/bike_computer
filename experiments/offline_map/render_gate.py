"""Experimental coalescing of nonurgent UI work near the next replay fix."""


class ReplayRenderEvent:
    def __init__(self, event, app, clock, wake, wait_timeout, window_us=100000):
        if window_us <= 0:
            raise ValueError("Invalid coalescing window")
        self.event, self.app, self.clock = event, app, clock
        self.wake, self.wait_timeout = wake, wait_timeout
        self.window_us = window_us
        self.coalesced = 0

    def urgent(self):
        app = self.app
        return (
            app.pending is not None
            or app.tap_pending is not None
            or app.touch_handler.active
            or app.hud._button_feedback is not None
            or app.finished.is_set()
        )

    def set(self):
        self.event.set()
        if self.urgent():
            self.wake.set()

    def clear(self):
        self.event.clear()

    def is_set(self):
        return self.event.is_set()

    async def wait(self):
        await self.event.wait()
        app = self.app
        if self.urgent() or app.next_fix_due_us is None:
            return
        remaining = self.clock.ticks_diff(app.next_fix_due_us, self.clock.ticks_us())
        if 0 < remaining <= self.window_us:
            self.coalesced += 1
            self.wake.clear()
            # A newly published fix, tap or press feedback interrupts the wait.
            # The timeout just bounds the wait if no urgent request arrives.
            await self.wait_timeout(self.wake, (remaining + 999) // 1000 + 1)
