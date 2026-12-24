"""Загрузка погоды из Open-Meteo и сохранение в базе данных."""
from datetime import date, timedelta

import requests
from django.db import transaction
from django.utils import timezone

from energy.models import WeatherDay

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

TIMEOUT = 10  # секунд на один запрос
DAILY_VARIABLES = "temperature_2m_mean,temperature_2m_min,temperature_2m_max"
MAX_FORECAST_DAYS = 16
ARCHIVE_LAG_DAYS = 7  # архив отстаёт от текущей даты, свежие дни берём из прогнозного API


class WeatherLoadError(Exception):
    """Не удалось получить или разобрать данные о погоде."""


def _get_json(url, params):
    """GET-запрос с таймаутом; любые сбои превращает в WeatherLoadError."""
    try:
        response = requests.get(url, params=params, timeout=TIMEOUT)
        response.raise_for_status()
    except requests.Timeout as exc:
        raise WeatherLoadError("Сервис погоды не ответил вовремя.") from exc
    except requests.HTTPError as exc:
        status = exc.response.status_code
        raise WeatherLoadError(f"Сервис погоды вернул ошибку {status}.") from exc
    except requests.RequestException as exc:
        raise WeatherLoadError("Нет соединения с сервисом погоды.") from exc

    try:
        return response.json()
    except ValueError as exc:
        raise WeatherLoadError("Сервис погоды вернул некорректный ответ.") from exc


def geocode_city(name):
    """Возвращает (широта, долгота, официальное название) для города России."""
    data = _get_json(
        GEOCODING_URL,
        {"name": name, "count": 1, "language": "ru", "countryCode": "RU", "format": "json"},
    )
    results = data.get("results")
    if not results:
        raise WeatherLoadError(f"Город «{name}» не найден.")
    place = results[0]
    try:
        return place["latitude"], place["longitude"], place["name"]
    except KeyError as exc:
        raise WeatherLoadError("В ответе геокодера нет координат.") from exc


def _parse_daily(data):
    """Проверяет структуру ответа и возвращает список (дата, средняя, мин, макс)."""
    daily = data.get("daily")
    if not isinstance(daily, dict):
        raise WeatherLoadError("В ответе нет блока с дневными данными.")
    try:
        days = daily["time"]
        means = daily["temperature_2m_mean"]
        mins = daily["temperature_2m_min"]
        maxs = daily["temperature_2m_max"]
    except KeyError as exc:
        raise WeatherLoadError(f"В ответе нет поля {exc}.") from exc
    if not (len(days) == len(means) == len(mins) == len(maxs)):
        raise WeatherLoadError("Списки в ответе имеют разную длину.")

    rows = []
    for day, mean, tmin, tmax in zip(days, means, mins, maxs):
        if mean is None or tmin is None or tmax is None:
            continue  # данные за этот день ещё не готовы
        rows.append((date.fromisoformat(day), mean, tmin, tmax))
    return rows


@transaction.atomic
def _save(home, rows):
    """Сохраняет дни без дублей: существующая запись обновляется."""
    today = timezone.localdate()
    for day, mean, tmin, tmax in rows:
        WeatherDay.objects.update_or_create(
            home=home,
            date=day,
            defaults={
                "temp_mean": mean,
                "temp_min": tmin,
                "temp_max": tmax,
                "is_forecast": day > today,
            },
        )
    return len(rows)


def load_history(home, start):
    """Загружает фактическую погоду из архива с даты start."""
    end = timezone.localdate() - timedelta(days=ARCHIVE_LAG_DAYS)
    if start > end:
        return 0  # период целиком покрывается прогнозным API
    data = _get_json(
        ARCHIVE_URL,
        {
            "latitude": home.latitude,
            "longitude": home.longitude,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "daily": DAILY_VARIABLES,
            "timezone": "auto",
        },
    )
    return _save(home, _parse_daily(data))


def load_forecast(home, days):
    """Загружает последние дни и прогноз на days дней вперёд."""
    if not 1 <= days <= MAX_FORECAST_DAYS:
        raise WeatherLoadError(f"Горизонт прогноза: от 1 до {MAX_FORECAST_DAYS} дней.")
    data = _get_json(
        FORECAST_URL,
        {
            "latitude": home.latitude,
            "longitude": home.longitude,
            "daily": DAILY_VARIABLES,
            "past_days": ARCHIVE_LAG_DAYS,
            "forecast_days": days,
            "timezone": "auto",
        },
    )
    return _save(home, _parse_daily(data))


def refresh_weather(home, forecast_days=14):
    """Обновляет погоду жилья: история с первого показания счётчика и прогноз."""
    first_reading = home.readings.order_by("date").first()
    if first_reading is None:
        raise WeatherLoadError("Нет показаний счётчика: неизвестно, за какой период нужна погода.")
    loaded = load_history(home, first_reading.date)
    loaded += load_forecast(home, forecast_days)
    return loaded