import threading

_lock = threading.Lock()
_timers: dict = {}


def schedule(key, delay_seconds: float, callback) -> None:
    """
    (Re)schedules callback to fire after delay_seconds with no further calls
    for the same key — each call cancels the previous timer, so a burst of
    calls collapses into a single firing, delay_seconds after the last one.
    """
    with _lock:
        existing = _timers.get(key)
        if existing:
            existing.cancel()

        def _run():
            with _lock:
                _timers.pop(key, None)
            callback()

        timer = threading.Timer(delay_seconds, _run)
        timer.daemon = True
        _timers[key] = timer
        timer.start()


def cancel(key) -> None:
    with _lock:
        existing = _timers.pop(key, None)
    if existing:
        existing.cancel()
