"""Windows Python installations lacking IANA timezone database."""
from datetime import datetime, timezone
from unittest.mock import patch

from zoneinfo import ZoneInfoNotFoundError
from server import insights


def test_turkey_timezone_fallback_without_tzdata():
    with patch.object(insights, 'ZoneInfo', side_effect=ZoneInfoNotFoundError('Europe/Istanbul')):
        fallback = insights._istanbul_timezone()
    assert datetime(2026, 11, 23, 12, tzinfo=fallback).utcoffset().total_seconds() == 10800
    assert datetime(2026, 7, 23, 12, tzinfo=fallback).utcoffset().total_seconds() == 10800


def test_local_today_returns_date():
    assert insights.local_today().isoformat().count('-') == 2


def test_timezone_prefers_iana_when_available():
    sentinel = timezone.utc
    with patch.object(insights, 'ZoneInfo', return_value=sentinel):
        assert insights._istanbul_timezone() is sentinel
