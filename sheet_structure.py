from collections.abc import Mapping, Sequence

import gspread

from training_data import (
    DEFAULT_EXERCISES,
    DEFAULT_PROGRAMS,
    DEFAULT_SETTINGS,
    EXERCISE_HEADERS,
    EXERCISE_RESULT_HEADERS,
    PROGRAM_HEADERS,
    SETTINGS_HEADERS,
    NOTIFICATION_LOG_HEADERS,
)

SHEET_HEADERS: Mapping[str, Sequence[str]] = {
    "Тренировки": (
        "Дата",
        "День недели",
        "Тип",
        "Статус",
        "Выполнено",
        "Самочувствие",
        "Комментарий",
        "Причина пропуска",
        "Источник",
    ),
    "Силовые": (
        "Дата",
        "Тип тренировки",
        "Упражнение 1",
        "Результат 1",
        "Упражнение 2",
        "Результат 2",
        "Упражнение 3",
        "Результат 3",
        "Упражнение 4",
        "Результат 4",
        "Упражнение 5",
        "Результат 5",
        "Упражнение 6",
        "Результат 6",
        "Упражнение 7",
        "Результат 7",
    ),
    "Бег": (
        "Дата",
        "Тип",
        "Дистанция",
        "Время",
        "Темп",
        "Пульс",
        "Самочувствие",
        "Комментарий",
    ),
    "Вес": ("Дата", "Вес"),
    "Цели": ("Название", "Значение"),
    "Программы": PROGRAM_HEADERS,
    "Упражнения": EXERCISE_HEADERS,
    "Результаты упражнений": EXERCISE_RESULT_HEADERS,
    "Настройки": SETTINGS_HEADERS,
    "Журнал уведомлений": NOTIFICATION_LOG_HEADERS,
}


def ensure_sheet_structure(
    spreadsheet: gspread.Spreadsheet,
) -> dict[str, gspread.Worksheet]:
    existing = {worksheet.title: worksheet for worksheet in spreadsheet.worksheets()}
    result: dict[str, gspread.Worksheet] = {}

    for title, headers in SHEET_HEADERS.items():
        worksheet = existing.get(title)
        if worksheet is None:
            worksheet = spreadsheet.add_worksheet(
                title=title,
                rows=1000,
                cols=max(10, len(headers)),
            )

        expected_headers = list(headers)
        if title == "Тренировки":
            _migrate_workout_headers(worksheet, expected_headers)
        if worksheet.col_count < len(expected_headers):
            worksheet.resize(cols=len(expected_headers))
        current_headers = worksheet.row_values(1)
        if current_headers[: len(expected_headers)] != expected_headers:
            end_column = gspread.utils.rowcol_to_a1(1, len(expected_headers))
            worksheet.update(
                values=[expected_headers],
                range_name=f"A1:{end_column}",
            )
            worksheet.freeze(rows=1)

        result[title] = worksheet

    _seed_if_empty(result["Программы"], DEFAULT_PROGRAMS)
    _seed_if_empty(result["Упражнения"], DEFAULT_EXERCISES)
    _seed_if_empty(result["Настройки"], DEFAULT_SETTINGS)
    return result


def _migrate_workout_headers(
    worksheet: gspread.Worksheet,
    expected_headers: list[str],
) -> None:
    old_headers = [
        "Дата",
        "День недели",
        "Тип",
        "Выполнено",
        "Самочувствие",
        "Комментарий",
    ]
    if worksheet.row_values(1)[: len(old_headers)] != old_headers:
        return
    rows = worksheet.get_all_values()[1:]
    migrated = []
    status_map = {
        "да": "Выполнено",
        "частично": "Частично",
        "нет": "Пропущено",
    }
    for row in rows:
        padded = row + [""] * (len(old_headers) - len(row))
        completed = padded[3]
        migrated.append(
            [
                padded[0],
                padded[1],
                padded[2],
                status_map.get(completed.strip().lower(), "Запланировано"),
                completed,
                padded[4],
                padded[5],
                "",
                "Старые данные",
            ]
        )
    if worksheet.col_count < len(expected_headers):
        worksheet.resize(cols=len(expected_headers))
    if migrated:
        worksheet.update(
            values=migrated,
            range_name=f"A2:I{len(migrated) + 1}",
            value_input_option="RAW",
        )


def _seed_if_empty(
    worksheet: gspread.Worksheet,
    rows: tuple[tuple[object, ...], ...],
) -> None:
    if len(worksheet.get_all_values()) <= 1:
        worksheet.append_rows([list(row) for row in rows], value_input_option="RAW")


def validate_sheet_structure(spreadsheet: gspread.Spreadsheet) -> None:
    worksheets = {worksheet.title: worksheet for worksheet in spreadsheet.worksheets()}
    for title, expected_headers in SHEET_HEADERS.items():
        worksheet = worksheets.get(title)
        if worksheet is None:
            raise RuntimeError(f"Не найден лист «{title}».")
        actual_headers = worksheet.row_values(1)
        if actual_headers[: len(expected_headers)] != list(expected_headers):
            raise RuntimeError(f"Неверные заголовки листа «{title}».")
