# Raining or Not

Independent, non-commercial Telegram portfolio project. In a private bot chat, send `/start`, then tap **Дождливо или чисто** and accept any location prompt shown by Telegram. The bot gives the next hourly rain or shower window, or tells you there's no rain forecast over the next 24 hours. Times are local to the shared point. If you decline or dismiss the client prompt, Telegram sends no location update and the bot takes no action. You can try again whenever you like.

## Optional 12-hour watch

Tap **Watch for rain for 12 hours** (or send `/watch`), then tap **Share location for 12-hour watch** within five minutes. The same location also returns an immediate forecast. The watch checks Open-Meteo about every 30 minutes. It can alert when new rain appears within the next three hours or the next rain moves at least an hour earlier into that window. The first usable forecast establishes a baseline. An unchanged forecast generates no alert, alerts are spaced at least an hour apart, and a stale baseline is refreshed after a longer outage. Forecast errors never produce a no-rain message.

Tap **Stop rain watch** or send `/stop` to remove the watch. Active watches expire after 12 hours and are never extended automatically. Dismissing Telegram's location prompt sends no update. Send `/cancel` to leave watch setup immediately, or let the five-minute setup window expire. You can ask for a one-time forecast while a watch is active.

## Privacy and forecast source

For a one-time request, the bot processes the location for the current forecast and keeps no location history. Open-Meteo receives the point rounded to two decimal degrees and receives no Telegram identity. Telegram handles the location message under its [privacy policy](https://telegram.org/privacy). The bot does not sell location data, run analytics or follow live location. The forecast is informational and can change. Use official warnings for emergencies.

Watch setup holds only your chat ID in memory for up to five minutes. An active watch stores the rounded point, the chat ID, expiry and recent forecast comparison and alert timing in a local SQLite file. The running bot removes records on stop and promptly at expiry. After downtime it purges expired records before resuming, so an expired watch is never checked or alerted on restart. A stopped or expired watch has no retained logical record. The app creates no backups of the database. Keep its directory out of backups, snapshots and sync. Storage or infrastructure outside the bot can have its own retention, including [Open-Meteo](https://open-meteo.com/en/privacy) and Telegram. Deleting a watch does not delete Telegram chat messages.

Forecasts are adapted from [Open-Meteo](https://open-meteo.com/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). See the [forecast documentation](https://open-meteo.com/en/docs) and [non-commercial service terms and limits](https://open-meteo.com/en/terms). The bot uses the nearest model cell for rounded coordinates and treats nonzero hourly rain or showers as a rain window.

## Run and verify

Use Python 3.10+ on a Unix-like system with the IANA time-zone database available. On Windows, run inside WSL; native Windows is not supported. The old virtual environment is not shipped.

```sh
python3 -B -m unittest discover -v
python3 -B bot.py --smoke
```

The smoke command uses a public sample point in Berlin and requires only forecast API access. Tests use a fake clock, Telegram transport and forecast endpoint.

For a client check, load `RAIN_STAGING_BOT_TOKEN` through your secret environment and set `RAIN_STAGING_BOT_USERNAME` to the username of a confirmed dedicated staging bot. Run one instance with `python3 -B bot.py`. Its startup checks the bot identity and that it has no webhook configured, then uses polling. The app makes no webhook changes. With the bot running, open its private chat, send `/start`, tap the location button and verify that Telegram returns a local rain window or no-rain result. You can also opt in via the watch button and verify that `/stop` returns a confirmation.

Watch data defaults to `~/.rain-watch/watches.sqlite3`. For local testing set `RAIN_WATCH_DB` to a SQLite path in a private, unbacked directory. Use one instance per watch database.
