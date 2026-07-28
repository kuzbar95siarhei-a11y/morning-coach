from datetime import datetime, timedelta
from html import escape
from typing import Any
from zoneinfo import ZoneInfo

from bot.validators import ValidationError, normalize_weight_value

TIMEZONE = ZoneInfo("Europe/Minsk")


def now_local() -> datetime:
    return datetime.now(TIMEZONE)


def format_timestamp(value: datetime | None = None) -> str:
    return (value or now_local()).strftime("%d.%m.%Y %H:%M")


def parse_timestamp(value: Any) -> datetime | None:
    text = str(value).strip()
    for pattern in ("%d.%m.%Y %H:%M", "%d.%m.%Y", "%Y-%m-%dT%H:%M:%S%z"):
        try:
            parsed = datetime.strptime(text, pattern)
            return parsed.replace(tzinfo=parsed.tzinfo or TIMEZONE)
        except ValueError:
            continue
    return None


def format_number(value: float, digits: int = 1) -> str:
    formatted = f"{value:.{digits}f}"
    return formatted.rstrip("0").rstrip(".")


def format_weight(value: object) -> str:
    weight = normalize_weight_value(value)
    return f"{weight:.2f}".rstrip("0").rstrip(".")


def format_signed(value: float) -> str:
    sign = "+" if value >= 0 else "−"
    return f"{sign}{abs(value):.1f}"


def format_duration(total_seconds: int) -> str:
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def format_pace(seconds_per_km: int) -> str:
    minutes, seconds = divmod(seconds_per_km, 60)
    return f"{minutes}:{seconds:02d}"


def _number(record: dict[str, Any], key: str) -> float | None:
    try:
        return float(str(record.get(key, "")).replace(",", "."))
    except ValueError:
        return None


def _safe(value: Any, fallback: str = "—") -> str:
    text = str(value).strip()
    return escape(text) if text else fallback


def format_progress(
    weights: list[dict[str, Any]],
    workouts: list[dict[str, Any]],
    runs: list[dict[str, Any]],
    last_strength: dict[str, Any] | None,
    planned_count: int | None = None,
) -> str:
    lines = ["📊 Ваш прогресс", ""]

    valid_weights = []
    for item in weights:
        date = parse_timestamp(item.get("Дата"))
        try:
            weight = normalize_weight_value(item.get("Вес"))
        except ValidationError:
            continue
        if date is not None:
            valid_weights.append((date, weight))
    if valid_weights:
        latest_date, latest_weight = valid_weights[-1]
        lines.append(f"⚖️ Вес: {format_weight(latest_weight)} кг")
        if len(valid_weights) >= 2:
            lines.append(
                "С прошлого замера: "
                f"{format_signed(latest_weight - valid_weights[-2][1])} кг"
            )
        cutoff = now_local() - timedelta(days=30)
        older = [item for item in valid_weights if item[0] <= cutoff]
        if older:
            lines.append(
                f"За 30 дней: {format_signed(latest_weight - older[-1][1])} кг"
            )
    else:
        lines.append("⚖️ Вес: данных пока нет")

    def status(item: dict[str, Any]) -> str:
        current = str(item.get("Статус", "")).strip()
        if current:
            return current
        return {
            "да": "Выполнено",
            "частично": "Частично",
            "нет": "Пропущено",
        }.get(str(item.get("Выполнено", "")).strip().lower(), "Запланировано")

    completed = sum(status(item) == "Выполнено" for item in workouts)
    partial = sum(status(item) == "Частично" for item in workouts)
    skipped = sum(status(item) == "Пропущено" for item in workouts)
    planned = planned_count if planned_count is not None else len(workouts)
    missing = max(0, planned - completed - partial - skipped)
    lines.extend(
        [
            "",
            "✅ Тренировки за неделю:",
            f"Выполнено: {completed}",
            f"Частично: {partial}",
            f"Пропущено: {skipped}",
            f"Без отчёта: {missing}",
            "",
        ]
    )

    run_distances = [
        value
        for item in runs
        if (value := _number(item, "Дистанция")) is not None
    ]
    lines.append(f"🏃 Бег за неделю: {format_number(sum(run_distances))} км")
    if runs:
        last_run = runs[-1]
        lines.append(
            "Последняя пробежка: "
            f"{_safe(last_run.get('Дистанция'))} км за "
            f"{_safe(last_run.get('Время'))}"
        )
        lines.append(f"Темп: {_safe(last_run.get('Темп'))} мин/км")
    else:
        lines.append("Последняя пробежка: данных пока нет")

    lines.append("")
    if last_strength:
        lines.append(
            "💪 Последняя силовая: "
            f"{_safe(last_strength.get('Тренировка'), 'без типа')}, "
            f"{_safe(last_strength.get('Дата'), 'дата не указана')}"
        )
    else:
        lines.append("💪 Последняя силовая: данных пока нет")

    return "\n".join(lines)
