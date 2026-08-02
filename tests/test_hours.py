from datetime import datetime, timezone

import utils.hours as hours_module
from utils.hours import is_within_business_hours

# Fixed "real" instant: 2024-01-01 10:30 UTC. tz_offset_minutes shifts local
# time away from this, so tests can exercise the timezone-offset behavior
# deterministically instead of depending on wall-clock time.
_FIXED_UTC = datetime(2024, 1, 1, 10, 30, tzinfo=timezone.utc)


class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return _FIXED_UTC.astimezone(tz) if tz else _FIXED_UTC


def _patch_now(monkeypatch):
    monkeypatch.setattr(hours_module, "datetime", _FixedDatetime)


def test_no_hours_configured_always_within(monkeypatch):
    _patch_now(monkeypatch)
    assert is_within_business_hours(None, None, 0) is True
    assert is_within_business_hours("09:00", None, 0) is True
    assert is_within_business_hours(None, "18:00", 0) is True


def test_within_same_day_range(monkeypatch):
    _patch_now(monkeypatch)
    # 10:30 UTC, offset 0 -> local 10:30, inside 09:00-18:00
    assert is_within_business_hours("09:00", "18:00", 0) is True


def test_outside_same_day_range(monkeypatch):
    _patch_now(monkeypatch)
    # local 10:30 is before the 12:00-18:00 window
    assert is_within_business_hours("12:00", "18:00", 0) is False


def test_start_boundary_is_inclusive(monkeypatch):
    _patch_now(monkeypatch)
    # offset -90 minutes -> local time exactly 09:00
    assert is_within_business_hours("09:00", "18:00", -90) is True


def test_end_boundary_is_inclusive(monkeypatch):
    _patch_now(monkeypatch)
    # offset +450 minutes (7h30) -> local time exactly 18:00
    assert is_within_business_hours("09:00", "18:00", 450) is True


def test_overnight_range_within(monkeypatch):
    _patch_now(monkeypatch)
    # offset +780 minutes (13h) -> local time 23:30, inside 22:00-06:00
    assert is_within_business_hours("22:00", "06:00", 780) is True


def test_overnight_range_within_early_morning(monkeypatch):
    _patch_now(monkeypatch)
    # offset +120 minutes -> local time 12:30... use -510 to land at 02:00
    assert is_within_business_hours("22:00", "06:00", -510) is True


def test_overnight_range_outside(monkeypatch):
    _patch_now(monkeypatch)
    # offset +120 minutes -> local time 12:30, outside 22:00-06:00
    assert is_within_business_hours("22:00", "06:00", 120) is False


def test_invalid_format_fails_open(monkeypatch):
    _patch_now(monkeypatch)
    # minute 99 is out of range -> dt_time() raises ValueError, caught -> True
    assert is_within_business_hours("09:99", "18:00", 0) is True
    assert is_within_business_hours("not-a-time", "18:00", 0) is True
