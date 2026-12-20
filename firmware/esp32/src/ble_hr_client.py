"""On-demand BLE Heart Rate Service client; no display or GPS dependency."""

import asyncio
import time

import settings

# MicroPython ticks_diff intervals must fit strictly inside half the period.
_MAX_MS = (1 << 29) - 1
MAX_SENSORS = 6


def timing_ms(value, default):
    return value if type(value) is int and 0 < value <= _MAX_MS else default


def decode_measurement(data):
    if len(data) < 2:
        return None
    flags = data[0]
    if (flags & 6) == 4:  # Contact detection supported, but no contact.
        return None
    bpm = data[1]
    if flags & 1:
        if len(data) < 3:
            return None
        bpm |= data[2] << 8
    return bpm or None


def _load_ble():
    import aioble
    from aioble import central, client  # Separate optional packages.
    from aioble.core import ble
    from aioble.device import DeviceTimeout
    from bluetooth import UUID

    # The scanner is exported by aioble-central; client is a separate package.
    if not hasattr(central, "scan") or not hasattr(client, "ClientCharacteristic"):
        raise ImportError("aioble central/client support")
    return central, UUID(0x180D), UUID(0x2A37), ble, DeviceTimeout, (
        OSError, ValueError, asyncio.TimeoutError,
        aioble.DeviceDisconnectedError, aioble.GattError,
    )


class HeartRateClient:
    def __init__(self, changed):
        self.changed = changed
        self.status = "Idle"
        self.bpm = self.received_ms = self._subscribed_ms = None
        self.stale_ms = timing_ms(settings.HR_STALE_MS, 10000)
        self.scan_ms = timing_ms(settings.HR_SCAN_MS, 3000)
        cap = timing_ms(settings.HR_RETRY_MAX_MS, 60000)
        self.retry_ms = min(timing_ms(settings.HR_RETRY_MS, 15000), cap)
        self.retry_max_ms = cap
        self.name = settings.HR_DEVICE_NAME or None
        self.candidates = ()
        self.more_sensors = False
        self.preferred_device = None
        self._pick = False
        self._session = 0
        self._visible = False
        self._task = None
        self._running = self._cleaning = self._interrupted = False

    def start(self, pick=False):
        if not self._visible:
            self._pick = pick
            self._visible = True
            self._session += 1
            self.status = "Searching"
            self._start_worker()

    def _start_worker(self):
        if self._task is None:
            self._task = asyncio.create_task(self._run(self._session))

    def stop(self):
        self._visible = False
        self._session += 1
        self.status = "Idle"
        self.candidates = ()
        self.more_sensors = False
        self._clear()
        self._interrupt()

    def _interrupt(self):
        if self._running and not self._cleaning and not self._interrupted:
            self._interrupted = True
            self._task.cancel()

    def _current(self, session):
        return self._visible and session == self._session

    def _clear(self):
        self.bpm = self.received_ms = self._subscribed_ms = None

    def _state(self, session, status):
        if self._current(session) and self.status != status:
            self.status = status
            self.changed(status)

    def _expired(self, now):
        since = self.received_ms
        if since is None:
            since = self._subscribed_ms
        return since is not None and time.ticks_diff(now, since) >= self.stale_ms

    def expire(self, now):
        # The existing status task is the watchdog. Cancelling a blocked wait
        # here avoids aioble's timeout task allocation on every notification.
        if self._expired(now):
            self._clear()
            self._state(self._session, "Signal lost")
            self._interrupt()

    async def _select(self, scanner, service_uuid):
        device = None
        ambiguous = False
        async for result in scanner:
            if not result.connectable:
                continue
            if self.preferred_device is not None:
                if result.device != self.preferred_device:
                    continue
            elif self.name is not None:
                if result.name() != self.name:
                    continue
            elif service_uuid not in result.services():
                continue
            if device is not None and device != result.device:
                ambiguous = True
            device = result.device
        return (None, "Select sensor") if ambiguous else (device, "No sensor")

    async def _collect(self, scanner, service_uuid):
        sensors = []
        more = False
        async for result in scanner:
            if not result.connectable:
                continue
            for index, (device, name) in enumerate(sensors):
                if result.device == device:
                    if not name:
                        sensors[index] = (device, result.name())
                    break
            else:
                name = result.name()
                if service_uuid not in result.services() and not (self.name and name == self.name):
                    continue
                if len(sensors) < MAX_SENSORS:
                    sensors.append((result.device, name))
                else:
                    more = True
        return tuple(sensors), more

    def select_device(self, device):
        self.preferred_device = device

    async def _discover(self, central, service_uuid, timeout, pick=False):
        # A configured name may be delivered in the scan response.
        scanner = central.scan(
            self.scan_ms, interval_us=60000, window_us=30000,
            active=pick or self.name is not None,
        )
        try:
            # Keep scan operations in this worker so cancellation cannot
            # leave a detached asyncio.wait_for child during teardown.
            with timeout(None, min(self.scan_ms + 200, _MAX_MS)):
                await scanner.__aenter__()
                if pick:
                    return await self._collect(scanner, service_uuid)
                return await self._select(scanner, service_uuid)
        finally:
            # __aexit__ stops the controller scan, then waits for its done IRQ.
            self._cleaning = True
            try:
                with timeout(None, 1000):
                    await scanner.__aexit__(None, None, None)
            finally:
                # aioble can retain a finished scanner if the done IRQ won
                # the race with cancellation, or failed to arrive. Drop only
                # our scanner after its context has attempted controller stop.
                if getattr(central, "_active_scanner", None) is scanner:
                    central._active_scanner = None
                self._cleaning = False

    async def _run(self, session):
        ble = None
        self._running = True
        try:
            if not self._current(session):
                return
            try:
                central, service_uuid, measurement_uuid, ble, timeout, errors = _load_ble()
            except (ImportError, AttributeError):
                self._state(session, "BLE unavailable")
                return
            if self._pick:
                try:
                    candidates, more = await self._discover(central, service_uuid, timeout, pick=True)
                except errors:
                    self._state(session, "Scan failed")
                else:
                    if self._current(session):
                        self.candidates, self.more_sensors = candidates, more
                        self._state(session, "Choose sensor" if candidates else "No sensor")
                return
            delay = self.retry_ms
            while self._current(session):
                connection = None
                failure = "No sensor"
                self._state(session, "Searching")
                try:
                    device, failure = await self._discover(central, service_uuid, timeout)
                    if device is not None and self._current(session):
                        failure = "Disconnected"
                        self._state(session, "Connecting")
                        try:
                            connection = await device.connect(
                                timeout_ms=5000, scan_duration_ms=5000
                            )
                        finally:
                            if connection is None:
                                # aioble removes its pending device on cancellation;
                                # explicitly cancel the controller's initiation too.
                                try:
                                    ble.gap_connect(None)
                                except OSError:
                                    pass
                                # A connect IRQ can win just before cancellation
                                # reaches aioble's waiter. Its device task has not
                                # started in that case, so release that handle here.
                                pending = getattr(device, "_connection", None)
                                if pending is not None and pending.is_connected():
                                    try:
                                        ble.gap_disconnect(pending._conn_handle)
                                    except OSError:
                                        pass
                        # Some aioble versions accept a discovery timeout but
                        # do not implement it inside the discovery iterator.
                        with connection.timeout(2000):
                            service = await connection.service(service_uuid)
                        measurement = None
                        if service is not None:
                            with connection.timeout(2000):
                                measurement = await service.characteristic(measurement_uuid)
                        if measurement is None:
                            failure = "No HR service"
                        else:
                            with connection.timeout(4000):
                                await measurement.subscribe(notify=True)
                            self._subscribed_ms = time.ticks_ms()
                            self._state(session, "Waiting")
                            while self._current(session) and connection.is_connected():
                                data = await measurement.notified()
                                now = time.ticks_ms()
                                if self._expired(now):
                                    failure = "Signal lost"
                                    break
                                bpm = decode_measurement(data)
                                if bpm is not None and self._current(session):
                                    self.bpm = bpm
                                    self.received_ms = now
                                    delay = self.retry_ms
                                    self._state(session, "Live")
                except asyncio.CancelledError:
                    if not (self._interrupted and self._current(session)):
                        raise
                    failure = "Signal lost"
                except errors:
                    pass
                finally:
                    self._cleaning = True
                    self._interrupted = False
                    self._clear()
                    self._state(session, failure)
                    try:
                        if connection is not None:
                            await connection.disconnect(timeout_ms=2000)
                    except errors:
                        pass
                    finally:
                        self._cleaning = False
                if self._current(session):
                    await asyncio.sleep_ms(delay)
                    delay = min(delay * 2, self.retry_max_ms)
        finally:
            self._running = self._interrupted = False
            self._task = None
            if self._visible and session != self._session:
                self._start_worker()
            elif ble is not None:
                # HR is currently the only BLE user. Release the controller
                # after scan/connection cleanup, never during a picker restart.
                try:
                    import aioble

                    aioble.stop()
                except (ImportError, AttributeError, OSError):
                    pass
