# Raining or Not

Independent, non-commercial Telegram portfolio project. In a private bot chat, send `/start`. The main keyboard has two equal one-time choices: **Raining or Not** / **Дождливо или нет** shares a static location, while **Choose a city** / **Выбрать город** works without location access. The legacy **Дождливо или чисто** label is still accepted.

The interface language follows Telegram `User.language_code`: `ru` and `ru-*` select Russian; everything else, including a missing code, selects English. The product name **Raining or Not** is not translated.

## One-time location and city forecasts

A static location returns the forecast for the local calendar day at that point and is not added to the watch database. Live, forwarded and venue locations are not accepted. If Telegram's location button does not work, send a static point through the attachment menu or choose a city instead. If you decline or dismiss Telegram's prompt, Telegram sends no location event and the bot does not promise to process one.

City mode offers a small starter list and accepts a typed name. Open-Meteo Geocoding returns up to five explicit choices with region and country; even a single result is not selected automatically. Empty results, request failures and expired inline buttons produce localized responses. Pending city choices use an opaque in-memory token and expire after five minutes. Search text and one-time coordinates are not written to persistent storage.

The forecast includes:

- rain, snow or mixed precipitation for the point's local today;
- total precipitation for the whole local day in millimetres of water equivalent, including hours already elapsed;
- fresh snow separately in centimetres whenever snow is forecast;
- when available, an hourly precipitation window limited to the remainder of that local day.

Zero precipitation is stated explicitly. Missing, stale, incomplete or failed provider data produces an unavailable response, never a synthetic zero. Snow without rain is never described as dry.

## Optional 12-hour watch

Tap **Watch for rain for 12 hours** (or send `/watch`), then tap **Share location for 12-hour watch** within five minutes. This separate explicit consent is required: an ordinary static location or a city selection never starts a watch. The same watch location also returns an immediate local-day forecast.

The watch checks Open-Meteo about every 30 minutes. It can alert when new rain appears within the next three hours or the next rain moves at least an hour earlier into that window. The first usable forecast establishes a baseline. An unchanged forecast generates no alert, alerts are spaced at least an hour apart, and a stale baseline is refreshed after a longer outage. Forecast errors never produce a no-rain message. Notifications use the language captured at opt-in, including after a restart.

Tap **Stop rain watch** / **Остановить наблюдение** or send `/stop` to remove the watch. Active watches expire after 12 hours and are never extended automatically. Send `/cancel` to leave watch setup immediately, or let the five-minute setup window expire. You can ask for a one-time forecast while a watch is active.

## Privacy and forecast source

For a one-time request, the bot processes the location or chosen city for the current forecast and retains no location or search history. Open-Meteo receives the point rounded to two decimal degrees; Open-Meteo Geocoding receives the typed city name. Neither provider receives a Telegram identity. Pending city candidates are held only in memory until selection, replacement or expiry. Telegram handles messages under its [privacy policy](https://telegram.org/privacy). The bot does not sell location data, run analytics or follow live location.

Watch setup holds only the pending chat state in memory for up to five minutes. An active watch stores the rounded point, chat ID, interface language, expiry and recent forecast comparison and alert timing in a local SQLite file. The running bot removes records on stop and promptly at expiry. After downtime it purges expired records before resuming. A stopped or expired watch has no retained logical record. The app creates no backups of the database. Keep its directory out of backups, snapshots and sync. Storage or infrastructure outside the bot can have its own retention, including [Open-Meteo](https://open-meteo.com/en/privacy) and Telegram. Deleting a watch does not delete Telegram chat messages.

Forecasts are adapted from [Open-Meteo](https://open-meteo.com/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). See the [forecast documentation](https://open-meteo.com/en/docs) and [non-commercial service terms and limits](https://open-meteo.com/en/terms). The bot uses the nearest model cell for rounded coordinates. Hourly `precipitation` supplies the all-type daily sum, while `rain`/`showers` and `snowfall` determine the type and separate snow depth.

## Run and verify

Use Python 3.10+ on a Unix-like system with the IANA time-zone database available. On Windows, run inside WSL; native Windows is not supported. No third-party Python packages or paid services are required.

```sh
python3 -B check.py
python3 -B bot.py --smoke
```

`check.py` is the same verification CI runs on every pull request: it preflights the environment (Python 3.10+, POSIX file locking, IANA time zones), audits every module against the standard-library-only promise, syntax-checks all files, then runs `python -B -m unittest discover -v`. The suite can still be run alone with `python3 -B -m unittest discover -v`. See CONTRIBUTING.md.

The smoke command uses the public sample point 52.52, 13.41 in Berlin and requires only forecast API access. Tests use a fake clock, Telegram transport, geocoder and forecast endpoint; they cover language fallback, legacy buttons, no-storage one-time requests, same-named cities, stale callbacks, precipitation types, incomplete data, local-day/DST boundaries and explicit watch consent.

For a client check, load `RAIN_STAGING_BOT_TOKEN` through your secret environment and set `RAIN_STAGING_BOT_USERNAME` to the username of a confirmed dedicated staging bot. Run one instance with `python3 -B bot.py`. Its startup checks the bot identity and that it has no webhook configured, then uses polling. The app makes no webhook changes.

A short Telegram smoke scenario:

1. With Telegram set to Russian, send `/start`; verify **Дождливо или нет** and **Выбрать город**, then send a static point and check local-day units and the elapsed-hours note.
2. Choose a city, search for `Springfield`, select a specific region/country and verify that no watch starts.
3. Repeat `/start` with an unknown or missing Telegram language and verify English.
4. Opt in with `/watch`, share a fresh static point, then send `/stop` and verify deletion/stop confirmation.

Watch data defaults to `~/.rain-watch/watches.sqlite3`. For local testing set `RAIN_WATCH_DB` to a SQLite path in a private, unbacked directory. Use one instance per watch database. Existing v0.1.0 watch databases are migrated in place with an `en` language default; the 12-hour retention behavior is unchanged.
