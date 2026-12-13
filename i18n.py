"""Telegram language selection and user-facing strings."""

LANGUAGES = {"en", "ru"}

STRINGS = {
    "en": {
        "forecast_button": "Raining or Not",
        "city_button": "Choose a city",
        "watch_button": "Watch for rain for 12 hours",
        "watch_location_button": "Share location for 12-hour watch",
        "stop_button": "Stop rain watch",
        "privacy": (
            "Raining or Not is an independent portfolio project. Location and city search are optional. "
            "For a one-time forecast, only a point rounded to two decimals is sent to Open-Meteo; "
            "city names are sent to Open-Meteo Geocoding. No Telegram ID is sent to either provider. "
            "The bot keeps no one-time locations or city searches. Telegram handles messages under its "
            "policies (https://telegram.org/privacy). This bot does not sell location data. "
            "Forecasts are informational; use official warnings for emergencies."
        ),
        "start_hint": (
            "Tap {forecast} to share a static location, or {city} to search without location access.\n"
            "If the location button does not work, send a static point through Telegram's attachment "
            "menu or choose a city. If you decline or dismiss Telegram's prompt, no location event is sent."
        ),
        "location_hint": (
            "Send a fresh static point with the location button or Telegram's attachment menu, "
            "or tap {city} to continue without location access."
        ),
        "invalid_location": "Live, forwarded and venue locations are not supported. Send a fresh static point or choose a city.",
        "stale_location": "That location message is too old. Send a fresh static point if you want to retry.",
        "forecast_unavailable": "The forecast is temporarily unavailable. No precipitation amount has been assumed. Please retry.",
        "city_prompt": "Choose a starter city or send a city name. Search results include region and country; nothing is selected automatically.",
        "city_results": "Choose one of these cities, or send another name:",
        "city_empty": "No cities found. Try a different spelling or another city name.",
        "city_unavailable": "City search is temporarily unavailable. Try again or use a static location.",
        "city_expired": "These city buttons have expired. Tap {city} and search again.",
        "city_selected": "City selected",
        "no_region": "region not specified",
        "no_country": "country not specified",
        "watch_notice": (
            "Optional 12-hour rain watch: tap {location} to give explicit consent and share a static point. "
            "Only then will the bot store your chat ID, rounded coordinates, language, expiry and recent "
            "rain comparison data. The rounded point is sent to Open-Meteo about every 30 minutes. "
            "The watch expires after 12 hours. Tap {stop} or send /stop to end it and delete its record. "
            "If you decline or dismiss Telegram's prompt, no event is sent and no watch starts."
        ),
        "watch_already": "Your rain watch is already active. Send /stop to end it.",
        "watch_reminder": "Share a static location to start the watch, or send /cancel to leave setup.",
        "watch_started": "Rain watch is on until {until} local time.",
        "watch_started_unavailable": "Rain watch is on for 12 hours, but the forecast is temporarily unavailable.",
        "watch_stopped": "Rain watch stopped.",
        "none": "No precipitation is expected today, {date}, at the selected point.",
        "kind_rain": "rain",
        "kind_snow": "snow",
        "kind_mixed": "mixed precipitation (rain and snow)",
        "daily_type": "Today's precipitation at the selected point ({date}, local time): {kind}.",
        "daily_total": "Total precipitation for the whole local day: {amount} mm (water equivalent, all precipitation types).",
        "fresh_snow": "Fresh snow: {amount} cm.",
        "includes_past": "The daily total includes hours that have already elapsed today.",
        "daily_window": "Precipitation window for the rest of today: {start} to {end} local time.",
        "now": "now",
        "watch_alert": "Rain watch update: next rain window is {start} to {end} local time.",
        "source": (
            "Hourly forecast adapted from Open-Meteo (https://open-meteo.com/). "
            "Timing can change. Use official warnings for emergencies."
        ),
    },
    "ru": {
        "forecast_button": "Дождливо или нет",
        "city_button": "Выбрать город",
        "watch_button": "Наблюдать за дождём 12 часов",
        "watch_location_button": "Поделиться геопозицией для наблюдения 12 часов",
        "stop_button": "Остановить наблюдение",
        "privacy": (
            "Raining or Not — независимый некоммерческий проект. Геопозиция и поиск города необязательны. "
            "Для разового прогноза в Open-Meteo отправляется только точка, округлённая до двух знаков; "
            "название города отправляется в Open-Meteo Geocoding. Telegram ID не передаётся ни одному из сервисов. "
            "Бот не сохраняет разовые координаты и поисковые запросы. Telegram обрабатывает сообщения по своим "
            "правилам (https://telegram.org/privacy). Бот не продаёт данные о местоположении. "
            "Прогноз справочный; при опасной погоде следуйте официальным предупреждениям."
        ),
        "start_hint": (
            "Нажмите «{forecast}», чтобы отправить статическую геопозицию, или «{city}», чтобы найти город без геодоступа.\n"
            "Если кнопка геопозиции не сработала, отправьте статическую точку через меню вложений Telegram "
            "или выберите город. Если вы отклоните или закроете запрос Telegram, событие геопозиции не поступит."
        ),
        "location_hint": (
            "Отправьте новую статическую точку кнопкой геопозиции или через меню вложений Telegram "
            "либо нажмите «{city}», чтобы продолжить без геодоступа."
        ),
        "invalid_location": "Live location, пересланные точки и места не поддерживаются. Отправьте новую статическую точку или выберите город.",
        "stale_location": "Это сообщение с геопозицией слишком старое. Для повтора отправьте новую статическую точку.",
        "forecast_unavailable": "Прогноз временно недоступен. Нулевые осадки не подставляются. Попробуйте ещё раз.",
        "city_prompt": "Выберите город из списка или отправьте название. В результатах указаны регион и страна; первый вариант автоматически не выбирается.",
        "city_results": "Выберите один из вариантов или отправьте другое название:",
        "city_empty": "Города не найдены. Проверьте написание или попробуйте другое название.",
        "city_unavailable": "Поиск городов временно недоступен. Повторите попытку или отправьте статическую точку.",
        "city_expired": "Эти кнопки городов устарели. Нажмите «{city}» и выполните поиск снова.",
        "city_selected": "Город выбран",
        "no_region": "регион не указан",
        "no_country": "страна не указана",
        "watch_notice": (
            "Необязательное наблюдение за дождём 12 часов: нажмите «{location}», чтобы явно согласиться и отправить статическую точку. "
            "Только после этого бот сохранит chat ID, округлённые координаты, язык, срок окончания и данные "
            "для сравнения прогнозов дождя. Округлённая точка отправляется в Open-Meteo примерно каждые 30 минут. "
            "Наблюдение закончится через 12 часов. Нажмите «{stop}» или отправьте /stop, чтобы остановить его и удалить запись. "
            "Если вы отклоните или закроете запрос Telegram, событие не поступит и наблюдение не начнётся."
        ),
        "watch_already": "Наблюдение за дождём уже активно. Отправьте /stop, чтобы остановить его.",
        "watch_reminder": "Отправьте статическую геопозицию для начала наблюдения или /cancel для выхода из настройки.",
        "watch_started": "Наблюдение за дождём активно до {until} по местному времени.",
        "watch_started_unavailable": "Наблюдение за дождём активно на 12 часов, но прогноз временно недоступен.",
        "watch_stopped": "Наблюдение за дождём остановлено.",
        "none": "Осадков не ожидается сегодня, {date}, в выбранной точке.",
        "kind_rain": "дождь",
        "kind_snow": "снег",
        "kind_mixed": "смешанные осадки (дождь и снег)",
        "daily_type": "Осадки сегодня в выбранной точке ({date}, местное время): {kind}.",
        "daily_total": "Сумма всех осадков за местные сутки: {amount} мм (в пересчёте на воду).",
        "fresh_snow": "Свежий снег: {amount} см.",
        "includes_past": "Суточная сумма включает уже прошедшие часы сегодня.",
        "daily_window": "Окно осадков до конца местных суток: {start} — {end} по местному времени.",
        "now": "сейчас",
        "watch_alert": "Обновление наблюдения за дождём: ближайшее окно дождя — {start} — {end} по местному времени.",
        "source": (
            "Почасовой прогноз адаптирован из Open-Meteo (https://open-meteo.com/). "
            "Сроки могут меняться. При опасной погоде следуйте официальным предупреждениям."
        ),
    },
}

MONTHS = {
    "en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
    "ru": ("янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"),
}


def language(code):
    """Map Telegram User.language_code to a supported language, defaulting to English."""
    if not isinstance(code, str):
        return "en"
    normalized = code.strip().replace("_", "-").casefold()
    if normalized == "ru" or normalized.startswith("ru-"):
        return "ru"
    return "en"


def text(lang, key, **values):
    return STRINGS[lang if lang in LANGUAGES else "en"][key].format(**values)


def button(lang, key):
    return text(lang, key)


def format_date(value, lang):
    return f"{value.day} {MONTHS[lang][value.month - 1]}"
