"""Forecast retrieval and hourly rain-window interpretation."""

import json
import math
from datetime import datetime
from http.client import HTTPException
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

FORECAST_TIMEOUT = 8
HOUR = 3600
HORIZON = 24 * HOUR
SOURCE = (
    "Hourly forecast adapted from Open-Meteo (https://open-meteo.com/). "
    "Timing can change. Use official warnings for emergencies."
)


class ServiceError(Exception):
    """A sanitized service failure safe to handle without logging its cause."""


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
            or not -90 <= lat <= 90 or not -180 <= lon <= 180):
        raise ValueError
    return round(lat, 2) or 0.0, round(lon, 2) or 0.0


def get_forecast(lat, lon, now, request=fetch_json):
    query = urlencode({
        "latitude": f"{lat:.2f}", "longitude": f"{lon:.2f}",
        "hourly": "rain,showers", "timezone": "auto", "timeformat": "unixtime",
        "forecast_hours": 26, "cell_selection": "nearest",
    })
    payload = request("https://api.open-meteo.com/v1/forecast?" + query, FORECAST_TIMEOUT)
    try:
        zone = ZoneInfo(payload["timezone"])
        hourly = payload["hourly"]
        times, rain, showers = [hourly[key] for key in ("time", "rain", "showers")]
        if any(not isinstance(series, list) for series in (times, rain, showers)):
            raise ValueError
        if any(type(end) is not int for end in times):
            raise ValueError
        if any(right - left != HOUR for left, right in zip(times, times[1:])):
            raise ValueError

        periods = []
        covered_until = now
        for end, rain_mm, showers_mm in zip(times, rain, showers, strict=True):
            start = end - HOUR
            if end <= now or start >= now + HORIZON:
                continue
            if start > covered_until:
                raise ValueError
            if any(type(mm) not in (int, float) or not 0 <= mm < math.inf
                   for mm in (rain_mm, showers_mm)):
                raise ValueError
            covered_until = end
            if rain_mm or showers_mm:
                capped_end = min(end, now + HORIZON)
                if periods and periods[-1][1] == start:
                    periods[-1] = (periods[-1][0], capped_end)
                else:
                    periods.append((start, capped_end))
        if covered_until < now + HORIZON:
            raise ValueError
        return zone, periods
    except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError):
        raise ServiceError from None


def local_time(timestamp, zone):
    return datetime.fromtimestamp(timestamp, zone).strftime("%d %b %H:%M %Z")


def forecast_message(zone, periods, now, *, alert=False):
    if not periods:
        summary = f"No rain forecast in the next 24 hours (through {local_time(now + HORIZON, zone)})."
    else:
        start, end = periods[0]
        label = "Rain watch update" if alert else "Next rain window in the next 24 hours"
        start_label = "now" if start <= now else local_time(start, zone)
        summary = f"{label}: {start_label} to {local_time(end, zone)} local time."
    return f"{summary}\n\n{SOURCE}"
