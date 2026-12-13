"""Run the Telegram bot against a dedicated staging bot."""

import json
import os
import secrets
import sys
import time
from collections import deque
from pathlib import Path

from cities import search_cities, starter_cities
from forecast import (
    ServiceError, coordinates, fetch_json, forecast_message, get_forecast,
    local_time, watch_alert_message,
)
from i18n import button, language, text
from watch import CHECK_INTERVAL, WATCH_LENGTH, Watch, WatchStore

MAX_MESSAGE_AGE = 5 * 60
LEGACY_FORECAST_BUTTON = "Дождливо или чисто"
FORECAST_BUTTON = button("en", "forecast_button")
WATCH_LOCATION_BUTTON = button("en", "watch_location_button")
WATCH_BUTTON = button("en", "watch_button")
STOP_BUTTON = button("en", "stop_button")


def _buttons(key):
    values = [button(lang, key) for lang in ("en", "ru")]
    if key == "forecast_button":
        values.append(LEGACY_FORECAST_BUTTON)
    return set(values)


def keyboard(lang="en", *, watch_setup=False):
    lang = language(lang)
    if watch_setup:
        rows = [[{"text": button(lang, "watch_location_button"), "request_location": True}]]
    else:
        # The two one-time choices have equal prominence and work independently.
        rows = [[
            {"text": button(lang, "forecast_button"), "request_location": True},
            {"text": button(lang, "city_button")},
        ], [{"text": button(lang, "watch_button")}]]
    rows.append([{"text": button(lang, "stop_button")}])
    return {"keyboard": rows, "resize_keyboard": True}


class Telegram:
    def __init__(self, token):
        self.base = f"https://api.telegram.org/bot{token}/"

    def call(self, method, params=None, timeout=5):
        result = fetch_json(self.base + method, timeout, json.dumps(params or {}).encode())
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise ServiceError
        return result.get("result")

    def check_staging(self, expected_username):
        identity = self.call("getMe")
        webhook = self.call("getWebhookInfo")
        return (identity.get("username", "").casefold() == expected_username.casefold()
                and webhook.get("url") == "")

    def updates(self, offset, wait):
        result = self.call("getUpdates", {
            "offset": offset, "timeout": wait,
            "allowed_updates": ["message", "callback_query"],
        }, timeout=wait + 5)
        if not isinstance(result, list):
            raise ServiceError
        return result

    def send(self, chat, text, markup=None):
        params = {"chat_id": chat, "text": text, "link_preview_options": {"is_disabled": True}}
        if markup:
            params["reply_markup"] = markup
        self.call("sendMessage", params)

    def answer(self, callback_id, message=""):
        params = {"callback_query_id": callback_id}
        if message:
            params["text"] = message
        self.call("answerCallbackQuery", params)


class RainBot:
    def __init__(self, telegram, store, forecast=get_forecast, clock=time.time,
                 geocode=search_cities):
        self.telegram = telegram
        self.store = store
        self.forecast = forecast
        self.geocode = geocode
        self.clock = clock
        # City choices and watch consent are ephemeral and never written to SQLite.
        self.pending = {}
        self.due = deque()
        self.next_scan = 0

    def now(self):
        return int(self.clock())

    def send(self, chat, message, markup=None):
        try:
            self.telegram.send(chat, message, markup)
            return True
        except ServiceError:
            print("Telegram reply failed.", file=sys.stderr)
            return False

    def answer(self, callback_id, message=""):
        try:
            self.telegram.answer(callback_id, message)
            return True
        except ServiceError:
            print("Telegram callback answer failed.", file=sys.stderr)
            return False

    def start(self, chat, lang="en", prefix=""):
        lang = language(lang)
        self.pending.pop(chat, None)
        hint = text(lang, "start_hint", forecast=button(lang, "forecast_button"),
                    city=button(lang, "city_button"))
        self.send(chat, prefix + text(lang, "privacy") + "\n\n" + hint, keyboard(lang))

    def city_markup(self, state, lang):
        return {"inline_keyboard": [[{
            "text": city.label(lang),
            "callback_data": f"city:{state['token']}:{index}",
        }] for index, city in enumerate(state["candidates"])]}

    def begin_city(self, chat, lang):
        lang = language(lang)
        state = {
            "kind": "city", "token": secrets.token_hex(6),
            "expires": self.now() + MAX_MESSAGE_AGE,
            "candidates": starter_cities(lang),
        }
        if self.send(chat, text(lang, "city_prompt"), self.city_markup(state, lang)):
            self.pending[chat] = state

    def city_search(self, chat, query, lang):
        lang = language(lang)
        previous = self.pending.get(chat)
        try:
            candidates = self.geocode(query, lang)
        except ServiceError:
            markup = (self.city_markup(previous, lang)
                      if previous and previous.get("kind") == "city"
                      and previous.get("expires", 0) > self.now() else keyboard(lang))
            self.send(chat, text(lang, "city_unavailable"), markup)
            return
        if not candidates:
            markup = (self.city_markup(previous, lang)
                      if previous and previous.get("kind") == "city" else keyboard(lang))
            self.send(chat, text(lang, "city_empty"), markup)
            return
        state = {
            "kind": "city", "token": secrets.token_hex(6),
            "expires": self.now() + MAX_MESSAGE_AGE, "candidates": candidates[:5],
        }
        if self.send(chat, text(lang, "city_results"), self.city_markup(state, lang)):
            self.pending[chat] = state

    def one_time_city(self, chat, city, lang):
        now = self.now()
        try:
            report = self.forecast(city.lat, city.lon, now)
        except ServiceError:
            self.send(chat, text(lang, "forecast_unavailable"), keyboard(lang))
            return
        self.send(chat, forecast_message(report, now, lang), keyboard(lang))

    def handle_callback(self, callback):
        if not isinstance(callback, dict):
            return
        callback_id = callback.get("id")
        data = callback.get("data")
        user = callback.get("from")
        message = callback.get("message")
        if (not isinstance(callback_id, str) or not isinstance(data, str)
                or not isinstance(message, dict)):
            return
        chat_info = message.get("chat")
        if not isinstance(chat_info, dict) or chat_info.get("type") != "private":
            return
        chat = chat_info.get("id")
        if type(chat) is not int or not 0 < chat < 2**52:
            return
        lang = language(user.get("language_code") if isinstance(user, dict) else None)
        now = self.now()
        self.store.purge(now)
        state = self.pending.get(chat)
        selected = None
        try:
            prefix, token, raw_index = data.split(":", 2)
            index = int(raw_index)
            if (prefix == "city" and state and state.get("kind") == "city"
                    and state.get("expires", 0) > now and state.get("token") == token
                    and 0 <= index < len(state["candidates"])):
                selected = state["candidates"][index]
        except (ValueError, TypeError):
            pass
        if selected is None:
            expired = text(lang, "city_expired", city=button(lang, "city_button"))
            self.answer(callback_id, expired)
            self.send(chat, expired, keyboard(lang))
            return

        self.pending.pop(chat, None)
        self.answer(callback_id, text(lang, "city_selected"))
        self.one_time_city(chat, selected, lang)

    def handle(self, update):
        if not isinstance(update, dict):
            return
        if "callback_query" in update:
            self.handle_callback(update["callback_query"])
            return
        message = update.get("message")
        if not isinstance(message, dict):
            return
        chat_info = message.get("chat")
        if not isinstance(chat_info, dict) or chat_info.get("type") != "private":
            return
        chat, sent = chat_info.get("id"), message.get("date")
        if type(chat) is not int or not 0 < chat < 2**52 or type(sent) is not int:
            return

        user = message.get("from")
        lang = language(user.get("language_code") if isinstance(user, dict) else None)
        now = self.now()
        self.store.purge(now)
        fresh = -30 <= now - sent <= MAX_MESSAGE_AGE
        body = message.get("text")
        command = body.split(maxsplit=1)[0] if isinstance(body, str) and body.strip() else ""
        if (command == "/stop" or body in _buttons("stop_button")) and sent <= now + 30:
            self.store.remove(chat)
            self.pending.pop(chat, None)
            if fresh:
                self.start(chat, lang, text(lang, "watch_stopped") + "\n\n")
            return
        if not fresh:
            if "location" in message and now - sent <= 2 * MAX_MESSAGE_AGE:
                self.send(chat, text(lang, "stale_location"), keyboard(lang))
            return
        if command in ("/start", "/privacy", "/cancel"):
            self.start(chat, lang)
        elif command == "/city" or body in _buttons("city_button"):
            self.begin_city(chat, lang)
        elif command == "/watch" or body in _buttons("watch_button"):
            if self.store.get(chat, now):
                self.send(chat, text(lang, "watch_already"), keyboard(lang))
                return
            self.pending.pop(chat, None)
            notice = text(lang, "watch_notice", location=button(lang, "watch_location_button"),
                          stop=button(lang, "stop_button"))
            if self.send(chat, notice, keyboard(lang, watch_setup=True)):
                self.pending[chat] = {
                    "kind": "watch", "created": now, "expires": now + MAX_MESSAGE_AGE,
                }
        elif "location" in message:
            self.location(chat, message, sent, now, lang)
        elif isinstance(body, str):
            state = self.pending.get(chat)
            if body in _buttons("forecast_button"):
                self.send(chat, text(lang, "location_hint", city=button(lang, "city_button")),
                          keyboard(lang))
            elif state and state.get("kind") == "city" and state.get("expires", 0) > now:
                self.city_search(chat, body, lang)
            elif state and state.get("kind") == "watch" and state.get("expires", 0) > now:
                self.send(chat, text(lang, "watch_reminder"), keyboard(lang, watch_setup=True))
            else:
                self.start(chat, lang)

    def location(self, chat, message, sent, now, lang):
        location = message["location"]
        try:
            if (not isinstance(location, dict) or "live_period" in location
                    or "forward_origin" in message or "venue" in message):
                raise ValueError
            lat, lon = coordinates(location)
        except ValueError:
            self.send(chat, text(lang, "invalid_location"), keyboard(lang))
            return

        state = self.pending.pop(chat, None)
        # Only a location sent after the explicit watch request can activate it.
        activate = (state is not None and state.get("kind") == "watch"
                    and state.get("expires", 0) > now
                    and state.get("created", now + 1) <= sent
                    and self.store.get(chat, now) is None)
        watch = Watch(chat, lat, lon, now + WATCH_LENGTH, language=lang) if activate else None
        if watch:
            self.store.save(watch)
        try:
            report = self.forecast(lat, lon, now)
        except ServiceError:
            message_text = (text(lang, "watch_started_unavailable") if watch
                            else text(lang, "forecast_unavailable"))
            self.send(chat, message_text, keyboard(lang))
            return

        result = forecast_message(report, now, lang)
        if watch:
            watch.update(report.watch_periods, now)
            self.store.save(watch)
            result += "\n\n" + text(lang, "watch_started",
                                     until=local_time(watch.expires, report.zone, lang))
        self.send(chat, result, keyboard(lang))

    def tick(self):
        now = self.now()
        self.store.purge(now)
        self.pending = {
            chat: state for chat, state in self.pending.items()
            if state.get("expires", 0) > now
        }
        if not self.due and now >= self.next_scan:
            self.due.extend(self.store.active_ids(now))
            self.next_scan = now + CHECK_INTERVAL
        if not self.due:
            return

        watch = self.store.get(self.due.popleft(), now)
        if watch is None:
            return
        try:
            report = self.forecast(watch.lat, watch.lon, now)
        except ServiceError:
            self.store.purge(self.now())
            return
        checked = self.now()
        if checked >= watch.expires:
            self.store.remove(watch.chat)
            return

        periods = [(start, end) for start, end in report.watch_periods if end > checked]
        alert = watch.update(periods, checked)
        # Commit before sending so a restart or uncertain delivery cannot replay it.
        self.store.save(watch)
        if alert and self.now() < watch.expires:
            self.send(watch.chat, watch_alert_message(report.zone, periods, checked, watch.language))


def poll_once(bot, offset):
    for update in bot.telegram.updates(offset, wait=0 if bot.due else 5):
        if isinstance(update, dict) and type(update.get("update_id")) is int:
            bot.handle(update)
            offset = max(offset, update["update_id"] + 1)
    bot.tick()
    return offset


def poll(bot):
    offset = 0
    while True:
        try:
            offset = poll_once(bot, offset)
        except ServiceError:
            # Never stringify provider exceptions, request URLs, or update objects.
            print("Telegram polling unavailable. Retrying.", file=sys.stderr)
            bot.store.purge(bot.now())
            time.sleep(5)


def main():
    if sys.argv[1:] == ["--smoke"]:
        now = int(time.time())
        report = get_forecast(52.52, 13.41, now)
        print(forecast_message(report, now, "en"))
        return 0

    token = os.environ.get("RAIN_STAGING_BOT_TOKEN")
    username = os.environ.get("RAIN_STAGING_BOT_USERNAME", "").strip().removeprefix("@")
    if not token or not username:
        print("Set the dedicated staging bot token and username in the environment.", file=sys.stderr)
        return 2
    telegram = Telegram(token)
    if not telegram.check_staging(username):
        print("Dedicated staging bot identity or webhook check failed.", file=sys.stderr)
        return 2

    path = os.environ.get("RAIN_WATCH_DB") or Path.home() / ".rain-watch" / "watches.sqlite3"
    store = WatchStore(path)
    try:
        bot = RainBot(telegram, store)
        store.purge(bot.now())
        poll(bot)
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
    except Exception:
        print("Rain bot stopped because of a service or configuration error.", file=sys.stderr)
        sys.exit(1)
