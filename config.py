import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


TIMEZONE = "Europe/Minsk"
PROJECT_ROOT = Path(__file__).resolve().parent
PLACEHOLDER = "ВСТАВЬТЕ"


@dataclass(frozen=True, slots=True)
class Config:
    bot_token: str
    google_sheet_id: str
    allowed_telegram_user_id: int
    port: int
    timezone: str = TIMEZONE


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value or PLACEHOLDER in value.upper():
        raise RuntimeError(f"Обязательная переменная {name} не задана.")
    return value


def has_local_credentials() -> bool:
    credentials_value = os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
    credentials_path = Path(credentials_value)
    if not credentials_path.is_absolute():
        credentials_path = PROJECT_ROOT / credentials_path
    return credentials_path.is_file()


def validate_google_credentials_source() -> None:
    if os.getenv("GOOGLE_CREDENTIALS_JSON", "").strip():
        return
    if has_local_credentials() and not os.getenv("KOYEB_APP_NAME"):
        return
    if os.getenv("KOYEB_APP_NAME"):
        raise RuntimeError(
            "В Koyeb обязательная переменная GOOGLE_CREDENTIALS_JSON не задана."
        )
    raise RuntimeError(
        "Не задан GOOGLE_CREDENTIALS_JSON и не найден локальный credentials.json."
    )


def load_config() -> Config:
    load_dotenv(PROJECT_ROOT / ".env")
    bot_token = _required("BOT_TOKEN")
    google_sheet_id = _required("GOOGLE_SHEET_ID")
    allowed_value = _required("ALLOWED_TELEGRAM_USER_ID")
    try:
        allowed_user_id = int(allowed_value)
    except ValueError as error:
        raise RuntimeError(
            "ALLOWED_TELEGRAM_USER_ID должен быть целым числом."
        ) from error
    if allowed_user_id <= 0:
        raise RuntimeError("ALLOWED_TELEGRAM_USER_ID должен быть положительным.")
    validate_google_credentials_source()
    from health_server import get_port

    return Config(
        bot_token=bot_token,
        google_sheet_id=google_sheet_id,
        allowed_telegram_user_id=allowed_user_id,
        port=get_port(),
    )
