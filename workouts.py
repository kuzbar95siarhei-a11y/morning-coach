from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo


TIMEZONE = ZoneInfo("Europe/Minsk")


@dataclass(frozen=True, slots=True)
class WorkoutDay:
    day_name: str
    short_name: str
    workout_type: str
    description: str
    strength_exercises: tuple[str, ...] = ()


WEEKLY_PLAN: dict[int, WorkoutDay] = {
    0: WorkoutDay(
        "Понедельник",
        "лёгкий бег",
        "Лёгкий бег",
        "Лёгкий бег, 6–7 км, пульс 135–145.",
    ),
    1: WorkoutDay(
        "Вторник",
        "силовая A",
        "Силовая тренировка A",
        "Силовая тренировка A:\n"
        "• подтягивания;\n"
        "• отжимания на брусьях;\n"
        "• отжимания от пола;\n"
        "• подъёмы ног в висе;\n"
        "• планка.",
        (
            "Подтягивания",
            "Отжимания на брусьях",
            "Отжимания от пола",
            "Подъёмы ног в висе",
            "Планка",
        ),
    ),
    2: WorkoutDay(
        "Среда",
        "восстановление",
        "Восстановление",
        "Восстановление:\n"
        "• лёгкая мобильность;\n"
        "• прогулка;\n"
        "• без тяжёлой тренировки.",
    ),
    3: WorkoutDay(
        "Четверг",
        "темповый бег",
        "Темповая тренировка",
        "Темповая тренировка:\n"
        "• разминка;\n"
        "• спокойный бег;\n"
        "• несколько ускорений или темповый отрезок;\n"
        "• заминка.",
    ),
    4: WorkoutDay(
        "Пятница",
        "силовая B",
        "Силовая тренировка B",
        "Силовая тренировка B:\n"
        "• подтягивания другим хватом;\n"
        "• отжимания на брусьях;\n"
        "• отжимания с ногами на возвышении;\n"
        "• болгарские выпады;\n"
        "• приседания;\n"
        "• подъёмы на носки;\n"
        "• упражнения на пресс.",
        (
            "Подтягивания другим хватом",
            "Отжимания на брусьях",
            "Отжимания с ногами на возвышении",
            "Болгарские выпады",
            "Приседания",
            "Подъёмы на носки",
            "Упражнения на пресс",
        ),
    ),
    5: WorkoutDay(
        "Суббота",
        "отдых",
        "Отдых",
        "Полный отдых или лёгкая прогулка.",
    ),
    6: WorkoutDay(
        "Воскресенье",
        "длительный бег",
        "Длительный бег",
        "Длительный лёгкий бег, 8–10 км, пульс 135–145.",
    ),
}


def get_today_plan(now: datetime | None = None) -> WorkoutDay:
    current_time = now or datetime.now(TIMEZONE)
    return WEEKLY_PLAN[current_time.weekday()]


def get_today_workout(now: datetime | None = None) -> str:
    workout = get_today_plan(now)
    return f"🏋️ Тренировка на сегодня — {workout.day_name}\n\n{workout.description}"


def get_weekly_plan(now: datetime | None = None) -> str:
    current_time = now or datetime.now(TIMEZONE)
    lines = []
    for weekday, workout in WEEKLY_PLAN.items():
        marker = "➜ " if weekday == current_time.weekday() else ""
        lines.append(f"{marker}{workout.day_name} — {workout.short_name}")
    return "📅 План на неделю\n\n" + "\n".join(lines)
