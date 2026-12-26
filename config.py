# -*- coding: utf-8 -*-
"""Настройки Flask-приложения ДЗ 4 (погода, Open-Meteo)."""
import os

CSV_PATH = os.getenv("DATA_FILE", "data/processed/clean.csv")

X_COLUMN = "time"
Y_COLUMN = "temperature_2m_mean"
FILTER_COLUMN = "city"

FILTER_OPTIONS = {
    "all": "Все города",
    "Санкт-Петербург": "Санкт-Петербург",
    "Выборг": "Выборг",
    "Гатчина": "Гатчина",
}
DEFAULT_FILTER = "all"

CHART_TYPE = "line"
AGGREGATION = "mean"
X_IS_DATE = True

PAGE_TITLE = "Погода в Ленинградской области: среднесуточная температура"
PAGE_SUBTITLE = "Санкт-Петербург, Выборг и Гатчина · октябрь 2025 — март 2026"
FILTER_LABEL = "Выберите город"
X_LABEL = "Дата"
Y_LABEL = "Среднесуточная температура, °C"
SOURCE_NOTE = (
    "Данные: Open-Meteo Historical Weather API (архив), "
    "2025-10-01 — 2026-03-31 · open-meteo.com"
)
