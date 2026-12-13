import contextlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, time as local_midnight, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from bot import LEGACY_FORECAST_BUTTON, RainBot, Telegram, keyboard, poll_once
from cities import City, search_cities
from forecast import HOUR, ServiceError, forecast_message, get_forecast
from i18n import button, language
from watch import CHECK_INTERVAL, WATCH_LENGTH, WatchStore
from bot import MAX_MESSAGE_AGE

BASE = int(datetime(2026, 12, 8, 20, tzinfo=timezone.utc).timestamp())
CHAT = 42123
MISSING = object()


class BotIntegration(unittest.TestCase):
    def setUp(self):
        self.time = BASE + 15 * 60
        self.weather_hours = {}
        self.weather_calls = []
        self.received = []
        self.sent = []
        self.answered = []
        self.error = None
        self.telegram_error = None
        self.missing_field = None
        self.null_field = None
        self.geocode_results = []
        self.geocode_error = None
        self.geocode_calls = []
        self.offset = 0
        self.zone = "Europe/Moscow"
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "watch.sqlite3"
        self.store = None
        self.addCleanup(self.close_store)
        self.restart()
        self.patch = patch("bot.fetch_json", self.fake_telegram)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def close_store(self):
        if self.store is not None:
            self.store.close()
            self.store = None

    def restart(self):
        self.close_store()
        self.store = WatchStore(self.path)
        self.bot = RainBot(
            Telegram("synthetic-token"), self.store, self.forecast,
            lambda: self.time, geocode=self.geocode,
        )

    def fake_telegram(self, url, timeout, data):
        method = url.rsplit("/", 1)[1]
        payload = json.loads(data)
        if method == "getUpdates":
            self.assertEqual(payload["allowed_updates"], ["message", "callback_query"])
            updates = [item for item in self.received if item["update_id"] >= payload["offset"]]
            self.received.clear()
            return {"ok": True, "result": updates}
        if method == "answerCallbackQuery":
            if self.telegram_error:
                raise self.telegram_error
            self.answered.append(payload)
            return {"ok": True, "result": True}
        self.assertEqual(method, "sendMessage")
        if self.telegram_error:
            raise self.telegram_error
        self.sent.append(payload)
        return {"ok": True, "result": {}}

    def forecast(self, lat, lon, now):
        return get_forecast(lat, lon, now, self.fake_weather)

    def geocode(self, name, lang):
        self.geocode_calls.append((name, lang))
        if self.geocode_error:
            raise self.geocode_error
        return list(self.geocode_results)

    def fake_weather(self, url, timeout):
        parsed = urlsplit(url)
        self.assertEqual(parsed.netloc, "api.open-meteo.com")
        self.weather_calls.append(parse_qs(parsed.query))
        if self.error:
            raise self.error
        try:
            zone = ZoneInfo(self.zone)
        except Exception:
            zone = timezone.utc
        local_now = datetime.fromtimestamp(self.time, zone)
        first = datetime.combine(local_now.date(), local_midnight.min, tzinfo=zone)
        last = datetime.combine(local_now.date() + timedelta(days=3), local_midnight.min, tzinfo=zone)
        times = list(range(int(first.timestamp()), int(last.timestamp()), HOUR))
        values = {key: [] for key in ("precipitation", "rain", "showers", "snowfall")}
        for start in times:
            entry = self.weather_hours.get(start, {})
            rain = entry.get("rain", 0)
            showers = entry.get("showers", 0)
            snow = entry.get("snowfall", 0)
            values["rain"].append(rain)
            values["showers"].append(showers)
            values["snowfall"].append(snow)
            values["precipitation"].append(entry.get("precipitation", rain + showers + snow))
        if self.null_field:
            values[self.null_field][0] = None
        if self.missing_field:
            values.pop(self.missing_field)
        return {"timezone": self.zone, "hourly": {"time": times, **values}}

    def set_hour(self, value, *, precipitation=None, rain=0, showers=0, snowfall=0):
        if isinstance(value, datetime):
            value = int(value.timestamp())
        self.weather_hours[value] = {
            "precipitation": rain + showers + snowfall if precipitation is None else precipitation,
            "rain": rain, "showers": showers, "snowfall": snowfall,
        }

    def upcoming(self, hours=2):
        return self.time // HOUR * HOUR + hours * HOUR

    def send(self, *, kind="private", age=0, edited=False, chat=CHAT,
             language_code="en", **fields):
        user = {"id": 998877}
        if language_code is not MISSING:
            user["language_code"] = language_code
        message = {
            "chat": {"id": chat, "type": kind}, "date": self.time - age,
            "from": user, **fields,
        }
        self.received.append({
            "update_id": self.offset, "edited_message" if edited else "message": message,
        })
        self.cycle()

    def callback(self, data, *, chat=CHAT, language_code="en"):
        user = {"id": 998877}
        if language_code is not MISSING:
            user["language_code"] = language_code
        self.received.append({"update_id": self.offset, "callback_query": {
            "id": f"callback-{self.offset}", "from": user, "data": data,
            "message": {"chat": {"id": chat, "type": "private"}, "date": self.time},
        }})
        self.cycle()

    def cycle(self, elapsed=0):
        self.time += elapsed
        self.offset = poll_once(self.bot, self.offset)

    def share(self, **fields):
        self.send(location={"latitude": 55.7558274, "longitude": 37.6172982}, **fields)

    def activate(self, lang="en"):
        self.send(text=button(lang, "watch_button"), language_code=lang)
        self.assertEqual(self.sent[-1]["reply_markup"]["keyboard"][0][0], {
            "text": button(lang, "watch_location_button"), "request_location": True,
        })
        self.assertIn("Open-Meteo", self.sent[-1]["text"])
        self.share(language_code=lang)
        self.assertIsNotNone(self.store.get(CHAT, self.time))

    def alerts(self):
        return [event for event in self.sent
                if event["text"].startswith(("Rain watch update:", "Обновление наблюдения за дождём:"))]

    def count_rows(self):
        return self.store.db.execute("SELECT count(*) FROM watches").fetchone()[0]

    def inline_data(self, index=0, message=None):
        message = message or self.sent[-1]
        return message["reply_markup"]["inline_keyboard"][index][0]["callback_data"]

    def test_language_ru_ru_fallback_and_legacy_keyboard(self):
        self.send(text="/start", language_code="ru-RU")
        response = self.sent[-1]
        self.assertEqual(response["reply_markup"]["keyboard"][0], [
            {"text": "Дождливо или нет", "request_location": True},
            {"text": "Выбрать город"},
        ])
        self.assertIn("Raining or Not", response["text"])
        self.assertIn("меню вложений", response["text"])
        self.assertIn("не поступит", response["text"])
        self.send(text=LEGACY_FORECAST_BUTTON, language_code="ru")
        self.assertIn("меню вложений", self.sent[-1]["text"])
        self.assertEqual(self.weather_calls, [])

        self.send(text="/start", language_code="de-DE")
        self.assertIn("Tap Raining or Not", self.sent[-1]["text"])
        self.send(text="/start", language_code=MISSING)
        self.assertIn("Choose a city", self.sent[-1]["text"])
        self.assertEqual(language("RU_ru"), "ru")
        self.assertEqual(language("en-GB"), "en")
        self.assertEqual(language("uk"), "en")

    def test_static_geo_daily_no_storage_and_provider_privacy(self):
        zone = ZoneInfo(self.zone)
        today = datetime.fromtimestamp(self.time, zone).date()
        self.set_hour(datetime.combine(today, local_midnight.min, tzinfo=zone) + timedelta(hours=10),
                      precipitation=0.6, rain=0.6)
        self.set_hour(self.upcoming(0), precipitation=0.4, rain=0.4)
        self.share()
        result = self.sent[-1]["text"]
        self.assertIn("Total precipitation for the whole local day: 1 mm", result)
        self.assertIn("includes hours that have already elapsed", result)
        self.assertIn("now to 9 Dec 00:00 MSK", result)
        self.assertNotIn("next 24 hours", result)
        self.assertEqual(self.weather_calls[-1]["latitude"], ["55.76"])
        self.assertEqual(self.weather_calls[-1]["longitude"], ["37.62"])
        self.assertNotIn(str(CHAT), str(self.weather_calls[-1]))
        self.assertNotIn("998877", str(self.weather_calls[-1]))
        self.assertEqual(self.count_rows(), 0)

        self.weather_hours.clear()
        self.share()
        self.assertIn("No precipitation is expected", self.sent[-1]["text"])
        self.assertEqual(self.count_rows(), 0)

    def test_city_without_geo_same_named_results_and_explicit_choice(self):
        self.send(text="Выбрать город", language_code="ru")
        self.assertEqual(len(self.sent[-1]["reply_markup"]["inline_keyboard"]), 4)
        self.geocode_results = [
            City("Спрингфилд", "Иллинойс", "США", 39.78, -89.65),
            City("Спрингфилд", "Миссури", "США", 37.22, -93.3),
        ]
        self.send(text="Спрингфилд", language_code="ru")
        self.assertEqual(self.geocode_calls, [("Спрингфилд", "ru")])
        self.assertEqual(self.weather_calls, [])
        buttons = self.sent[-1]["reply_markup"]["inline_keyboard"]
        self.assertEqual(len(buttons), 2)
        self.assertIn("Иллинойс, США", buttons[0][0]["text"])
        self.assertIn("Миссури, США", buttons[1][0]["text"])
        self.callback(self.inline_data(1), language_code="ru")
        self.assertEqual(self.weather_calls[-1]["latitude"], ["37.22"])
        self.assertEqual(self.weather_calls[-1]["longitude"], ["-93.30"])
        self.assertEqual(self.answered[-1]["text"], "Город выбран")
        self.assertEqual(self.count_rows(), 0)
        self.assertNotIn(CHAT, self.bot.pending)

    def test_city_empty_timeout_and_stale_buttons(self):
        self.send(text=button("en", "city_button"))
        self.geocode_results = [City("Alpha", "Region A", "Country A", 1, 2)]
        self.send(text="Alpha")
        old = self.inline_data()
        self.geocode_results = [City("Beta", "Region B", "Country B", 3, 4)]
        self.send(text="Beta")
        current = self.inline_data()
        self.callback(old)
        self.assertIn("expired", self.answered[-1]["text"])
        self.assertEqual(self.weather_calls, [])
        self.assertEqual(self.bot.pending[CHAT]["token"], current.split(":")[1])

        self.geocode_results = []
        self.send(text="Nowhere")
        self.assertIn("No cities found", self.sent[-1]["text"])
        self.geocode_error = ServiceError("sensitive timeout")
        self.send(text="Timeout")
        self.assertIn("temporarily unavailable", self.sent[-1]["text"])
        self.assertNotIn("sensitive timeout", self.sent[-1]["text"])
        self.geocode_error = None
        self.callback(current)
        self.assertEqual(len(self.weather_calls), 1)
        self.assertEqual(self.count_rows(), 0)

    def test_expired_and_malformed_city_callbacks_are_safe(self):
        self.send(text=button("en", "city_button"))
        data = self.inline_data()
        self.cycle(MAX_MESSAGE_AGE + 1)
        self.callback(data)
        self.assertIn("expired", self.answered[-1]["text"])
        self.callback("city:wrong:0")
        self.assertIn("expired", self.answered[-1]["text"])
        self.assertEqual(self.weather_calls, [])
        self.assertEqual(self.count_rows(), 0)

    def test_geocoder_limits_results_and_does_not_send_telegram_identity(self):
        calls = []

        def request(url, timeout):
            calls.append(url)
            return {"results": [
                {"name": "Same", "admin1": f"Region {index}", "country": "Country",
                 "latitude": 10.1234 + index, "longitude": 20.1234}
                for index in range(6)
            ]}

        cities = search_cities("Same", "en", request)
        self.assertEqual(len(cities), 5)
        self.assertEqual(cities[0].lat, 10.12)
        self.assertEqual(cities[1].region, "Region 1")
        query = parse_qs(urlsplit(calls[0]).query)
        self.assertEqual(query["name"], ["Same"])
        self.assertEqual(query["count"], ["5"])
        self.assertNotIn(str(CHAT), calls[0])
        self.assertNotIn("998877", calls[0])
        self.assertEqual(search_cities("Empty", "en", lambda *args: {}), [])

    def test_rain_snow_mixed_and_zero_have_distinct_units(self):
        self.set_hour(self.upcoming(0), precipitation=0.5, rain=0.5)
        report = get_forecast(55.76, 37.62, self.time, self.fake_weather)
        self.assertEqual(report.kind, "rain")
        message = forecast_message(report, self.time, "ru")
        self.assertIn("дождь", message)
        self.assertIn("0,5 мм", message)
        self.assertNotIn("Свежий снег", message)

        self.weather_hours.clear()
        self.set_hour(self.upcoming(0), precipitation=1.4, snowfall=2)
        report = get_forecast(55.76, 37.62, self.time, self.fake_weather)
        self.assertEqual(report.kind, "snow")
        message = forecast_message(report, self.time, "ru")
        self.assertIn("снег", message)
        self.assertIn("1,4 мм", message)
        self.assertIn("Свежий снег: 2 см", message)
        self.assertNotIn("Осадков не ожидается", message)
        self.assertNotIn("сухо", message.casefold())

        self.weather_hours.clear()
        self.set_hour(self.upcoming(0), precipitation=1.5, rain=0.3, showers=0.2, snowfall=1)
        report = get_forecast(55.76, 37.62, self.time, self.fake_weather)
        self.assertEqual(report.kind, "mixed")
        message = forecast_message(report, self.time, "ru")
        self.assertIn("смешанные осадки", message)
        self.assertIn("1,5 мм", message)
        self.assertIn("1 см", message)

        self.weather_hours.clear()
        report = get_forecast(55.76, 37.62, self.time, self.fake_weather)
        self.assertEqual(report.kind, "none")
        self.assertIn("Осадков не ожидается", forecast_message(report, self.time, "ru"))

    def test_missing_or_partial_data_never_becomes_zero(self):
        self.null_field = "precipitation"
        self.share()
        self.assertIn("temporarily unavailable", self.sent[-1]["text"])
        self.assertNotIn("No precipitation is expected", self.sent[-1]["text"])
        self.null_field = None
        self.missing_field = "snowfall"
        self.share()
        self.assertIn("temporarily unavailable", self.sent[-1]["text"])
        self.assertNotIn("No precipitation is expected", self.sent[-1]["text"])
        self.assertEqual(self.count_rows(), 0)

    def test_timeout_and_missing_data_are_sanitized(self):
        marker = "synthetic-token raw-update 55.7558274 ?latitude=55.76"
        self.error = ServiceError(marker)
        self.telegram_error = ServiceError(marker)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.share()
        self.assertEqual(stderr.getvalue().strip(), "Telegram reply failed.")
        self.telegram_error = None
        self.share()
        self.assertIn("temporarily unavailable", self.sent[-1]["text"])
        self.assertNotIn(marker, self.sent[-1]["text"])
        self.error = None
        self.zone = "Invalid/zone"
        self.share()
        self.assertIn("temporarily unavailable", self.sent[-1]["text"])

    def test_local_day_boundary_excludes_tomorrow_and_caps_window(self):
        self.zone = "America/New_York"
        zone = ZoneInfo(self.zone)
        self.time = int(datetime(2026, 12, 8, 23, 30, tzinfo=zone).timestamp())
        day = datetime.fromtimestamp(self.time, zone).date()
        self.set_hour(datetime(2026, 12, 8, 1, tzinfo=zone), precipitation=5, rain=5)
        self.set_hour(datetime(2026, 12, 8, 23, tzinfo=zone), precipitation=1, rain=1)
        self.set_hour(datetime(2026, 12, 9, 0, tzinfo=zone), precipitation=9, rain=9)
        self.share()
        result = self.sent[-1]["text"]
        self.assertIn("Total precipitation for the whole local day: 6 mm", result)
        self.assertNotIn("15 mm", result)
        self.assertIn("now to 9 Dec 00:00 EST", result)
        self.assertNotIn("09 Dec 01:00", result)
        self.assertEqual(day.isoformat(), "2026-12-08")

    def test_dst_transition_uses_real_local_offset_and_full_day(self):
        self.zone = "Europe/Berlin"
        self.time = int(datetime(2026, 10, 25, 0, 15, tzinfo=timezone.utc).timestamp())
        repeated_hour = int(datetime(2026, 10, 25, 1, tzinfo=timezone.utc).timestamp())
        self.set_hour(repeated_hour, precipitation=0.3, rain=0.3)
        self.share()
        self.assertIn("25 Oct 02:00 CET to 25 Oct 03:00 CET", self.sent[-1]["text"])

    def test_decline_cancellation_private_only_and_invalid_location(self):
        self.send(text="/start", kind="group")
        self.assertEqual(self.sent, [])
        self.send(text="/watch")
        messages = len(self.sent)
        self.cycle(60)  # Telegram emits no update for refusal or dismissal.
        self.assertEqual(len(self.sent), messages)
        self.assertEqual(self.count_rows(), 0)
        self.assertEqual(self.weather_calls, [])
        self.send(text="/cancel")
        self.send(location={"longitude": 12})
        self.send(location={"latitude": 100, "longitude": 12})
        self.send(location={"latitude": 1, "longitude": 12, "live_period": 60})
        self.share(edited=True)
        self.share(age=400)
        self.share(kind="supergroup")
        self.assertEqual(self.weather_calls, [])
        self.assertEqual(self.count_rows(), 0)
        self.share()
        self.assertEqual(len(self.weather_calls), 1)
        self.assertEqual(self.count_rows(), 0)

    def test_watch_requires_separate_explicit_consent(self):
        self.share()
        self.assertEqual(self.count_rows(), 0)
        self.send(text=button("en", "city_button"))
        self.callback(self.inline_data())
        self.assertEqual(self.count_rows(), 0)
        self.send(text="/watch")
        self.send(text=button("en", "city_button"))
        self.share()  # This ordinary point must not consume the cancelled watch consent.
        self.assertEqual(self.count_rows(), 0)
        self.activate()
        self.assertEqual(self.count_rows(), 1)
        self.assertEqual(self.store.get(CHAT, self.time).expires, self.time + WATCH_LENGTH)

    def test_watch_unchanged_new_rain_dedup_restart_and_stop(self):
        self.activate()
        self.cycle(CHECK_INTERVAL)
        self.assertEqual(len(self.alerts()), 0)
        self.set_hour(self.upcoming(2), precipitation=0.2, showers=0.2)
        self.cycle(CHECK_INTERVAL)
        self.assertEqual(len(self.alerts()), 1)
        self.cycle(CHECK_INTERVAL)
        self.restart()
        self.cycle()
        self.assertEqual(len(self.alerts()), 1)
        self.send(text=button("en", "stop_button"))
        self.assertIn("Rain watch stopped", self.sent[-1]["text"])
        self.assertEqual(self.count_rows(), 0)
        before = len(self.weather_calls)
        self.cycle(CHECK_INTERVAL)
        self.restart()
        self.cycle()
        self.assertEqual(len(self.weather_calls), before)
        self.assertEqual(len(self.alerts()), 1)

    def test_watch_language_survives_restart(self):
        self.activate("ru")
        self.set_hour(self.upcoming(2), precipitation=0.2, rain=0.2)
        self.restart()
        self.cycle(CHECK_INTERVAL)
        alerts = self.alerts()
        self.assertEqual(len(alerts), 1)
        self.assertTrue(alerts[0]["text"].startswith("Обновление наблюдения за дождём:"))

    def test_rain_moves_earlier_and_hourly_alert_is_throttled(self):
        self.set_hour(self.upcoming(4), precipitation=0.2, rain=0.2)
        self.activate()
        self.weather_hours.clear()
        self.set_hour(self.upcoming(2), precipitation=0.2, rain=0.2)
        self.cycle(CHECK_INTERVAL)
        self.assertEqual(len(self.alerts()), 1)
        self.weather_hours.clear()
        self.set_hour(self.upcoming(1), precipitation=0.2, rain=0.2)
        self.cycle(CHECK_INTERVAL)
        self.assertEqual(len(self.alerts()), 1)
        self.send(text="/stop")
        self.assertEqual(self.count_rows(), 0)

    def test_same_window_after_disappearing_still_deduplicates(self):
        self.activate()
        start = self.upcoming(3)
        self.set_hour(start, precipitation=0.2, rain=0.2)
        self.cycle(CHECK_INTERVAL)
        self.assertEqual(len(self.alerts()), 1)
        self.weather_hours.clear()
        self.cycle(CHECK_INTERVAL)
        self.set_hour(start, precipitation=0.2, rain=0.2)
        self.cycle(CHECK_INTERVAL)
        self.assertEqual(len(self.alerts()), 1)

    def test_expiry_after_downtime_and_provider_failure(self):
        self.activate()
        self.error = ServiceError("timeout")
        self.cycle(CHECK_INTERVAL)
        self.assertEqual(self.count_rows(), 1)
        self.assertEqual(self.alerts(), [])
        self.restart()
        self.cycle(WATCH_LENGTH - CHECK_INTERVAL)
        self.assertEqual(self.count_rows(), 0)
        self.assertEqual(self.alerts(), [])

    def test_expiry_during_provider_request_prevents_an_alert(self):
        self.activate()
        self.time += WATCH_LENGTH - CHECK_INTERVAL
        self.set_hour(self.upcoming(1), precipitation=0.2, rain=0.2)

        def slow_forecast(lat, lon, now):
            result = self.forecast(lat, lon, now)
            self.time += CHECK_INTERVAL
            return result

        self.bot.forecast = slow_forecast
        self.cycle()
        self.assertEqual(self.alerts(), [])
        self.assertEqual(self.count_rows(), 0)

    def test_restart_after_long_outage_refreshes_baseline_without_alert(self):
        self.activate()
        self.error = ServiceError("timeout")
        self.cycle(CHECK_INTERVAL)
        self.restart()
        self.error = None
        start = self.upcoming(4)
        self.set_hour(start, precipitation=0.2, rain=0.2)
        self.cycle(2 * HOUR)
        self.assertEqual(len(self.alerts()), 0)
        self.assertEqual(self.count_rows(), 1)
        self.assertEqual(self.store.get(CHAT, self.time).periods, [[start, start + HOUR]])

    def test_invalid_record_is_removed_and_storage_is_private(self):
        self.activate()
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        with self.store.db:
            self.store.db.execute("UPDATE watches SET lat = 55.123456")
        self.restart()
        calls = len(self.weather_calls)
        self.cycle()
        self.assertEqual(self.count_rows(), 0)
        self.assertEqual(len(self.weather_calls), calls)

    def test_legacy_watch_database_gains_language_without_losing_record(self):
        self.close_store()
        legacy = Path(self.temp.name) / "legacy.sqlite3"
        db = sqlite3.connect(legacy)
        db.execute("""
            CREATE TABLE watches (
                chat INTEGER PRIMARY KEY, lat REAL NOT NULL, lon REAL NOT NULL,
                expires INTEGER NOT NULL, observed INTEGER, periods TEXT, alerted INTEGER,
                alert_start INTEGER
            )
        """)
        db.execute("INSERT INTO watches VALUES (?, ?, ?, ?, NULL, NULL, NULL, NULL)",
                   (CHAT, 55.76, 37.62, self.time + WATCH_LENGTH))
        db.commit()
        db.close()
        os.chmod(legacy, 0o600)
        store = WatchStore(legacy)
        self.addCleanup(store.close)
        watch = store.get(CHAT, self.time)
        self.assertIsNotNone(watch)
        self.assertEqual(watch.language, "en")

    def test_second_process_cannot_open_the_active_watch_database(self):
        with self.assertRaises(BlockingIOError):
            WatchStore(self.path)

    def test_timeout_exception_is_sanitized_by_http_transport(self):
        from forecast import fetch_json

        with patch("forecast.urlopen", side_effect=TimeoutError("sensitive URL")), \
                self.assertRaises(ServiceError) as error:
            fetch_json("https://example.test/", 4)
        self.assertEqual(str(error.exception), "")

    def test_failed_watch_notice_cannot_activate_a_watch(self):
        self.telegram_error = ServiceError("synthetic failure")
        with contextlib.redirect_stderr(io.StringIO()):
            self.send(text="/watch")
        self.telegram_error = None
        self.share()
        self.assertEqual(self.count_rows(), 0)

    def test_stale_or_incomplete_forecast_cannot_claim_no_precipitation(self):
        def stale(url, timeout):
            data = self.fake_weather(url, timeout)
            data["hourly"]["time"] = [t - 72 * HOUR for t in data["hourly"]["time"]]
            return data

        with self.assertRaises(ServiceError):
            get_forecast(55.76, 37.62, self.time, stale)


if __name__ == "__main__":
    unittest.main()
