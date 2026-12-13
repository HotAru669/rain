# Raining or Not - case study

Repo: `HotAru669/rain`, main @ `4f2fa31`. Sources: README.md, bot.py, forecast.py, cities.py, test_bot.py.

## Problem

Raining or Not is a Telegram bot for checking local precipitation by city or shared location, with separate opt-in rain alerts.

## User flow

`/start` shows two equal one-time choices plus watch and stop controls; the interface follows Telegram's language code (Russian or English).

- **Raining or Not** shares a static point and returns that point's local-calendar-day forecast: precipitation type, daily total in mm of water equivalent including already-elapsed hours, fresh snow in centimetres when snow is forecast, and a window for the rest of the day. Declining the prompt sends no event and promises nothing.
- **Choose a city** needs no location: a starter list or typed name returns up to five explicit region/country choices, and the user always picks one.
- **Watch for rain for 12 hours** is separate opt-in consent: a notice, then a location shared within five minutes. It rechecks Open-Meteo about every 30 minutes, alerting only on new rain within three hours or rain moving at least an hour earlier. `/stop` removes it; the 12-hour expiry is never extended.

## Engineering decisions

1. **City lookup without location permission.** City state lives only in memory behind an opaque token that expires after five minutes; stale, malformed, or replaced callbacks get safe localized replies. One-time requests write nothing to the watch database, coordinates are rounded to two decimals before leaving the bot, and no Telegram identity reaches the providers.
2. **Fail-closed precipitation semantics.** Provider payloads are validated strictly (complete hourly grid, freshness window, finite non-negative values); stale, incomplete, or failed data yields "temporarily unavailable," never a synthetic zero. Snow reports separately in centimetres and is never described as dry; only the point's own time zone defines the local day, DST included.

## Test coverage

The 26-test suite drives the bot through a fake clock, Telegram transport, geocoder, and forecast endpoint, covering language fallback, legacy buttons, no-storage one-time requests, same-named cities, stale callbacks, precipitation types, missing data, local-day/DST boundaries, explicit watch consent, alert deduplication and throttling, restart survival, expiry, error sanitization, and database file permissions. This write-up did not run the suite. The README prescribes a `--smoke` run and a four-step staging Telegram scenario; those client checks were not performed here.

## Limitations

Static points only (live, forwarded, venue rejected); a single Open-Meteo dependency with nearest-cell accuracy; 12-hour watch horizon and three-hour alert window; four starter cities; Unix/WSL required; one instance per watch database. The project reports no metrics, users, or uptime.
