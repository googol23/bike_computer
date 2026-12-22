"""Experimental finite-replay GC scheduling; no claim of general RT safety."""


class SlackGC:
    def __init__(self, gc, clock, threshold=256 * 1024, margin_us=20000):
        if threshold <= 0 or margin_us < 0:
            raise ValueError("Invalid GC budget settings")
        self.gc, self.clock = gc, clock
        self.threshold, self.margin_us = threshold, margin_us
        self.started = False
        self.count = self.total_us = self.max_us = self.deferred = 0
        self.initial_us = 0

    def start(self):
        self.was_enabled = self.gc.isenabled()
        began = self.clock.ticks_us()
        self.gc.collect()
        self.initial_us = self.clock.ticks_diff(self.clock.ticks_us(), began)
        self.last_allocated = self.gc.mem_alloc()
        self.gc.disable()
        self.started = True

    def poll(self, deadline):
        if not self.started or deadline is None:
            return 0
        if self.gc.mem_alloc() - self.last_allocated < self.threshold:
            return 0
        estimate = max(self.initial_us, self.max_us)
        budget = estimate * 5 // 4 + self.margin_us
        if self.clock.ticks_diff(deadline, self.clock.ticks_us()) <= budget:
            self.deferred += 1
            return 0
        began = self.clock.ticks_us()
        self.gc.collect()
        duration = self.clock.ticks_diff(self.clock.ticks_us(), began)
        self.last_allocated = self.gc.mem_alloc()
        self.count += 1
        self.total_us += duration
        self.max_us = max(self.max_us, duration)
        return duration

    def restore(self):
        if self.started:
            if self.was_enabled:
                self.gc.enable()
            self.started = False
