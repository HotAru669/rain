"""Open-Meteo retrieval and local-day precipitation interpretation."""

import json
import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from i18n import format_date, language as normalize_language, text

FORECAST_TIMEOUT = 8
HOUR = 3600
HORIZON = 24 * HOUR


class ServiceError(Exception):
    """A sanitized service failure safe to handle without logging its cause."""


@dataclass(frozen=True)
class ForecastReport:
    zone: ZoneInfo
    day: date
    total_mm: float
    liquid_mm: float
    snowfall_cm: float
    kind: str
    periods: tuple
    watch_periods: tuple


def fetch_json(url, timeout, data=None):
    request = Request(url, data=data, headers={
        "Content-Type": "application/json", "Cache-Control": "no-cache",
    })
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = response.read(2_000_001)
        if len(payload) > 2_000_000:
            raise ValueError
        return json.loads(payload)
    except (OSError, ValueError, HTTPException):
        raise ServiceError from None


def coordinates(location):
    lat, lon = location.get("latitude"), location.get("longitude")
    if (type(lat) not in (float, int) or type(lon) not in (float, int)
            or not math.isfinite(lat) or not math.isfinite(lon)
            or not -90 <= lat <= 90 or not -180 <= lon <= 180):
        raise ValueError
    return round(lat, 2) or 0.0, round(lon, 2) or 0.0


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _windows(times, values, now, limit, wet):
    """Build contiguous hourly windows, capped at the requested local-day/horizon end."""
    periods = []
    for index, start in enumerate(times):
        end = start + HOUR
        if end <= now or start >= limit:
            continue
        if not wet(values, index):
            continue
        capped_end = min(end, limit)
        if periods and periods[-1][1] == start:
            periods[-1] = (periods[-1][0], capped_end)
        else:
            periods.append((start, capped_end))
    return tuple(periods)


def get_forecast(lat, lon, now, request=fetch_json):
    """Return a complete local-day report and a separate near-term rain-watch baseline."""
    query = urlencode({
        "latitude": f"{lat:.2f}", "longitude": f"{lon:.2f}",
        "hourly": "precipitation,rain,showers,snowfall",
        "timezone": "auto", "timeformat": "unixtime",
        # Three local days also cover a 24-hour watch across a 23-hour DST day.
        "forecast_days": 3, "cell_selection": "nearest",
    })
    payload = request("https://api.open-meteo.com/v1/forecast?" + query, FORECAST_TIMEOUT)
    try:
        zone = ZoneInfo(payload["timezone"])
        hourly = payload["hourly"]
        keys = ("time", "precipitation", "rain", "showers", "snowfall")
        series = [hourly[key] for key in keys]
        if any(not isinstance(values, list) for values in series):
            raise ValueError
        size = len(series[0])
        if size == 0 or any(len(values) != size for values in series):
            raise ValueError
        times, precipitation, rain, showers, snowfall = series
        if any(type(end) is not int for end in times):
            raise ValueError
        if any(right - left != HOUR for left, right in zip(times, times[1:])):
            raise ValueError
        if any(not _number(value) for values in series[1:] for value in values):
            raise ValueError

        current = datetime.fromtimestamp(now, zone)
        day = current.date()
        day_start = int(datetime.combine(day, time.min, tzinfo=zone).timestamp())
        day_end = int(datetime.combine(day + timedelta(days=1), time.min, tzinfo=zone).timestamp())
        expected = list(range(day_start, day_end, HOUR))
        day_indices = [index for index, start in enumerate(times) if day_start <= start < day_end]
        if [times[index] for index in day_indices] != expected:
            raise ValueError
        # Reject stale or truncated responses rather than turning absent data into zero.
        if times[0] > now or times[-1] + HOUR < now + HORIZON:
            raise ValueError

        total_mm = sum(precipitation[index] for index in day_indices)
        liquid_mm = sum(rain[index] + showers[index] for index in day_indices)
        snowfall_cm = sum(snowfall[index] for index in day_indices)
        has_liquid = liquid_mm > 0
        has_snow = snowfall_cm > 0
        if has_liquid and has_snow:
            kind = "mixed"
        elif has_snow:
            kind = "snow"
        elif total_mm > 0 or has_liquid:
            kind = "rain"
        else:
            kind = "none"

        values = (precipitation, rain, showers, snowfall)
        periods = _windows(
            times, values, now, day_end,
            lambda arrays, index: arrays[0][index] > 0,
        )
        watch_periods = _windows(
            times, values, now, now + HORIZON,
            lambda arrays, index: arrays[1][index] > 0 or arrays[2][index] > 0,
        )
        return ForecastReport(
            zone, day, total_mm, liquid_mm, snowfall_cm, kind, periods, watch_periods,
        )
    except (KeyError, TypeError, ValueError, OverflowError, ZoneInfoNotFoundError):
        raise ServiceError from None


def local_time(timestamp, zone, lang="en"):
    value = datetime.fromtimestamp(timestamp, zone)
    return f"{format_date(value.date(), lang)} {value:%H:%M %Z}"


def _amount(value, lang):
    if 0 < value < 0.01:
        result = "<0.01"
    else:
        result = f"{value:.2f}".rstrip("0").rstrip(".")
    return result.replace(".", ",") if lang == "ru" else result


def forecast_message(report, now, lang="en"):
    """Format local today, including elapsed hours and distinct mm/cm units."""
    lang = normalize_language(lang)
    date_label = format_date(report.day, lang)
    if report.kind == "none":
        lines = [text(lang, "none", date=date_label)]
    else:
        lines = [
            text(lang, "daily_type", date=date_label, kind=text(lang, "kind_" + report.kind)),
            text(lang, "daily_total", amount=_amount(report.total_mm, lang)),
        ]
        if report.kind in ("snow", "mixed"):
            lines.append(text(lang, "fresh_snow", amount=_amount(report.snowfall_cm, lang)))
        lines.append(text(lang, "includes_past"))
        if report.periods:
            start, end = report.periods[0]
            start_label = text(lang, "now") if start <= now else local_time(start, report.zone, lang)
            lines.append(text(lang, "daily_window", start=start_label,
                              end=local_time(end, report.zone, lang)))
    return "\n".join(lines) + "\n\n" + text(lang, "source")


def watch_alert_message(zone, periods, now, lang="en"):
    lang = normalize_language(lang)
    if not periods:
        raise ValueError("A watch alert requires a rain window")
    start, end = periods[0]
    start_label = text(lang, "now") if start <= now else local_time(start, zone, lang)
    return (text(lang, "watch_alert", start=start_label, end=local_time(end, zone, lang))
            + "\n\n" + text(lang, "source"))
