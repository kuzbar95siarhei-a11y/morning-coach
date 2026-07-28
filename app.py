import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from bot.handlers import AllowedUserMiddleware, MenuNavigationMiddleware, router
from config import load_config
from health_server import HealthServer
from notification_scheduler import refresh_notification_schedule
from scheduler import start_scheduler, stop_scheduler


_polling_started = False


async def shutdown_application(
    dispatcher: Dispatcher,
    bot: Bot,
    health_server: HealthServer,
) -> None:
    running_lock = getattr(dispatcher, "_running_lock", None)
    if running_lock is not None and running_lock.locked():
        await dispatcher.stop_polling()
    stop_scheduler()
    await health_server.stop()
    await bot.session.close()


async def main() -> None:
    global _polling_started
    if _polling_started:
        raise RuntimeError("Polling уже запущен в этом процессе.")
    _polling_started = True
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    config = load_config()

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dispatcher = Dispatcher()
    router.message.outer_middleware(MenuNavigationMiddleware())
    router.message.outer_middleware(
        AllowedUserMiddleware(config.allowed_telegram_user_id)
    )
    router.callback_query.outer_middleware(
        AllowedUserMiddleware(config.allowed_telegram_user_id)
    )
    dispatcher.include_router(router)
    health_server = HealthServer(port=config.port)

    try:
        await health_server.start()
        logging.info("Health server started")
        start_scheduler()
        await refresh_notification_schedule(bot)
        logging.info("Scheduler started")
        await bot.delete_webhook(drop_pending_updates=True)
        logging.info("Polling started")
        await dispatcher.start_polling(bot, handle_signals=True)
    finally:
        await shutdown_application(dispatcher, bot, health_server)
        _polling_started = False
        logging.info("Morning Coach остановлен")


if __name__ == "__main__":
    asyncio.run(main())
