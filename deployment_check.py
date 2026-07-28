import asyncio
import sys

from aiohttp import ClientSession, ClientTimeout

from config import load_config
from google_sheets import GoogleSheetsError, create_google_client


async def check_telegram(bot_token: str) -> None:
    url = f"https://api.telegram.org/bot{bot_token}/getMe"
    timeout = ClientTimeout(total=15)
    async with ClientSession(timeout=timeout) as session:
        async with session.get(url) as response:
            payload = await response.json()
            if response.status != 200 or not payload.get("ok"):
                raise RuntimeError(
                    "Telegram отклонил BOT_TOKEN. Проверьте переменную."
                )


async def check_google_sheets(sheet_id: str) -> None:
    def read_metadata() -> None:
        client = create_google_client()
        spreadsheet = client.open_by_key(sheet_id)
        spreadsheet.fetch_sheet_metadata()

    try:
        await asyncio.to_thread(read_metadata)
    except GoogleSheetsError:
        raise
    except Exception as error:
        raise RuntimeError(
            "Нет доступа к Google Sheets. Проверьте ID, ключ и общий доступ."
        ) from error


async def main() -> int:
    try:
        config = load_config()
        print("Конфигурация: OK")
        await check_telegram(config.bot_token)
        print("Telegram: OK")
        await check_google_sheets(config.google_sheet_id)
        print("Google Sheets: OK")
        print("Проект готов к запуску")
        return 0
    except Exception as error:
        print(f"Проверка не пройдена: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
