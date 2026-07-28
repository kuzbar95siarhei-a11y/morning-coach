import asyncio
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiogram import Bot
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

from bot.validators import ValidationError, parse_clock_time
from google_sheets import (
    GoogleSheetsError,
    count_sent_notifications,
    read_settings,
)
from notification_service import (
    send_evening_notification,
    send_morning_notification,
    send_weekly_notification,
    send_weight_reminder,
)
from scheduler import scheduler


logger = logging.getLogger(__name__)

MORNING_JOB_ID = "morning_daily"
EVENING_JOB_ID = "evening_daily"
WEEKLY_JOB_ID = "weekly_report"
WEIGHT_JOB_ID = "weight_reminder"
STABLE_JOB_IDS = (MORNING_JOB_ID, EVENING_JOB_ID, WEEKLY_JOB_ID, WEIGHT_JOB_ID)


def _safe_timezone(value: str) -> ZoneInfo:
    try:
        return ZoneInfo(value)
    except ZoneInfoNotFoundError:
        return ZoneInfo("Europe/Minsk")


def _time_parts(value: str, fallback: str) -> tuple[int, int]:
    try:
        normalized = parse_clock_time(value)
    except ValidationError:
        normalized = fallback
    hour, minute = map(int, normalized.split(":"))
    return hour, minute


def build_schedule(bot: Bot, settings: dict[str, str]) -> None:
    for job_id in STABLE_JOB_IDS:
        if scheduler.get_job(job_id):
            scheduler.remove_job(job_id)

    if settings.get("notifications_enabled", "true").lower() != "true":
        logger.info("Автоматические уведомления выключены")
        return

    timezone = _safe_timezone(settings.get("timezone", "Europe/Minsk"))
    morning_hour, morning_minute = _time_parts(
        settings.get("morning_time", "08:00"),
        "08:00",
    )
    evening_hour, evening_minute = _time_parts(
        settings.get("evening_time", "20:30"),
        "20:30",
    )
    weekly_hour, weekly_minute = _time_parts(
        settings.get("weekly_report_time", "19:00"),
        "19:00",
    )
    weekly_day = settings.get("weekly_report_day", "sunday").lower()
    apscheduler_days = {
        "monday": "mon",
        "tuesday": "tue",
        "wednesday": "wed",
        "thursday": "thu",
        "friday": "fri",
        "saturday": "sat",
        "sunday": "sun",
    }

    scheduler.add_job(
        send_morning_notification,
        CronTrigger(hour=morning_hour, minute=morning_minute, timezone=timezone),
        id=MORNING_JOB_ID,
        args=[bot],
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        send_evening_notification,
        CronTrigger(hour=evening_hour, minute=evening_minute, timezone=timezone),
        id=EVENING_JOB_ID,
        args=[bot],
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        send_weekly_notification,
        CronTrigger(
            day_of_week=apscheduler_days.get(weekly_day, "sun"),
            hour=weekly_hour,
            minute=weekly_minute,
            timezone=timezone,
        ),
        id=WEEKLY_JOB_ID,
        args=[bot],
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        send_weight_reminder,
        CronTrigger(hour=8, minute=5, timezone=timezone),
        id=WEIGHT_JOB_ID,
        args=[bot],
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    logger.info("Расписание уведомлений создано: timezone=%s", timezone.key)


async def refresh_notification_schedule(bot: Bot) -> None:
    try:
        settings = await asyncio.to_thread(read_settings)
        build_schedule(bot, settings)
    except GoogleSheetsError:
        logger.exception("Не удалось загрузить настройки расписания")


async def schedule_delayed_evening(bot: Bot) -> bool:
    try:
        settings = await asyncio.to_thread(read_settings)
        timezone = _safe_timezone(settings.get("timezone", "Europe/Minsk"))
        now = datetime.now(timezone)
        event_date = now.date().isoformat()
        sent_count = await asyncio.to_thread(
            count_sent_notifications,
            "delayed_evening",
            event_date,
        )
        if sent_count >= 2:
            return False
        job_id = f"delayed_evening:{event_date}:{sent_count + 1}"
        scheduler.add_job(
            send_evening_notification,
            DateTrigger(run_date=now + timedelta(hours=1)),
            id=job_id,
            kwargs={
                "bot": bot,
                "notification_type": "delayed_evening",
            },
            replace_existing=True,
            max_instances=1,
        )
        return True
    except GoogleSheetsError:
        logger.exception("Не удалось создать отложенное напоминание")
        return False


def schedule_summary(settings: dict[str, str]) -> str:
    jobs = sorted(
        (
            f"{job.id}: {job.next_run_time.isoformat() if job.next_run_time else '—'}"
            for job in scheduler.get_jobs()
        )
    )
    return (
        "🔔 Расписание уведомлений\n\n"
        f"Включены: {settings.get('notifications_enabled', 'true')}\n"
        f"Часовой пояс: {settings.get('timezone', 'Europe/Minsk')}\n"
        f"Утро: {settings.get('morning_time', '08:00')}\n"
        f"Вечер: {settings.get('evening_time', '20:30')}\n"
        f"Недельный отчёт: {settings.get('weekly_report_day', 'sunday')} "
        f"{settings.get('weekly_report_time', '19:00')}\n"
        f"Дни веса: {settings.get('weight_days', '')}\n\n"
        "Ближайшие задачи:\n"
        + ("\n".join(jobs) if jobs else "нет активных задач")
    )
