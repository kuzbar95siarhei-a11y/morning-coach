from datetime import datetime
from typing import Any

from google_sheets import (
    GoogleSheetsError,
    read_active_exercises,
    read_active_programs,
    read_program,
)
from training_data import DEFAULT_EXERCISES, DEFAULT_PROGRAMS
from workouts import TIMEZONE


WEEKDAY_ORDER = {
    "Понедельник": 1,
    "Вторник": 2,
    "Среда": 3,
    "Четверг": 4,
    "Пятница": 5,
    "Суббота": 6,
    "Воскресенье": 7,
}


def _program_from_row(row: tuple[object, ...]) -> dict[str, Any]:
    return dict(
        zip(
            ("ID", "Название", "День недели", "Тип", "Порядок", "Активна", "Описание"),
            row,
            strict=True,
        )
    )


def _exercise_from_row(row: tuple[object, ...]) -> dict[str, Any]:
    return dict(
        zip(
            (
                "ID",
                "Программа ID",
                "Название",
                "Порядок",
                "Подходы",
                "Повторения",
                "Отдых",
                "Описание",
                "Активно",
            ),
            row,
            strict=True,
        )
    )


def fallback_programs() -> list[dict[str, Any]]:
    return [_program_from_row(row) for row in DEFAULT_PROGRAMS]


def fallback_exercises(program_id: str) -> list[dict[str, Any]]:
    return [
        _exercise_from_row(row)
        for row in DEFAULT_EXERCISES
        if row[1] == program_id and row[8] == "Да"
    ]


def sort_programs(programs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    def key(program: dict[str, Any]) -> tuple[int, int]:
        day = WEEKDAY_ORDER.get(str(program.get("День недели", "")), 99)
        try:
            order = int(float(str(program.get("Порядок", 9999))))
        except ValueError:
            order = 9999
        return day, order

    return sorted(programs, key=key)


def load_active_programs() -> tuple[list[dict[str, Any]], bool]:
    try:
        programs = read_active_programs()
        return sort_programs(programs), False
    except GoogleSheetsError:
        return sort_programs(fallback_programs()), True


def load_program(
    program_id: str,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], bool]:
    try:
        program = read_program(program_id)
        exercises = read_active_exercises(program_id) if program else []
        return program, exercises, False
    except GoogleSheetsError:
        program = next(
            (item for item in fallback_programs() if item["ID"] == program_id),
            None,
        )
        return program, fallback_exercises(program_id), True


def load_today_program(
    now: datetime | None = None,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], bool]:
    current = now or datetime.now(TIMEZONE)
    day_name = tuple(WEEKDAY_ORDER)[current.weekday()]
    programs, fallback_used = load_active_programs()
    program = next(
        (item for item in programs if item.get("День недели") == day_name),
        None,
    )
    if program is None:
        return None, [], fallback_used
    if fallback_used:
        return program, fallback_exercises(str(program["ID"])), True
    try:
        return program, read_active_exercises(str(program["ID"])), False
    except GoogleSheetsError:
        return program, fallback_exercises(str(program["ID"])), True


def format_weekly_plan_from_programs(
    programs: list[dict[str, Any]],
    now: datetime | None = None,
) -> str:
    current = now or datetime.now(TIMEZONE)
    today = tuple(WEEKDAY_ORDER)[current.weekday()]
    weekly = [
        program
        for program in sort_programs(programs)
        if str(program.get("День недели", "")) in WEEKDAY_ORDER
    ]
    lines = [
        (
            ("➜ " if program.get("День недели") == today else "")
            + f"{program.get('День недели')} — {str(program.get('Название', '')).lower()}"
        )
        for program in weekly
    ]
    return "📅 План на неделю\n\n" + "\n".join(lines)


def format_program_details(
    program: dict[str, Any],
    exercises: list[dict[str, Any]],
) -> str:
    icon = "💪" if program.get("Тип") == "Силовая" else "🏃"
    lines = [
        f"{icon} {program.get('Название', 'Программа')}",
        str(program.get("День недели", "") or "Без дня недели"),
        "",
    ]
    if exercises:
        for index, exercise in enumerate(exercises, start=1):
            lines.extend(
                [
                    f"{index}. {exercise.get('Название', 'Упражнение')}",
                    f"   Подходы: {exercise.get('Подходы') or '—'}",
                    f"   Повторения: {exercise.get('Повторения') or '—'}",
                    f"   Отдых: {exercise.get('Отдых') or '—'}",
                    "",
                ]
            )
    else:
        lines.append(str(program.get("Описание", "") or "Описание не заполнено."))
    return "\n".join(lines).rstrip()
