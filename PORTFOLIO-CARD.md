# Portfolio card (two sentences)

Raining or Not is a Telegram bot that reports rain, snow, and mixed precipitation for a chosen city or a shared location, without requiring location permission for city lookup. One-time forecasts are separate from opt-in rain alerts; missing forecast data is reported as unavailable, not zero.

# Screenshot checklist (not yet captured)

1. `/start` keyboard in English and Russian, showing the two equal one-time buttons.
2. Local-day forecast reply with the elapsed-hours note (the `--smoke` output for Berlin 52.52, 13.41 works).
3. A snow-day reply: mm total plus a separate fresh-snow cm line.
4. City search results with region/country labels, including same-named cities.
5. Watch opt-in: consent notice with the location-share button, then an alert message and a `/stop` confirmation.
6. The expired-button reply for a stale or malformed city callback (wait out the five-minute window in the staging bot).
