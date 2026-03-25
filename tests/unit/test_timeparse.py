"""Unit tests for the natural language time parser."""

import pytest
from datetime import datetime, timezone, timedelta
from neuroshell.utils.timeparse import parse_relative_time


def _now():
    return datetime.now(timezone.utc)


def test_in_minutes():
    result = parse_relative_time("in 30 minutes")
    assert result is not None
    diff = result - _now()
    assert 29 * 60 < diff.total_seconds() < 31 * 60


def test_in_hours():
    result = parse_relative_time("in 2 hours")
    assert result is not None
    diff = result - _now()
    assert 1.9 * 3600 < diff.total_seconds() < 2.1 * 3600


def test_in_days():
    result = parse_relative_time("in 1 day")
    assert result is not None
    diff = result - _now()
    assert 23 * 3600 < diff.total_seconds() < 25 * 3600


def test_tomorrow_at_9am():
    result = parse_relative_time("tomorrow at 9am")
    assert result is not None
    tomorrow = (_now() + timedelta(days=1)).date()
    assert result.date() == tomorrow
    assert result.hour == 9
    assert result.minute == 0


def test_tomorrow_at_1430():
    result = parse_relative_time("tomorrow at 14:30")
    assert result is not None
    assert result.hour == 14
    assert result.minute == 30


def test_today_at_time():
    result = parse_relative_time("today at 10am")
    assert result is not None
    assert result.date() == _now().date()
    assert result.hour == 10


def test_iso_passthrough():
    iso = "2026-12-25T09:00:00"
    result = parse_relative_time(iso)
    assert result is not None
    assert result.year == 2026
    assert result.month == 12
    assert result.day == 25


def test_unrecognized_returns_none():
    result = parse_relative_time("whenever I feel like it")
    assert result is None


def test_friday_3pm():
    result = parse_relative_time("friday 3pm")
    assert result is not None
    assert result.weekday() == 4   # Friday
    assert result.hour == 15


def test_pm_conversion():
    result = parse_relative_time("tomorrow at 3pm")
    assert result is not None
    assert result.hour == 15


def test_am_noon_edge():
    result = parse_relative_time("today at 12am")
    assert result is not None
    assert result.hour == 0
