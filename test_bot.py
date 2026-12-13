import contextlib
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from bot import STOP_BUTTON, WATCH_BUTTON, RainBot, Telegram, poll_once
from forecast import HOUR, ServiceError, get_forecast
from watch import CHECK_INTERVAL, WATCH_LENGTH, WatchStore

BASE = int(datetime(2026, 12, 8, 20, tzinfo=timezone.utc).timestamp())
CHAT = 42123


class BotIntegration(unittest.TestCase):
    def setUp(self):
        self.time = BASE + 15 * 60
        self.rain_hours = set()
        self.weather_calls = []
        self.received = []
        self.sent = []
        self.error = None
        self.telegram_error = None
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
        self.bot = RainBot(Telegram("synthetic-token"), self.store, self.forecast, lambda: self.time)

    def fake_telegram(self, url, timeout, data):
        method = url.rsplit("/", 1)[1]
        payload = json.loads(data)
        if method == "getUpdates":
            self.assertEqual(payload["allowed_updates"], ["message"])
            updates = [item for item in self.received if item["update_id"] >= payload["offset"]]
            self.received.clear()
            return {"ok": True, "result": updates}
        self.assertEqual(method, "sendMessage")
        if self.telegram_error:
            raise self.telegram_error
        self.sent.append(payload)
        return {"ok": True, "result": {}}

    def forecast(self, lat, lon, now):
        return get_forecast(lat, lon, now, self.fake_weather)

    def fake_weather(self, url, timeout):
        parsed = urlsplit(url)
        self.assertEqual(parsed.netloc, "api.open-meteo.com")
        self.weather_calls.append(parse_qs(parsed.query))
        if self.error:
            raise self.error
        start = self.time // HOUR * HOUR
        times = [start + HOUR * i for i in range(26)]
        return {
            "timezone": self.zone,
            "hourly": {
                "time": times,
                "rain": [0] * 26,
                "showers": [0.2 if end - HOUR in self.rain_hours else 0 for end in times],
            },
        }

    def send(self, *, kind="private", age=0, edited=False, chat=CHAT, **fields):
        message = {"chat": {"id": chat, "type": kind}, "date": self.time - age, **fields}
        self.received.append({"update_id": self.offset, "edited_message" if edited else "message": message})
        self.cycle()

    def cycle(self, elapsed=0):
        self.time += elapsed
        self.offset = poll_once(self.bot, self.offset)

    def share(self, **fields):
        self.send(location={"latitude": 55.7558274, "longitude": 37.6172982}, **fields)

    def activate(self):
        self.send(text=WATCH_BUTTON)
        self.assertEqual(self.sent[-1]["reply_markup"]["keyboard"][0][0],
                         {"text": "Share location for 12-hour watch", "request_location": True})
        self.assertIn("chat ID", self.sent[-1]["text"])
        self.assertIn("Open-Meteo", self.sent[-1]["text"])
        self.share()
        self.assertIsNotNone(self.store.get(CHAT, self.time))

    def alerts(self):
        return [event for event in self.sent if event["text"].startswith("Rain watch update:")]

    def count_rows(self):
        return self.store.db.execute("SELECT count(*) FROM watches").fetchone()[0]

    def test_start_and_first_location_returns_local_rain_then_dry_without_storage(self):
        self.send(text="/start")
        response = self.sent[-1]
        self.assertEqual(response["reply_markup"]["keyboard"][0][0],
                         {"text": "Дождливо или чисто", "request_location": True})
        self.assertIn("Дождливо или чисто", response["text"])
        self.assertIn("Raining or Not", response["text"])
        self.assertIn("Telegram handles the location message", response["text"])
        self.assertIn("does not sell location data", response["text"])
        self.rain_hours = {BASE + HOUR, BASE + 2 * HOUR}
        self.share()
        self.assertIn("09 Dec 00:00 MSK to 09 Dec 02:00 MSK", self.sent[-1]["text"])
        self.assertIn("Open-Meteo", self.sent[-1]["text"])
        self.assertEqual(self.weather_calls[-1]["latitude"], ["55.76"])
        self.assertEqual(self.weather_calls[-1]["longitude"], ["37.62"])
        self.assertNotIn(str(CHAT), str(self.weather_calls[-1]))
        self.rain_hours.clear()
        self.share()
        self.assertIn("No rain forecast in the next 24 hours", self.sent[-1]["text"])
        self.assertEqual(self.count_rows(), 0)

    def test_decline_cancellation_private_only_and_invalid_location(self):
        self.send(text="/start", kind="group")
        self.assertEqual(self.sent, [])
        self.send(text="/watch")
        messages = len(self.sent)
        self.cycle(60)  # Telegram emits no update for refusal.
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

    def test_timeout_and_missing_data_are_safe(self):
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
        self.assertNotIn("No rain forecast", self.sent[-1]["text"])
        self.assertNotIn(marker, self.sent[-1]["text"])
        self.error = None
        self.zone = "Invalid/zone"
        self.share()
        self.assertIn("temporarily unavailable", self.sent[-1]["text"])

    def test_watch_unchanged_new_rain_dedup_restart_and_stop(self):
        self.activate()
        self.assertEqual(self.store.get(CHAT, self.time).expires, self.time + WATCH_LENGTH)
        self.cycle(CHECK_INTERVAL)
        self.assertEqual(len(self.alerts()), 0)
        self.rain_hours = {BASE + 2 * HOUR}
        self.cycle(CHECK_INTERVAL)
        self.assertEqual(len(self.alerts()), 1)
        self.cycle(CHECK_INTERVAL)
        self.restart()
        self.cycle()
        self.assertEqual(len(self.alerts()), 1)
        self.send(text=STOP_BUTTON)
        self.assertIn("Rain watch stopped", self.sent[-1]["text"])
        self.assertEqual(self.count_rows(), 0)
        before = len(self.weather_calls)
        self.cycle(CHECK_INTERVAL)
        self.restart()
        self.cycle()
        self.assertEqual(len(self.weather_calls), before)
        self.assertEqual(len(self.alerts()), 1)

    def test_rain_moves_earlier_and_hourly_alert_is_throttled(self):
        self.rain_hours = {BASE + 4 * HOUR}
        self.activate()
        self.rain_hours = {BASE + 2 * HOUR}
        self.cycle(CHECK_INTERVAL)
        self.assertEqual(len(self.alerts()), 1)
        self.rain_hours = {BASE + HOUR}
        self.cycle(CHECK_INTERVAL)
        self.assertEqual(len(self.alerts()), 1)
        self.send(text="/stop")
        self.assertEqual(self.count_rows(), 0)

    def test_same_window_after_disappearing_still_deduplicates(self):
        self.activate()
        self.rain_hours = {BASE + 3 * HOUR}
        self.cycle(CHECK_INTERVAL)
        self.assertEqual(len(self.alerts()), 1)
        self.rain_hours.clear()
        self.cycle(CHECK_INTERVAL)
        self.rain_hours = {BASE + 3 * HOUR}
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
        self.rain_hours = {self.time // HOUR * HOUR + HOUR}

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
        self.rain_hours = {BASE + 4 * HOUR}
        self.cycle(2 * HOUR)
        self.assertEqual(len(self.alerts()), 0)
        self.assertEqual(self.count_rows(), 1)
        self.assertEqual(self.store.get(CHAT, self.time).periods, [[BASE + 4 * HOUR, BASE + 5 * HOUR]])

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

    def test_stale_or_incomplete_forecast_cannot_claim_no_rain(self):
        def stale(url, timeout):
            data = self.fake_weather(url, timeout)
            data["hourly"]["time"] = [t - 2 * HOUR for t in data["hourly"]["time"]]
            return data

        with self.assertRaises(ServiceError):
            get_forecast(55.76, 37.62, self.time, stale)

    def test_dst_transition_uses_real_local_offset(self):
        # In Berlin the 02:00 local hour repeats at the end of summer time.
        self.time = int(datetime(2026, 10, 25, 0, 15, tzinfo=timezone.utc).timestamp())
        self.zone = "Europe/Berlin"
        self.rain_hours = {self.time // HOUR * HOUR + HOUR}
        self.share()
        self.assertIn("25 Oct 02:00 CET to 25 Oct 03:00 CET", self.sent[-1]["text"])


if __name__ == "__main__":
    unittest.main()
