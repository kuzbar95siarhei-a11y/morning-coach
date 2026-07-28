import logging
import re
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.formatters import (
    format_duration,
    format_number,
    format_signed,
    format_weight,
    parse_timestamp,
)
from bot.validators import ValidationError, parse_run_time
from google_sheets import (
    GoogleSheetsError,
    append_notification_log,
    count_sent_notifications,
    has_run_report,
    has_weight_entry,
    has_workout_report,
    read_active_programs,
    read_recent_exercise_results,
    read_recent_runs,
    read_recent_workouts,
    read_settings,
    read_weight_history,
    was_notification_sent,
    was_notification_sent_recent,
)
from training_catalog import load_today_program


logger = logging.getLogger(__name__)


def _timezone(settings: dict[str, str]) -> ZoneInfo:
    try:
        return ZoneInfo(settings.get("timezone", "Europe/Minsk"))
    except ZoneInfoNotFoundError:
        return ZoneInfo("Europe/Minsk")


def _chat_id(settings: dict[str, str]) -> int | None:
    try:
        return int(settings.get("telegram_chat_id", ""))
    except ValueError:
        return None


def _enabled(settings: dict[str, str]) -> bool:
    return settings.get("notifications_enabled", "true").lower() == "true"


def build_morning_message(
    user_name: str,
    program: dict[str, Any] | None,
    exercises: list[dict[str, Any]],
) -> str:
    lines = [f"Доброе утро, {user_name}! ☀️", ""]
    if program is None:
        lines.append("На сегодня активная программа не найдена.")
        return "\n".join(lines)
    lines.append(f"Сегодня: {program.get('Название', 'Тренировка')}")
    program_type = str(program.get("Тип", ""))
    if program_type == "Силовая" and exercises:
        lines.append("")
        for index, exercise in enumerate(exercises, start=1):
            sets = exercise.get("Подходы") or "—"
            lines.append(f"{index}. {exercise.get('Название')} — {sets} подходов")
        lines.extend(["", "Не забудьте записать вес и результаты тренировки."])
    elif program_type == "Бег":
        lines.extend(["", str(program.get("Описание", ""))])
        lines.append("\nПосле пробежки сохраните результат.")
    elif program_type in {"Отдых", "Восстановление"}:
        lines.extend(["", str(program.get("Описание", "Спокойного восстановления."))])
    else:
        lines.extend(["", str(program.get("Описание", ""))])
    return "\n".join(lines)


def morning_keyboard(
    program_type: str,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if program_type == "Силовая":
        rows.append(
            [InlineKeyboardButton(text="⚖️ Записать вес", callback_data="notify:weight")]
        )
        rows.append(
            [InlineKeyboardButton(text="✅ Начать отчёт", callback_data="notify:workout")]
        )
        rows.append(
            [InlineKeyboardButton(text="🏋️ Открыть тренировку", callback_data="notify:open")]
        )
        rows.append(
            [InlineKeyboardButton(text="⏭ Пропустить сегодня", callback_data="notify:skip")]
        )
    elif program_type == "Бег":
        rows.append(
            [InlineKeyboardButton(text="🏃 Записать пробежку", callback_data="notify:run")]
        )
        rows.append(
            [InlineKeyboardButton(text="⏭ Пропустить сегодня", callback_data="notify:skip")]
        )
    else:
        rows.append(
            [InlineKeyboardButton(text="🏋️ Открыть тренировку", callback_data="notify:open")]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


EVENING_KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text="✅ Заполнить отчёт", callback_data="notify:workout")],
        [InlineKeyboardButton(text="⏭ Тренировку пропустил", callback_data="notify:skip")],
        [InlineKeyboardButton(text="⏰ Напомнить через час", callback_data="notify:delay")],
    ]
)


async def _send_and_log(
    bot: Bot,
    chat_id: int,
    text: str,
    notification_type: str,
    event_date: str,
    *,
    reply_markup: InlineKeyboardMarkup | None = None,
    record: bool = True,
    log_comment: str = "",
) -> bool:
    try:
        await bot.send_message(
            chat_id,
            text,
            reply_markup=reply_markup,
            parse_mode=None,
        )
    except Exception as error:
        logger.exception("Ошибка отправки уведомления типа %s", notification_type)
        if record:
            try:
                append_notification_log(
                    notification_type,
                    event_date,
                    "Ошибка",
                    chat_id,
                    type(error).__name__,
                )
            except GoogleSheetsError:
                logger.exception("Не удалось записать ошибку уведомления")
        return False
    if record:
        try:
            append_notification_log(
                notification_type,
                event_date,
                "Отправлено",
                chat_id,
                log_comment,
            )
        except GoogleSheetsError:
            logger.exception("Не удалось записать успешное уведомление")
    return True


async def send_morning_notification(
    bot: Bot,
    *,
    chat_id_override: int | None = None,
    record: bool = True,
    force: bool = False,
) -> bool:
    try:
        settings = read_settings()
        chat_id = chat_id_override or _chat_id(settings)
        if chat_id is None or (not force and not _enabled(settings)):
            return False
        now = datetime.now(_timezone(settings))
        event_date = now.date().isoformat()
        if record and was_notification_sent("morning", event_date):
            return False
        program, exercises, fallback_used = load_today_program(now)
        if fallback_used:
            logger.warning("Утреннее сообщение использует fallback-план")
        program_type = str(program.get("Тип", "")) if program else ""
        text = build_morning_message(
            settings.get("user_name", "Пользователь"),
            program,
            exercises,
        )
        return await _send_and_log(
            bot,
            chat_id,
            text,
            "morning",
            event_date,
            reply_markup=morning_keyboard(program_type),
            record=record,
            log_comment=("weight_button" if program_type == "Силовая" else ""),
        )
    except GoogleSheetsError:
        logger.exception("Не удалось подготовить утреннее сообщение")
        return False


def evening_preview(now: datetime | None = None) -> tuple[str | None, bool]:
    settings = read_settings()
    current = now or datetime.now(_timezone(settings))
    program, _, fallback_used = load_today_program(current)
    if program is None or program.get("Тип") in {"Отдых", "Восстановление"}:
        return None, fallback_used
    if has_workout_report(current) or has_run_report(current):
        return None, fallback_used
    return "Как прошла сегодняшняя тренировка?", fallback_used


async def send_evening_notification(
    bot: Bot,
    *,
    chat_id_override: int | None = None,
    record: bool = True,
    force: bool = False,
    notification_type: str = "evening",
) -> bool:
    try:
        settings = read_settings()
        chat_id = chat_id_override or _chat_id(settings)
        if chat_id is None or (not force and not _enabled(settings)):
            return False
        now = datetime.now(_timezone(settings))
        event_date = now.date().isoformat()
        if record:
            if notification_type == "delayed_evening":
                if count_sent_notifications(notification_type, event_date) >= 2:
                    return False
            elif was_notification_sent(notification_type, event_date):
                return False
        text, fallback_used = evening_preview(now)
        if fallback_used:
            logger.warning("Вечернее сообщение использует fallback-план")
        if text is None:
            return False
        return await _send_and_log(
            bot,
            chat_id,
            text,
            notification_type,
            event_date,
            reply_markup=EVENING_KEYBOARD,
            record=record,
        )
    except GoogleSheetsError:
        logger.exception("Не удалось подготовить вечернее сообщение")
        return False


async def send_weight_reminder(bot: Bot) -> bool:
    try:
        settings = read_settings()
        chat_id = _chat_id(settings)
        if chat_id is None or not _enabled(settings):
            return False
        now = datetime.now(_timezone(settings))
        weight_days = {
            day.strip()
            for day in settings.get("weight_days", "").split(",")
            if day.strip()
        }
        if now.strftime("%A").lower() not in weight_days:
            return False
        event_date = now.date().isoformat()
        if (
            has_weight_entry(now)
            or was_notification_sent("weight", event_date)
            or was_notification_sent_recent(
                "morning",
                event_date,
                10,
                "weight_button",
            )
        ):
            return False
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="⚖️ Записать вес", callback_data="notify:weight")]
            ]
        )
        return await _send_and_log(
            bot,
            chat_id,
            "⚖️ Запишите утренний вес.",
            "weight",
            event_date,
            reply_markup=keyboard,
        )
    except GoogleSheetsError:
        logger.exception("Не удалось подготовить напоминание о весе")
        return False


def _float(value: Any) -> float | None:
    try:
        return float(str(value).replace(",", "."))
    except ValueError:
        return None


def build_weekly_report(
    programs: list[dict[str, Any]],
    weights: list[dict[str, Any]],
    workouts: list[dict[str, Any]],
    runs: list[dict[str, Any]],
    exercise_results: list[dict[str, Any]],
) -> str:
    def workout_status(item: dict[str, Any]) -> str:
        status = str(item.get("Статус", "")).strip()
        if status:
            return status
        return {
            "да": "Выполнено",
            "частично": "Частично",
            "нет": "Пропущено",
        }.get(str(item.get("Выполнено", "")).strip().lower(), "Запланировано")

    planned = sum(
        str(program.get("Тип", "")) not in {"Отдых", "Восстановление"}
        and bool(str(program.get("День недели", "")).strip())
        for program in programs
    )
    completed = sum(workout_status(item) == "Выполнено" for item in workouts)
    partial = sum(workout_status(item) == "Частично" for item in workouts)
    skipped = sum(workout_status(item) == "Пропущено" for item in workouts)
    missing = max(0, planned - completed - partial - skipped)
    completion = (
        min(100, round((completed + partial * 0.5) / planned * 100))
        if planned
        else 0
    )

    lines = ["📊 Итоги недели", "", "⚖️ Вес"]
    valid_weights = [
        (parse_timestamp(item.get("Дата")), _float(item.get("Вес")))
        for item in weights
    ]
    valid_weights = [
        (date, value)
        for date, value in valid_weights
        if date is not None and value is not None and 35 <= value <= 200
    ]
    week_cutoff = datetime.now(valid_weights[-1][0].tzinfo) - timedelta(days=7) if valid_weights else None
    week_weights = [
        item for item in valid_weights if week_cutoff is not None and item[0] >= week_cutoff
    ]
    if week_weights:
        lines.append(f"- первый замер: {format_weight(week_weights[0][1])} кг")
        lines.append(f"- последний замер: {format_weight(week_weights[-1][1])} кг")
        lines.append(
            f"- изменение: {format_signed(week_weights[-1][1] - week_weights[0][1])} кг"
        )
        cutoff_30 = datetime.now(week_weights[-1][0].tzinfo) - timedelta(days=30)
        older = [item for item in valid_weights if item[0] <= cutoff_30]
        if older:
            lines.append(
                f"- за 30 дней: {format_signed(week_weights[-1][1] - older[-1][1])} кг"
            )
    else:
        lines.append("- данных нет")

    lines.extend(
        [
            "",
            "✅ Тренировки",
            f"- запланировано: {planned}",
            f"- выполнено: {completed}",
            f"- частично: {partial}",
            f"- пропущено: {skipped}",
            f"- без отчёта: {missing}",
            f"- выполнение: {completion}%",
            "",
            "🏃 Бег",
        ]
    )
    distances = [value for item in runs if (value := _float(item.get("Дистанция"))) is not None]
    durations = []
    for item in runs:
        try:
            durations.append(parse_run_time(str(item.get("Время", ""))))
        except ValidationError:
            continue
    lines.append(f"- пробежек: {len(runs)}")
    lines.append(f"- дистанция: {format_number(sum(distances))} км")
    lines.append(f"- общее время: {format_duration(sum(durations)) if durations else '—'}")
    if distances:
        lines.append(f"- самая длинная: {format_number(max(distances))} км")
    if distances and durations and sum(distances) > 0:
        pace_seconds = round(sum(durations) / sum(distances))
        lines.append(
            f"- средний темп: {pace_seconds // 60}:{pace_seconds % 60:02d} мин/км"
        )

    strength_sessions = {
        (item.get("Дата"), item.get("Тренировка"))
        for item in exercise_results
    }
    lines.extend(["", "💪 Силовые", f"- тренировок: {len(strength_sessions)}"])
    by_exercise: dict[str, list[str]] = {}
    for item in exercise_results:
        name = str(item.get("Упражнение", "")).strip()
        result = str(item.get("Результат", "")).strip()
        if name and result:
            by_exercise.setdefault(name, []).append(result)
    for name, results in list(by_exercise.items())[:3]:
        latest_values = results[-2:]
        latest = " → ".join(latest_values)
        if len(latest_values) == 2 and all(
            re.fullmatch(r"\d+(?:[.,]\d+)?", value)
            for value in latest_values
        ):
            first, second = (
                float(value.replace(",", "."))
                for value in latest_values
            )
            latest += f" ({format_signed(second - first)})"
        lines.append(f"- {name}: {latest}")

    skipped_records = [
        item for item in workouts if workout_status(item) == "Пропущено"
    ]
    if skipped_records:
        lines.extend(["", "❌ Пропущенные тренировки:"])
        for item in skipped_records:
            lines.append(
                f"• {item.get('День недели', 'День')} — {item.get('Тип', 'Тренировка')}"
            )
            lines.append(
                f"  Причина: {item.get('Причина пропуска') or 'не указана'}"
            )

    lines.append("")
    if completion >= 80:
        lines.append("Отличная стабильность.")
    elif completion >= 60:
        lines.append("Хорошая неделя, но есть резерв.")
    else:
        lines.append("Стоит упростить план или уделить больше времени восстановлению.")
    if len(week_weights) >= 2 and week_weights[-1][1] - week_weights[0][1] > 1:
        lines.append("Вес растёт заметно — обратите внимание на динамику.")
    if valid_weights:
        cutoff_21 = datetime.now(valid_weights[-1][0].tzinfo) - timedelta(days=21)
        older_21 = [item for item in valid_weights if item[0] <= cutoff_21]
        if older_21 and abs(valid_weights[-1][1] - older_21[-1][1]) < 0.1:
            lines.append("Вес практически не меняется несколько недель.")
    reasons = " ".join(
        str(item.get("Причина пропуска", "")).lower()
        for item in skipped_records
    )
    if "плохо себя чувствую" in reasons or "не восстановился" in reasons:
        lines.append("Пропуск связан с самочувствием или восстановлением.")
    if "не хватило времени" in reasons:
        lines.append("На неделе отмечена нехватка времени.")
    if missing:
        lines.append("Есть запланированные дни без отчёта.")
    return "\n".join(lines)


def prepare_weekly_report() -> str:
    return build_weekly_report(
        read_active_programs(),
        read_weight_history(),
        read_recent_workouts(7),
        read_recent_runs(7),
        read_recent_exercise_results(7),
    )


async def send_weekly_notification(
    bot: Bot,
    *,
    chat_id_override: int | None = None,
    record: bool = True,
    force: bool = False,
) -> bool:
    try:
        settings = read_settings()
        chat_id = chat_id_override or _chat_id(settings)
        if chat_id is None or (not force and not _enabled(settings)):
            return False
        now = datetime.now(_timezone(settings))
        event_date = now.date().isoformat()
        if record and was_notification_sent("weekly", event_date):
            return False
        return await _send_and_log(
            bot,
            chat_id,
            prepare_weekly_report(),
            "weekly",
            event_date,
            record=record,
        )
    except GoogleSheetsError:
        logger.exception("Не удалось подготовить недельный отчёт")
        return False
