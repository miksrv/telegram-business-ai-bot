import threading
import time

from services import debounce


def test_schedule_fires_callback_after_delay():
    event = threading.Event()
    debounce.schedule("key-1", 0.05, event.set)
    assert event.wait(timeout=1)


def test_schedule_collapses_rapid_calls_into_one_firing():
    calls = []
    key = "key-2"
    for _ in range(5):
        debounce.schedule(key, 0.05, lambda: calls.append(1))
        time.sleep(0.01)  # well under the delay — each call should cancel the previous timer

    time.sleep(0.3)
    assert calls == [1]


def test_cancel_prevents_firing():
    calls = []
    key = "key-3"
    debounce.schedule(key, 0.05, lambda: calls.append(1))
    debounce.cancel(key)
    time.sleep(0.2)
    assert calls == []


def test_cancel_on_unknown_key_is_a_noop():
    debounce.cancel("does-not-exist")  # must not raise
