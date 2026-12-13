"""Run the Telegram bot against a dedicated staging bot."""

import json
import os
import sys
import time
from collections import deque
from pathlib import Path

from forecast import ServiceError, coordinates, fetch_json, forecast_message, get_forecast, local_time
from watch import CHECK_INTERVAL, WATCH_LENGTH, Watch, WatchStore

FORECAST_BUTTON = "Дождливо или чисто"
WATCH_LOCATION_BUTTON = "Share location for 12-hour watch"
WATCH_BUTTON = "Watch for rain for 12 hours"
STOP_BUTTON = "Stop rain watch"
MAX_MESSAGE_AGE = 5 * 60
UNAVAILABLE = "The forecast is temporarily unavailable. You can share your location again to retry."
PRIVACY = (
    "Raining or Not is an independent portfolio project. Sharing your current location is optional. "
    "For a one-time forecast, I send only coordinates rounded to two decimals to Open-Meteo "
    "and keep no location history. Telegram handles the location message under its policies "
    "(https://telegram.org/privacy). This bot does not sell location data. "
    "Forecasts are informational and can change. Use official warnings for emergencies."
)
WATCH_NOTICE = (
    "To start the optional 12-hour watch, tap Share location for 12-hour watch. "
    "I keep your coordinates rounded to two decimals, your chat ID, the expiry and recent "
    "forecast comparison data for the active watch. I send the rounded point to Open-Meteo "
    "about every 30 minutes and may message you if new or earlier rain is within 3 hours. "
    "The watch expires after 12 hours. Tap Stop rain watch or send /stop to end it and "
    "delete the bot's watch record. If you cancel location sharing, no watch starts."
)


def keyboard(*, watch_setup=False):
    label = WATCH_LOCATION_BUTTON if watch_setup else FORECAST_BUTTON
    rows = [[{"text": label, "request_location": True}]]
    if not watch_setup:
        rows.append([{"text": WATCH_BUTTON}])
    rows.append([{"text": STOP_BUTTON}])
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
            "offset": offset, "timeout": wait, "allowed_updates": ["message"],
        }, timeout=wait + 5)
        if not isinstance(result, list):
            raise ServiceError
        return result

    def send(self, chat, text, markup=None):
        params = {"chat_id": chat, "text": text, "link_preview_options": {"is_disabled": True}}
        if markup:
            params["reply_markup"] = markup
        self.call("sendMessage", params)


class RainBot:
    def __init__(self, telegram, store, forecast=get_forecast, clock=time.time):
        self.telegram = telegram
        self.store = store
        self.forecast = forecast
        self.clock = clock
        self.pending = {}
        self.due = deque()
        self.next_scan = 0

    def now(self):
        return int(self.clock())

    def send(self, chat, text, markup=None):
        try:
            self.telegram.send(chat, text, markup)
            return True
        except ServiceError:
            print("Telegram reply failed.", file=sys.stderr)
            return False

    def start(self, chat, prefix=""):
        self.pending.pop(chat, None)
        self.send(chat, prefix + PRIVACY + f"\n\nTap {FORECAST_BUTTON} to share your location and check the next 24 hours.",
                  keyboard())

    def handle(self, update):
        if not isinstance(update, dict):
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

        now = self.now()
        self.store.purge(now)
        fresh = -30 <= now - sent <= MAX_MESSAGE_AGE
        text = message.get("text")
        command = text.split(maxsplit=1)[0] if isinstance(text, str) and text.strip() else ""
        if (command == "/stop" or text == STOP_BUTTON) and sent <= now + 30:
            self.store.remove(chat)
            self.pending.pop(chat, None)
            if fresh:
                self.start(chat, "Rain watch stopped.\n\n")
            return
        if not fresh:
            if "location" in message and now - sent <= 2 * MAX_MESSAGE_AGE:
                self.start(chat, "That location message is too old. Share a fresh location if you'd like to retry.\n\n")
            return
        if command in ("/start", "/privacy", "/cancel"):
            self.start(chat)
        elif command == "/watch" or text == WATCH_BUTTON:
            if self.store.get(chat, now):
                self.send(chat, "Your rain watch is already active. Send /stop to end it.")
                return
            self.pending.pop(chat, None)
            if self.send(chat, WATCH_NOTICE, keyboard(watch_setup=True)):
                self.pending[chat] = now + MAX_MESSAGE_AGE
        elif "location" in message:
            self.location(chat, message, sent, now)
        elif isinstance(text, str):
            if self.pending.get(chat, 0) > now:
                self.send(chat, "Share your location to start the watch, or send /cancel to leave setup.")
            else:
                self.start(chat)

    def location(self, chat, message, sent, now):
        location = message["location"]
        try:
            if (not isinstance(location, dict) or "live_period" in location
                    or "forward_origin" in message or "venue" in message):
                raise ValueError
            lat, lon = coordinates(location)
        except ValueError:
            self.send(chat, "Please share a fresh, one-time location using the keyboard.")
            return

        pending_until = self.pending.pop(chat, 0)
        # A location sent before the watch request cannot activate it.
        activate = (pending_until > now and pending_until - MAX_MESSAGE_AGE <= sent
                    and self.store.get(chat, now) is None)
        watch = Watch(chat, lat, lon, now + WATCH_LENGTH) if activate else None
        if watch:
            self.store.save(watch)
        try:
            zone, periods = self.forecast(lat, lon, now)
        except ServiceError:
            if watch:
                self.start(chat, "Rain watch is on for 12 hours. The forecast is temporarily unavailable.\n\n")
            else:
                self.start(chat, UNAVAILABLE + "\n\n")
            return

        result = forecast_message(zone, periods, now)
        if watch:
            watch.update(periods, now)
            self.store.save(watch)
            self.start(chat, result + f"\n\nRain watch is on until {local_time(watch.expires, zone)} local time.\n\n")
        else:
            self.send(chat, result)

    def tick(self):
        now = self.now()
        self.store.purge(now)
        self.pending = {chat: until for chat, until in self.pending.items() if until > now}
        if not self.due and now >= self.next_scan:
            self.due.extend(self.store.active_ids(now))
            self.next_scan = now + CHECK_INTERVAL
        if not self.due:
            return

        watch = self.store.get(self.due.popleft(), now)
        if watch is None:
            return
        try:
            zone, periods = self.forecast(watch.lat, watch.lon, now)
        except ServiceError:
            self.store.purge(self.now())
            return
        checked = self.now()
        if checked >= watch.expires:
            self.store.remove(watch.chat)
            return

        periods = [(start, end) for start, end in periods if end > checked]
        alert = watch.update(periods, checked)
        # Commit before sending so a restart or uncertain delivery cannot replay it.
        self.store.save(watch)
        if alert and self.now() < watch.expires:
            self.send(watch.chat, forecast_message(zone, periods, checked, alert=True))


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
        zone, periods = get_forecast(52.52, 13.41, now)
        print(forecast_message(zone, periods, now))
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
