# -*- coding: utf-8 -*-
"""
Воспроизводимый конвейер очистки raw -> processed (ДЗ 3).

Пометка об использовании ИИ:
- каркас конвейера (шаги, .pipe, журнал, assert-ы) подготовлен с помощью ИИ-ассистента;
- правила очистки и доменные границы обоснованы для проекта Open-Meteo
  (Санкт-Петербург, Выборг, Гатчина, 2025-10-01..2026-03-31).
"""
from pathlib import Path
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

EXPECTED_CITIES = {"Санкт-Петербург", "Выборг", "Гатчина"}
TARGET_DATE = pd.Timestamp("2025-12-24")
MIN_PLAUSIBLE_TEMP = -45.0
MAX_PLAUSIBLE_TEMP = 35.0
MIN_EXPECTED_ROWS = 500


def find_latest_raw(raw_dir: Path = RAW_DIR) -> Path:
    """Находит самый свежий сырой снимок weather_snapshot_*.csv."""
    files = sorted(raw_dir.glob("weather_snapshot_*.csv"))
    if not files:
        raise FileNotFoundError(f"В {raw_dir} нет файлов weather_snapshot_*.csv")
    return files[-1]


def load_raw(path: Path) -> pd.DataFrame:
    """Читает сырой CSV без изменения файла на диске."""
    return pd.read_csv(path, encoding="utf-8")


def normalize_types(df: pd.DataFrame) -> pd.DataFrame:
    """Шаг 1. Приводим типы: дата -> datetime, числа -> float."""
    out = df.copy()
    out["city"] = out["city"].astype(str).str.strip()
    out["time"] = pd.to_datetime(out["time"], errors="raise")
    num_cols = [
        "temperature_2m_max",
        "temperature_2m_min",
        "temperature_2m_mean",
        "api_latitude",
        "api_longitude",
    ]
    for col in num_cols:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    return out


def check_duplicates_and_missing(df: pd.DataFrame, journal: list) -> pd.DataFrame:
    """Шаг 2. Проверяем полные дубликаты, дубли бизнес-ключа (city, time) и пропуски."""
    rows_before = len(df)
    full_dupes = int(df.duplicated().sum())
    if full_dupes:
        df = df.drop_duplicates().copy()
    journal.append({
        "field": "all_columns",
        "rule": "drop_full_duplicates",
        "why": "Полные дубликаты не несут новой информации и искажают агрегаты",
        "rows_before": rows_before,
        "rows_after": len(df),
        "potential_loss": "Нет: строки полностью идентичны" if full_dupes == 0 else f"Удалено {full_dupes} полных дубликатов",
    })

    rows_before_key = len(df)
    key_dupes = int(df.duplicated(subset=["city", "time"]).sum())
    if key_dupes:
        df = df.drop_duplicates(subset=["city", "time"], keep="first").copy()
    journal.append({
        "field": "city + time",
        "rule": "drop_business_key_duplicates",
        "why": "Одна строка = один город за одни сутки; ключ (city, time) должен быть уникален",
        "rows_before": rows_before_key,
        "rows_after": len(df),
        "potential_loss": "Нет: дубликатов бизнес-ключа не обнаружено" if key_dupes == 0 else f"Удалено {key_dupes} дубликатов ключа (оставлена первая запись)",
    })

    critical = ["city", "time", "temperature_2m_max", "temperature_2m_min", "temperature_2m_mean"]
    rows_before_na = len(df)
    na_mask = df[critical].isna().any(axis=1)
    na_count = int(na_mask.sum())
    if na_count:
        df = df[~na_mask].copy()
    journal.append({
        "field": ", ".join(critical),
        "rule": "drop_rows_with_missing_critical_fields",
        "why": "Без города, даты или температур невозможно ответить на вопрос проекта",
        "rows_before": rows_before_na,
        "rows_after": len(df),
        "potential_loss": "Нет: пропусков не обнаружено" if na_count == 0 else f"Удалено {na_count} строк с пропусками",
    })
    return df


def apply_domain_rules(df: pd.DataFrame, journal: list) -> pd.DataFrame:
    """Шаг 3. Проверяем предметные ограничения температур."""
    rows_before = len(df)
    order_mask = (
        (df["temperature_2m_min"] <= df["temperature_2m_mean"])
        & (df["temperature_2m_mean"] <= df["temperature_2m_max"])
    )
    bad_order = int((~order_mask).sum())
    if bad_order:
        df = df[order_mask].copy()
    journal.append({
        "field": "temperature_2m_min / mean / max",
        "rule": "drop_if_min_mean_max_order_violated",
        "why": "Среднесуточная температура физически не может быть ниже минимума или выше максимума",
        "rows_before": rows_before,
        "rows_after": len(df),
        "potential_loss": "Нет: нарушений порядка не обнаружено" if bad_order == 0 else f"Удалено {bad_order} строк с нарушенным порядком",
    })

    rows_before_bounds = len(df)
    temp_cols = ["temperature_2m_max", "temperature_2m_min", "temperature_2m_mean"]
    in_bounds = pd.Series(True, index=df.index)
    for col in temp_cols:
        in_bounds &= df[col].between(MIN_PLAUSIBLE_TEMP, MAX_PLAUSIBLE_TEMP)
    bad_bounds = int((~in_bounds).sum())
    if bad_bounds:
        df = df[in_bounds].copy()
    journal.append({
        "field": "temperature_2m_max / min / mean",
        "rule": f"drop_out_of_domain_bounds[{MIN_PLAUSIBLE_TEMP}; {MAX_PLAUSIBLE_TEMP}]",
        "why": "Выход за -45..+35 °C для Ленинградской области физически невозможен (защита от ошибок API)",
        "rows_before": rows_before_bounds,
        "rows_after": len(df),
        "potential_loss": "Нет: значений вне физических границ не обнаружено" if bad_bounds == 0 else f"Удалено {bad_bounds} строк вне доменных границ",
    })

    rows_before_iqr = len(df)
    q1 = df["temperature_2m_mean"].quantile(0.25)
    q3 = df["temperature_2m_mean"].quantile(0.75)
    iqr = q3 - q1
    low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    iqr_outliers = int(((df["temperature_2m_mean"] < low) | (df["temperature_2m_mean"] > high)).sum())
    journal.append({
        "field": "temperature_2m_mean",
        "rule": "diagnose_iqr_outliers_kept",
        "why": "Редкие, но физически возможные морозы/оттепели в регионе; удаление по IQR без предметной причины исказило бы зимнюю картину",
        "rows_before": rows_before_iqr,
        "rows_after": len(df),
        "potential_loss": f"Нет: статистических выбросов {iqr_outliers}, все сохранены как реальные значения",
    })
    return df


def add_derived_features(df: pd.DataFrame) -> pd.DataFrame:
    """Шаг 4. Добавляем производные признаки."""
    out = df.copy()
    out["temp_range"] = out["temperature_2m_max"] - out["temperature_2m_min"]
    out["is_target_date"] = out["time"] == TARGET_DATE
    return out


def validate_clean(df: pd.DataFrame) -> None:
    """Шаг 5. Содержательные assert-ы (минимум три)."""
    assert not df.empty, "Результат очистки пуст"
    assert len(df) >= MIN_EXPECTED_ROWS, f"Слишком мало строк: {len(df)} < {MIN_EXPECTED_ROWS}"
    assert not df.duplicated(subset=["city", "time"]).any(), "Ключ (city, time) не уникален"
    critical = ["city", "time", "temperature_2m_max", "temperature_2m_min", "temperature_2m_mean"]
    assert df[critical].notna().all().all(), "Есть пропуски в критических полях"
    assert (
        (df["temperature_2m_min"] <= df["temperature_2m_mean"])
        & (df["temperature_2m_mean"] <= df["temperature_2m_max"])
    ).all(), "Нарушен порядок min <= mean <= max"
    assert set(df["city"].unique()) == EXPECTED_CITIES, f"Неожиданный набор городов: {df['city'].unique()}"
    assert (df["temp_range"] >= 0).all(), "Отрицательная суточная амплитуда"
    target_rows = len(df[df["is_target_date"]])
    assert target_rows == 3, f"На 2025-12-24 ожидалось 3 строки (по городам), получено {target_rows}"


def save_processed(df: pd.DataFrame, journal: list) -> None:
    """Шаг 6. Сохраняет clean.csv, cleaning_journal.csv и validation_report.txt."""
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(PROCESSED_DIR / "clean.csv", index=False, encoding="utf-8")
    pd.DataFrame(journal).to_csv(
        PROCESSED_DIR / "cleaning_journal.csv", index=False, encoding="utf-8"
    )
    report = [
        "Валидация очищенного набора пройдена успешно",
        f"Строк: {len(df)}",
        f"Столбцов: {df.shape[1]}",
        f"Города: {', '.join(sorted(df['city'].unique()))}",
        f"Период: {df['time'].min().date()} .. {df['time'].max().date()}",
        f"Строк на 2025-12-24: {int(df['is_target_date'].sum())}",
    ]
    (PROCESSED_DIR / "validation_report.txt").write_text("\n".join(report) + "\n", encoding="utf-8")


def main() -> None:
    raw_path = find_latest_raw()
    print(f"Входной файл: {raw_path}")
    raw_df = load_raw(raw_path)
    journal: list = []

    clean_df = (
        raw_df
        .pipe(normalize_types)
        .pipe(check_duplicates_and_missing, journal=journal)
        .pipe(apply_domain_rules, journal=journal)
        .pipe(add_derived_features)
    )

    validate_clean(clean_df)
    save_processed(clean_df, journal)
    print(f"Готово: {PROCESSED_DIR / 'clean.csv'} ({len(clean_df)} строк)")
    print(f"Журнал: {PROCESSED_DIR / 'cleaning_journal.csv'}")


if __name__ == "__main__":
    main()
