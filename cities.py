"""Ephemeral city choices backed by Open-Meteo Geocoding."""

from dataclasses import dataclass
from urllib.parse import urlencode

from forecast import FORECAST_TIMEOUT, ServiceError, coordinates, fetch_json
from i18n import language, text


@dataclass(frozen=True)
class City:
    name: str
    region: str
    country: str
    lat: float
    lon: float

    def label(self, lang):
        lang = language(lang)
        region = self.region or text(lang, "no_region")
        country = self.country or text(lang, "no_country")
        return f"{self.name} — {region}, {country}"


def starter_cities(lang):
    if language(lang) == "ru":
        return [
            City("Москва", "Москва", "Россия", 55.76, 37.62),
            City("Санкт-Петербург", "Санкт-Петербург", "Россия", 59.94, 30.31),
            City("Берлин", "Берлин", "Германия", 52.52, 13.41),
            City("Лондон", "Англия", "Великобритания", 51.51, -0.13),
        ]
    return [
        City("Moscow", "Moscow", "Russia", 55.76, 37.62),
        City("Saint Petersburg", "Saint Petersburg", "Russia", 59.94, 30.31),
        City("Berlin", "Berlin", "Germany", 52.52, 13.41),
        City("London", "England", "United Kingdom", 51.51, -0.13),
    ]


def search_cities(name, lang, request=fetch_json):
    """Return at most five explicit choices; never select one on the caller's behalf."""
    if not isinstance(name, str):
        raise ServiceError
    name = name.strip()
    if not name or len(name) > 100:
        raise ServiceError
    lang = language(lang)
    query = urlencode({"name": name, "count": 5, "language": lang, "format": "json"})
    payload = request("https://geocoding-api.open-meteo.com/v1/search?" + query, FORECAST_TIMEOUT)
    try:
        if not isinstance(payload, dict):
            raise ValueError
        if "results" not in payload:
            return []
        results = payload["results"]
        if not isinstance(results, list):
            raise ValueError
        cities = []
        for result in results[:5]:
            if not isinstance(result, dict):
                raise ValueError
            city_name = result["name"]
            if not isinstance(city_name, str) or not city_name.strip():
                raise ValueError
            fields = [result.get(key) for key in ("admin1", "admin2", "country")]
            if any(not isinstance(value, str) for value in fields if value is not None):
                raise ValueError
            lat, lon = coordinates(result)
            region = result.get("admin1") or result.get("admin2") or ""
            cities.append(City(city_name.strip(), region, result.get("country") or "", lat, lon))
        return cities
    except (KeyError, TypeError, ValueError):
        raise ServiceError from None
