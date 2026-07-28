from apscheduler.schedulers.asyncio import AsyncIOScheduler
from zoneinfo import ZoneInfo


scheduler = AsyncIOScheduler(timezone=ZoneInfo("Europe/Minsk"))


def start_scheduler() -> AsyncIOScheduler:
    if not scheduler.running:
        scheduler.start()
    return scheduler


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
