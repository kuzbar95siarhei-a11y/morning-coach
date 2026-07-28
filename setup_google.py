from pathlib import Path

from dotenv import dotenv_values, set_key

from google_sheets import GoogleSheetsError, init_google, repair_legacy_weight_values
from sheet_structure import validate_sheet_structure


PROJECT_ROOT = Path(__file__).resolve().parent
ENV_PATH = PROJECT_ROOT / ".env"


def _ensure_sheet_id() -> None:
    current_value = str(dotenv_values(ENV_PATH).get("GOOGLE_SHEET_ID", "")).strip()
    if current_value and "ВСТАВЬТЕ" not in current_value.upper():
        return

    value = input("Вставьте ссылку или ID Google-таблицы: ").strip()
    if not value:
        raise GoogleSheetsError("Ссылка или ID Google-таблицы не указаны.")
    set_key(ENV_PATH, "GOOGLE_SHEET_ID", value)


def main() -> None:
    try:
        _ensure_sheet_id()
        spreadsheet = init_google()
        validate_sheet_structure(spreadsheet)
        repaired_weights = repair_legacy_weight_values()
    except (GoogleSheetsError, RuntimeError) as error:
        raise SystemExit(f"ОШИБКА: {error}") from error

    print("Google Sheets подключён. Листы и заголовки проверены.")
    if repaired_weights:
        print(f"Исправлено старых значений веса: {repaired_weights}.")


if __name__ == "__main__":
    main()
