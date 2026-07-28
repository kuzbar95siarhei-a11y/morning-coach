import os
import re
import threading
import json
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import urlparse
from uuid import uuid4
from zoneinfo import ZoneInfo

import gspread
from gspread.utils import ValueRenderOption
from dotenv import load_dotenv

from sheet_structure import ensure_sheet_structure
from bot.validators import ValidationError, normalize_weight_value


PROJECT_ROOT = Path(__file__).resolve().parent
TIMEZONE = ZoneInfo("Europe/Minsk")
_spreadsheet: gspread.Spreadsheet | None = None
_lock = threading.Lock()
T = TypeVar("T")


class GoogleSheetsError(RuntimeError):
    """Безопасная для показа пользователю ошибка Google Sheets."""


def parse_credentials_json(value: str) -> dict[str, Any]:
    try:
        credentials_info = json.loads(value)
    except json.JSONDecodeError as error:
        raise GoogleSheetsError(
            "GOOGLE_CREDENTIALS_JSON содержит некорректный JSON."
        ) from error
    if not isinstance(credentials_info, dict):
        raise GoogleSheetsError(
            "GOOGLE_CREDENTIALS_JSON должен содержать JSON-объект."
        )
    private_key = credentials_info.get("private_key")
    if isinstance(private_key, str):
        credentials_info["private_key"] = private_key.replace("\\n", "\n")
    return credentials_info


def create_google_client() -> gspread.Client:
    credentials_json = os.getenv("GOOGLE_CREDENTIALS_JSON", "").strip()
    if credentials_json:
        return gspread.service_account_from_dict(
            parse_credentials_json(credentials_json)
        )
    credentials_value = os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
    credentials_path = Path(credentials_value)
    if not credentials_path.is_absolute():
        credentials_path = PROJECT_ROOT / credentials_path
    if not credentials_path.is_file():
        raise GoogleSheetsError(
            "Не найден credentials.json и не задан GOOGLE_CREDENTIALS_JSON."
        )
    return gspread.service_account(filename=str(credentials_path))


def _get_sheet_id(value: str) -> str:
    value = value.strip()
    if "/spreadsheets/d/" in value:
        parts = urlparse(value).path.split("/")
        try:
            return parts[parts.index("d") + 1]
        except (ValueError, IndexError) as error:
            raise GoogleSheetsError("Некорректная ссылка на Google-таблицу.") from error
    return value


def init_google() -> gspread.Spreadsheet:
    global _spreadsheet

    if _spreadsheet is not None:
        return _spreadsheet

    with _lock:
        if _spreadsheet is not None:
            return _spreadsheet

        load_dotenv(PROJECT_ROOT / ".env")
        sheet_value = os.getenv("GOOGLE_SHEET_ID", "").strip()
        if not sheet_value or "ВСТАВЬТЕ" in sheet_value.upper():
            raise GoogleSheetsError(
                "Не задан GOOGLE_SHEET_ID. Запустите setup_google.py."
            )

        try:
            client = create_google_client()
            spreadsheet = client.open_by_key(_get_sheet_id(sheet_value))
            ensure_sheet_structure(spreadsheet)
        except GoogleSheetsError:
            raise
        except Exception as error:
            raise GoogleSheetsError(
                "Не удалось подключиться к Google Sheets. Проверьте настройки "
                "и доступ Service Account к таблице."
            ) from error

        _spreadsheet = spreadsheet
        return spreadsheet


def _worksheet(title: str) -> gspread.Worksheet:
    try:
        return init_google().worksheet(title)
    except GoogleSheetsError:
        raise
    except Exception as error:
        raise GoogleSheetsError(f"Не удалось открыть лист «{title}».") from error


def _sheet_call(title: str, operation: Callable[[gspread.Worksheet], T]) -> T:
    try:
        return operation(_worksheet(title))
    except GoogleSheetsError:
        raise
    except Exception as error:
        raise GoogleSheetsError(
            f"Операция с листом «{title}» завершилась ошибкой."
        ) from error


def append_workout(
    date: str,
    day_of_week: str,
    workout_type: str,
    completed: str,
    wellbeing: int | str,
    comment: str,
    status: str | None = None,
    skip_reason: str = "",
    source: str = "Отчёт",
) -> None:
    if status is None:
        status = {
            "да": "Выполнено",
            "частично": "Частично",
            "нет": "Пропущено",
        }.get(str(completed).strip().lower(), "Запланировано")
    row = [
        date,
        day_of_week,
        workout_type,
        status,
        completed,
        wellbeing,
        comment,
        skip_reason,
        source,
    ]
    _sheet_call(
        "Тренировки",
        lambda worksheet: worksheet.append_row(
            row,
            value_input_option="USER_ENTERED",
        ),
    )


def append_strength(
    date: str,
    workout_type: str,
    results: list[tuple[str, str]],
) -> None:
    row: list[Any] = [date, workout_type]
    for exercise, result in results[:7]:
        row.extend((exercise, result))
    while len(row) < 16:
        row.extend(("", ""))
    _sheet_call(
        "Силовые",
        lambda worksheet: worksheet.append_row(
            row,
            value_input_option="USER_ENTERED",
        ),
    )


def append_run(
    date: str,
    run_type: str,
    distance: float,
    duration: str,
    pace: str,
    heart_rate: int | str,
    wellbeing: int,
    comment: str,
) -> None:
    row = [
        date,
        run_type,
        distance,
        duration,
        pace,
        heart_rate,
        wellbeing,
        comment,
    ]
    _sheet_call(
        "Бег",
        lambda worksheet: worksheet.append_row(
            row,
            value_input_option="USER_ENTERED",
        ),
    )


def append_weight(date: str, weight: float) -> None:
    _sheet_call(
        "Вес",
        lambda worksheet: worksheet.append_row(
            [date, weight],
            value_input_option="RAW",
        ),
    )


def _read_records(
    title: str,
    *,
    unformatted: bool = False,
) -> list[dict[str, Any]]:
    if unformatted:
        return _sheet_call(
            title,
            lambda worksheet: worksheet.get_all_records(
                value_render_option=ValueRenderOption.unformatted
            ),
        )
    return _sheet_call(title, lambda worksheet: worksheet.get_all_records())


def _parse_date(value: Any) -> datetime | None:
    text = str(value).strip()
    for pattern in ("%d.%m.%Y %H:%M", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, pattern).replace(tzinfo=TIMEZONE)
        except ValueError:
            continue
    return None


def _recent(records: list[dict[str, Any]], days: int) -> list[dict[str, Any]]:
    cutoff = datetime.now(TIMEZONE) - timedelta(days=days)
    return [
        record
        for record in records
        if (date := _parse_date(record.get("Дата"))) is not None and date >= cutoff
    ]


def read_weight_history() -> list[dict[str, Any]]:
    return _read_records("Вес", unformatted=True)


def read_recent_workouts(days: int = 7) -> list[dict[str, Any]]:
    return _recent(_read_records("Тренировки"), days)


def read_recent_runs(days: int = 7) -> list[dict[str, Any]]:
    return _recent(_read_records("Бег"), days)


def read_last_strength() -> dict[str, Any] | None:
    records = _read_records("Результаты упражнений")
    return records[-1] if records else None


def read_last_weight() -> dict[str, Any] | None:
    records = read_weight_history()
    return records[-1] if records else None


def read_last_workout() -> dict[str, Any] | None:
    records = _read_records("Тренировки")
    return records[-1] if records else None


def repair_legacy_weight_values() -> int:
    def operation(worksheet: gspread.Worksheet) -> int:
        updates: list[dict[str, Any]] = []
        records = worksheet.get_all_records(
            value_render_option=ValueRenderOption.unformatted
        )
        for row_number, record in enumerate(records, start=2):
            raw_value = record.get("Вес")
            try:
                numeric = float(str(raw_value).strip().replace(",", "."))
                normalized = normalize_weight_value(raw_value)
            except (ValueError, ValidationError):
                continue
            if numeric > 200 and numeric.is_integer() and normalized != numeric:
                updates.append(
                    {"range": f"B{row_number}", "values": [[normalized]]}
                )
        if updates:
            worksheet.batch_update(updates, value_input_option="RAW")
        return len(updates)

    return _sheet_call("Вес", operation)


def _is_active(value: Any) -> bool:
    return str(value).strip().lower() in {"да", "true", "1", "yes"}


def _as_order(value: Any) -> int:
    try:
        return int(float(str(value).replace(",", ".")))
    except ValueError:
        return 9999


def read_active_programs() -> list[dict[str, Any]]:
    records = [record for record in _read_records("Программы") if _is_active(record.get("Активна"))]
    return sorted(records, key=lambda record: _as_order(record.get("Порядок")))


def read_all_programs() -> list[dict[str, Any]]:
    return sorted(
        _read_records("Программы"),
        key=lambda record: _as_order(record.get("Порядок")),
    )


def read_program(program_id: str) -> dict[str, Any] | None:
    return next(
        (
            record
            for record in _read_records("Программы")
            if str(record.get("ID", "")).strip() == program_id
        ),
        None,
    )


def read_active_exercises(program_id: str) -> list[dict[str, Any]]:
    records = [
        record
        for record in _read_records("Упражнения")
        if str(record.get("Программа ID", "")).strip() == program_id
        and _is_active(record.get("Активно"))
    ]
    return sorted(records, key=lambda record: _as_order(record.get("Порядок")))


def read_all_exercises(program_id: str) -> list[dict[str, Any]]:
    records = [
        record
        for record in _read_records("Упражнения")
        if str(record.get("Программа ID", "")).strip() == program_id
    ]
    return sorted(records, key=lambda record: _as_order(record.get("Порядок")))


def append_exercise(
    program_id: str,
    name: str,
    sets: str,
    repetitions: str,
    rest: str,
    description: str,
) -> str:
    existing = read_all_exercises(program_id)
    order = max((_as_order(item.get("Порядок")) for item in existing), default=0) + 1
    exercise_id = f"exercise_{uuid4().hex[:12]}"
    row = [
        exercise_id,
        program_id,
        name,
        order,
        sets,
        repetitions,
        rest,
        description,
        "Да",
    ]
    _sheet_call(
        "Упражнения",
        lambda worksheet: worksheet.append_row(row, value_input_option="RAW"),
    )
    return exercise_id


def _find_row(
    worksheet: gspread.Worksheet,
    identifier: str,
) -> tuple[int, dict[str, Any]]:
    records = worksheet.get_all_records()
    for row_number, record in enumerate(records, start=2):
        if str(record.get("ID", "")).strip() == identifier:
            return row_number, record
    raise GoogleSheetsError("Запись не найдена или уже недоступна.")


def update_exercise(exercise_id: str, updates: dict[str, Any]) -> None:
    allowed_columns = {
        "Название": 3,
        "Порядок": 4,
        "Подходы": 5,
        "Повторения": 6,
        "Отдых": 7,
        "Описание": 8,
        "Активно": 9,
    }
    invalid = set(updates) - set(allowed_columns)
    if invalid:
        raise GoogleSheetsError("Попытка изменить недоступное поле упражнения.")

    def operation(worksheet: gspread.Worksheet) -> None:
        row_number, record = _find_row(worksheet, exercise_id)
        requests = [
            {
                "range": gspread.utils.rowcol_to_a1(row_number, allowed_columns[field]),
                "values": [[value]],
            }
            for field, value in updates.items()
        ]
        if "Порядок" in updates:
            new_order = _as_order(updates["Порядок"])
            old_order = _as_order(record.get("Порядок"))
            program_id = str(record.get("Программа ID", "")).strip()
            neighbor = next(
                (
                    (index, item)
                    for index, item in enumerate(worksheet.get_all_records(), start=2)
                    if index != row_number
                    and str(item.get("Программа ID", "")).strip() == program_id
                    and _is_active(item.get("Активно"))
                    and _as_order(item.get("Порядок")) == new_order
                ),
                None,
            )
            if neighbor is not None:
                requests.append(
                    {
                        "range": f"D{neighbor[0]}",
                        "values": [[old_order]],
                    }
                )
        if requests:
            worksheet.batch_update(requests, value_input_option="RAW")

    _sheet_call("Упражнения", operation)


def deactivate_exercise(exercise_id: str) -> None:
    update_exercise(exercise_id, {"Активно": "Нет"})


def move_exercise(exercise_id: str, direction: int) -> None:
    if direction not in {-1, 1}:
        raise GoogleSheetsError("Некорректное направление перемещения.")

    def operation(worksheet: gspread.Worksheet) -> None:
        row_number, record = _find_row(worksheet, exercise_id)
        program_id = str(record.get("Программа ID", "")).strip()
        active = [
            (index, item)
            for index, item in enumerate(worksheet.get_all_records(), start=2)
            if str(item.get("Программа ID", "")).strip() == program_id
            and _is_active(item.get("Активно"))
        ]
        active.sort(key=lambda item: _as_order(item[1].get("Порядок")))
        position = next(
            index
            for index, item in enumerate(active)
            if str(item[1].get("ID", "")).strip() == exercise_id
        )
        target_position = position + direction
        if not 0 <= target_position < len(active):
            raise GoogleSheetsError("Упражнение уже находится на границе списка.")
        target_row, target = active[target_position]
        current_order = _as_order(record.get("Порядок"))
        target_order = _as_order(target.get("Порядок"))
        worksheet.batch_update(
            [
                {"range": f"D{row_number}", "values": [[target_order]]},
                {"range": f"D{target_row}", "values": [[current_order]]},
            ],
            value_input_option="RAW",
        )

    _sheet_call("Упражнения", operation)


def update_program(program_id: str, updates: dict[str, Any]) -> None:
    allowed_columns = {
        "Название": 2,
        "День недели": 3,
        "Активна": 6,
        "Описание": 7,
    }
    invalid = set(updates) - set(allowed_columns)
    if invalid:
        raise GoogleSheetsError("Попытка изменить недоступное поле программы.")

    def operation(worksheet: gspread.Worksheet) -> None:
        row_number, record = _find_row(worksheet, program_id)
        if updates.get("Активна") == "Нет" and _is_active(record.get("Активна")):
            active_count = sum(
                _is_active(item.get("Активна"))
                for item in worksheet.get_all_records()
            )
            if active_count <= 1:
                raise GoogleSheetsError("Нельзя отключить последнюю активную программу.")
        requests = [
            {
                "range": gspread.utils.rowcol_to_a1(row_number, allowed_columns[field]),
                "values": [[value]],
            }
            for field, value in updates.items()
        ]
        if requests:
            worksheet.batch_update(requests, value_input_option="RAW")

    _sheet_call("Программы", operation)


def append_exercise_results(
    date: str,
    program_id: str,
    program_name: str,
    results: list[dict[str, Any]],
) -> None:
    rows = [
        [
            date,
            program_id,
            program_name,
            result["id"],
            result["name"],
            result["order"],
            result["result"],
        ]
        for result in results
    ]
    if not rows:
        return
    _sheet_call(
        "Результаты упражнений",
        lambda worksheet: worksheet.append_rows(rows, value_input_option="RAW"),
    )


def read_settings() -> dict[str, str]:
    return {
        str(record.get("Ключ", "")).strip(): str(record.get("Значение", "")).strip()
        for record in _read_records("Настройки")
        if str(record.get("Ключ", "")).strip()
    }


def update_setting(key: str, value: str, description: str = "") -> None:
    timestamp = datetime.now(TIMEZONE).strftime("%d.%m.%Y %H:%M")

    def operation(worksheet: gspread.Worksheet) -> None:
        records = worksheet.get_all_records()
        for row_number, record in enumerate(records, start=2):
            if str(record.get("Ключ", "")).strip() == key:
                requests = [
                    {"range": f"B{row_number}", "values": [[value]]},
                    {"range": f"D{row_number}", "values": [[timestamp]]},
                ]
                if description:
                    requests.append(
                        {"range": f"C{row_number}", "values": [[description]]}
                    )
                worksheet.batch_update(requests, value_input_option="RAW")
                return
        worksheet.append_row(
            [key, value, description, timestamp],
            value_input_option="RAW",
        )

    _sheet_call("Настройки", operation)


def ensure_telegram_chat_id(chat_id: int) -> bool:
    settings = read_settings()
    if settings.get("telegram_chat_id"):
        return False
    update_setting(
        "telegram_chat_id",
        str(chat_id),
        "Telegram chat ID владельца",
    )
    return True


def append_notification_log(
    notification_type: str,
    event_date: str,
    status: str,
    chat_id: int | str,
    comment: str = "",
) -> None:
    timestamp = datetime.now(TIMEZONE).strftime("%d.%m.%Y %H:%M")
    _sheet_call(
        "Журнал уведомлений",
        lambda worksheet: worksheet.append_row(
            [timestamp, notification_type, event_date, status, str(chat_id), comment],
            value_input_option="RAW",
        ),
    )


def read_notification_log() -> list[dict[str, Any]]:
    return _read_records("Журнал уведомлений")


def was_notification_sent(notification_type: str, event_date: str) -> bool:
    return any(
        str(record.get("Тип", "")).strip() == notification_type
        and str(record.get("Дата события", "")).strip() == event_date
        and str(record.get("Статус", "")).strip() == "Отправлено"
        for record in read_notification_log()
    )


def count_sent_notifications(notification_type: str, event_date: str) -> int:
    return sum(
        str(record.get("Тип", "")).strip() == notification_type
        and str(record.get("Дата события", "")).strip() == event_date
        and str(record.get("Статус", "")).strip() == "Отправлено"
        for record in read_notification_log()
    )


def was_notification_sent_recent(
    notification_type: str,
    event_date: str,
    minutes: int,
    comment_contains: str = "",
) -> bool:
    cutoff = datetime.now(TIMEZONE) - timedelta(minutes=minutes)
    for record in read_notification_log():
        if (
            str(record.get("Тип", "")).strip() == notification_type
            and str(record.get("Дата события", "")).strip() == event_date
            and str(record.get("Статус", "")).strip() == "Отправлено"
            and (
                not comment_contains
                or comment_contains
                in str(record.get("Комментарий", "")).strip()
            )
        ):
            timestamp = _parse_date(record.get("Дата и время"))
            if timestamp is not None and timestamp >= cutoff:
                return True
    return False


def has_workout_report(event_date: datetime) -> bool:
    target = event_date.date()
    return any(
        (parsed := _parse_date(record.get("Дата"))) is not None
        and parsed.date() == target
        and (
            str(record.get("Статус", "")).strip()
            in {"Выполнено", "Частично", "Пропущено"}
            or (
                not str(record.get("Статус", "")).strip()
                and str(record.get("Выполнено", "")).strip().lower()
                in {"да", "нет", "частично"}
            )
        )
        for record in _read_records("Тренировки")
    )


def has_run_report(event_date: datetime) -> bool:
    target = event_date.date()
    return any(
        (parsed := _parse_date(record.get("Дата"))) is not None
        and parsed.date() == target
        for record in _read_records("Бег")
    )


def has_weight_entry(event_date: datetime) -> bool:
    target = event_date.date()
    return any(
        (parsed := _parse_date(record.get("Дата"))) is not None
        and parsed.date() == target
        for record in _read_records("Вес")
    )


def read_recent_exercise_results(days: int = 7) -> list[dict[str, Any]]:
    return _recent(_read_records("Результаты упражнений"), days)


def update_skip_reason_for_date(target: datetime, reason: str) -> bool:
    prefix = target.strftime("%d.%m.%Y")

    def operation(worksheet: gspread.Worksheet) -> bool:
        matching_row: int | None = None
        for row_number, record in enumerate(worksheet.get_all_records(), start=2):
            status = str(record.get("Статус", "")).strip()
            legacy = str(record.get("Выполнено", "")).strip().lower()
            if (
                str(record.get("Дата", "")).strip().startswith(prefix)
                and (status == "Пропущено" or (not status and legacy == "нет"))
            ):
                matching_row = row_number
        if matching_row is None:
            return False
        worksheet.batch_update(
            [
                {"range": f"H{matching_row}", "values": [[reason]]},
                {"range": f"I{matching_row}", "values": [["Ручной пропуск"]]},
            ],
            value_input_option="RAW",
        )
        return True

    return _sheet_call("Тренировки", operation)


def test_google_sheets() -> None:
    worksheet = _worksheet("Тренировки")
    marker = f"Morning Coach test {uuid4()}"
    row_number: int | None = None

    try:
        response = worksheet.append_row(
            [
                "ТЕСТ",
                "ТЕСТ",
                "Проверка",
                "Выполнено",
                "Да",
                "10",
                marker,
                "",
                "Тест",
            ],
            value_input_option="RAW",
        )
        updated_range = str(response.get("updates", {}).get("updatedRange", ""))
        range_match = re.search(r"!A(\d+):", updated_range)
        if range_match:
            row_number = int(range_match.group(1))
        else:
            cell = worksheet.find(marker)
            if cell is None:
                raise GoogleSheetsError("Тестовая строка не найдена после записи.")
            row_number = cell.row
        row = worksheet.row_values(row_number)
        if len(row) < 7 or row[6] != marker:
            raise GoogleSheetsError("Тестовая строка прочитана некорректно.")
    except GoogleSheetsError:
        raise
    except Exception as error:
        raise GoogleSheetsError("Проверка чтения и записи завершилась ошибкой.") from error
    finally:
        if row_number is not None:
            try:
                worksheet.delete_rows(row_number)
            except Exception as error:
                raise GoogleSheetsError(
                    "Тестовая строка создана, но не удалось удалить её."
                ) from error
