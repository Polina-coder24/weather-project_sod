# -*- coding: utf-8 -*-
"""
Сборщик данных Open-Meteo Historical Weather API для проекта ДЗ 1-4.

Источник: https://open-meteo.com/en/docs/historical-weather-api
Вопрос ДЗ 1: температура 24.12.2025 в СПб, Выборге, Гатчине.
ДЗ 2: расширяем период до 01.10.2025 - 31.03.2026, те же 3 города.

Пометка об использовании ИИ:
- структура функций (get_json / collect_city / collect_all / save_raw) предложена ИИ-ассистентом;
- параметры запроса и логика разбора JSON — по документации Open-Meteo и лекции 2;
- обработка ошибок, timeout, паузы — по требованиям ДЗ 2.
"""

import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

BASE_URL = "https://archive-api.open-meteo.com/v1/archive"
TIMEOUT = 15
PAUSE_SECONDS = 2

CITIES = {
    "Санкт-Петербург": {"latitude": 59.94, "longitude": 30.31},
    "Выборг":         {"latitude": 60.71, "longitude": 28.75},
    "Гатчина":        {"latitude": 59.58, "longitude": 30.13},
}

START_DATE = "2025-10-01"
END_DATE   = "2026-03-31"
DAILY_VARS = ["temperature_2m_max", "temperature_2m_min", "temperature_2m_mean"]
TIMEZONE   = "Europe/Moscow"


def get_json(url, params=None, timeout=TIMEOUT):
    """Один GET-запрос с timeout и проверкой статуса.
    Возвращает dict/list или None при сетевой ошибке / 4xx / 5xx."""
    try:
        response = requests.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.Timeout:
        print(f"[TIMEOUT] {url} — сервер не ответил за {timeout} с")
        return None
    except requests.exceptions.HTTPError as error:
        print(f"[HTTP {error.response.status_code}] {error.response.url}")
        return None
    except requests.exceptions.RequestException as error:
        print(f"[REQUEST ERROR] {url}: {error}")
        return None


def collect_city(city, coords):
    """Собирает дневные температуры за START_DATE..END_DATE для одного города.
    Возвращает DataFrame или None при ошибке."""
    params = {
        "latitude":  coords["latitude"],
        "longitude": coords["longitude"],
        "start_date": START_DATE,
        "end_date":   END_DATE,
        "daily":      ",".join(DAILY_VARS),
        "timezone":   TIMEZONE,
    }
    data = get_json(BASE_URL, params=params)
    if not data or "daily" not in data:
        print(f"[SKIP] {city}: в ответе нет блока 'daily'")
        return None

    df = pd.DataFrame(data["daily"])
    df["city"] = city
    df["api_latitude"]  = data.get("latitude")
    df["api_longitude"] = data.get("longitude")
    print(f"  {city}: {len(df)} строк")
    return df


def collect_all():
    """Цикл по городам с паузой между запросами (time.sleep).
    Возвращает объединённый DataFrame."""
    frames = []
    for city, coords in CITIES.items():
        df = collect_city(city, coords)
        if df is not None:
            frames.append(df)
        time.sleep(PAUSE_SECONDS)   # разумная пауза между запросами

    if not frames:
        raise SystemExit("Ни одного города не удалось собрать — прерываем")

    df_all = pd.concat(frames, ignore_index=True)
    cols = ["city", "time",
            "temperature_2m_max", "temperature_2m_min", "temperature_2m_mean",
            "api_latitude", "api_longitude"]
    return df_all[cols]


def save_raw(df, out_dir="data/raw"):
    """Сохраняет сырой снимок в CSV с датой-временем в имени файла.
    Повторный запуск создаёт новый файл и не перезаписывает старый."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    file_name = f"weather_snapshot_{stamp}.csv"
    full_path = out_path / file_name
    df.to_csv(full_path, index=False, encoding="utf-8")
    print(f"\nСохранено: {full_path}")
    print(f"Строк: {len(df)}, столбцов: {df.shape[1]}")
    return full_path


def main():
    print(f"Период:  {START_DATE} .. {END_DATE}")
    print(f"Города:  {', '.join(CITIES)}")
    print(f"Поля:    {DAILY_VARS}\n")

    df = collect_all()
    save_raw(df)


if __name__ == "__main__":
    main()