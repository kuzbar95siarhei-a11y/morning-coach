from datetime import datetime
from typing import Any

from bot.formatters import format_timestamp
from google_sheets import (
    GoogleSheetsError,
    append_workout,
    has_run_report,
    read_recent_workouts,
)


STATUS_COMPLETED = "Выполнено"
STATUS_PARTIAL = "Частично"
STATUS_SKIPPED = "Пропущено"
STATUS_PLANNED = "Запланировано"


def normalize_workout_status(record: dict[str, Any]) -> str:
    status = str(record.get("Статус", "")).strip()
    if status in {
        STATUS_COMPLETED,
        STATUS_PARTIAL,
        STATUS_SKIPPED,
        STATUS_PLANNED,
    }:
        return status
    legacy = str(record.get("Выполнено", "")).strip().lower()
    return {
        "да": STATUS_COMPLETED,
        "частично": STATUS_PARTIAL,
        "нет": STATUS_SKIPPED,
    }.get(legacy, STATUS_PLANNED)


def is_exact_skip_confirmation(value: str) -> bool:
    return value == "skip:confirm"


def format_today_status(
    program: dict[str, Any],
    record: dict[str, Any] | None,
) -> str:
    status = normalize_workout_status(record) if record else "Без отчёта"
    text = (
        f"Сегодня: {program.get('Название', 'Тренировка')}\n"
        f"Статус: {status}"
    )
    if status == STATUS_SKIPPED and record is not None:
        text += f"\nПричина: {record.get('Причина пропуска') or 'не указана'}"
    return text


def records_for_date(
    records: list[dict[str, Any]],
    target: datetime,
) -> list[dict[str, Any]]:
    prefix = target.strftime("%d.%m.%Y")
    return [
        record
        for record in records
        if str(record.get("Дата", "")).strip().startswith(prefix)
    ]


def select_day_record(
    records: list[dict[str, Any]],
    target: datetime,
) -> dict[str, Any] | None:
    dated = records_for_date(records, target)
    priorities = {
        STATUS_COMPLETED: 4,
        STATUS_PARTIAL: 3,
        STATUS_SKIPPED: 2,
        STATUS_PLANNED: 1,
    }
    return max(
        dated,
        key=lambda item: priorities[normalize_workout_status(item)],
        default=None,
    )


def read_today_status(target: datetime) -> dict[str, Any] | None:
    return select_day_record(read_recent_workouts(2), target)


def save_skip(
    target: datetime,
    program: dict[str, Any],
    reason: str,
) -> str:
    if str(program.get("Тип", "")) == "Бег" and has_run_report(target):
        return "completed"
    existing = read_today_status(target)
    if existing is not None:
        status = normalize_workout_status(existing)
        if status in {STATUS_COMPLETED, STATUS_PARTIAL}:
            return "completed"
        if status == STATUS_SKIPPED:
            return "skipped"
    append_workout(
        format_timestamp(target),
        str(program.get("День недели", "")),
        str(program.get("Название", "Тренировка")),
        "Нет",
        "",
        "",
        status=STATUS_SKIPPED,
        skip_reason=reason,
        source="Ручной пропуск",
    )
    return "saved"
