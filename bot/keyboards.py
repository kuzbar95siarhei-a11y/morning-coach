from typing import Any

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)


def _keyboard(rows: list[list[str]], placeholder: str | None = None) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=button) for button in row]
            for row in rows
        ],
        resize_keyboard=True,
        input_field_placeholder=placeholder,
    )


MAIN_KEYBOARD = _keyboard(
    [
        ["⚖️ Записать вес", "✅ Отчёт о тренировке"],
        ["🏃 Записать пробежку", "📊 Мой прогресс"],
        ["🏋️ Мои тренировки", "📅 План на неделю"],
        ["⏭ Пропустить тренировку"],
        ["⚙️ Настройки"],
        ["❌ Отмена"],
    ],
    "Выберите действие",
)

CANCEL_KEYBOARD = _keyboard([["❌ Отмена"]])

WORKOUT_STATUS_KEYBOARD = _keyboard(
    [
        ["✅ Да", "⏭ Частично"],
        ["⏭ Пропустить тренировку"],
        ["❌ Отмена"],
    ]
)

SKIP_KEYBOARD = _keyboard([["Пропустить", "❌ Отмена"]])

RUN_TYPE_KEYBOARD = _keyboard(
    [
        ["Лёгкая", "Темповая"],
        ["Длительная", "Интервальная"],
        ["Другая", "❌ Отмена"],
    ]
)

TRAINING_BASE_KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text="📅 Недельный план", callback_data="tb:week")],
        [InlineKeyboardButton(text="💪 Силовая тренировка A", callback_data="tb:program:strength_a")],
        [InlineKeyboardButton(text="💪 Силовая тренировка B", callback_data="tb:program:strength_b")],
        [InlineKeyboardButton(text="🏃 Беговые тренировки", callback_data="tb:runs")],
        [InlineKeyboardButton(text="➕ Добавить упражнение", callback_data="tb:add")],
        [InlineKeyboardButton(text="✏️ Редактировать программу", callback_data="tb:programs")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="tb:close")],
    ]
)

SETTINGS_KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text="🌅 Утреннее сообщение", callback_data="settings:morning")],
        [InlineKeyboardButton(text="🌙 Вечерний отчёт", callback_data="settings:evening")],
        [InlineKeyboardButton(text="📊 Недельный отчёт", callback_data="settings:weekly")],
        [InlineKeyboardButton(text="⚖️ Дни взвешивания", callback_data="settings:weightdays")],
        [InlineKeyboardButton(text="🔔 Уведомления вкл/выкл", callback_data="settings:toggle")],
        [InlineKeyboardButton(text="🕒 Часовой пояс", callback_data="settings:timezone")],
        [InlineKeyboardButton(text="👤 Имя обращения", callback_data="settings:name")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="settings:back")],
    ]
)

TIMEZONE_KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text=timezone, callback_data=f"settings:tz:{timezone}")]
        for timezone in ("Europe/Minsk", "Europe/Riga", "Europe/Moscow", "UTC")
    ]
)

SKIP_REASON_KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text="🤒 Плохо себя чувствую", callback_data="skip:reason:health")],
        [InlineKeyboardButton(text="😴 Не восстановился", callback_data="skip:reason:recovery")],
        [InlineKeyboardButton(text="🕒 Не хватило времени", callback_data="skip:reason:time")],
        [InlineKeyboardButton(text="📌 Важные обстоятельства", callback_data="skip:reason:important")],
        [InlineKeyboardButton(text="🏖 День отдыха", callback_data="skip:reason:rest")],
        [InlineKeyboardButton(text="✍️ Другая причина", callback_data="skip:reason:other")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="skip:cancel")],
    ]
)

SKIP_CONFIRM_KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить пропуск", callback_data="skip:confirm")],
        [InlineKeyboardButton(text="↩️ Изменить причину", callback_data="skip:change")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="skip:cancel")],
    ]
)


def program_actions_keyboard(program_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Редактировать", callback_data=f"tb:editlist:{program_id}")],
            [InlineKeyboardButton(text="➕ Добавить упражнение", callback_data=f"tb:addp:{program_id}")],
            [InlineKeyboardButton(text="🗑 Удалить упражнение", callback_data=f"tb:dellist:{program_id}")],
            [InlineKeyboardButton(text="⬆️ Изменить порядок", callback_data=f"tb:movelist:{program_id}")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="tb:menu")],
        ]
    )


def program_list_keyboard(
    programs: list[dict[str, Any]],
    action: str,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=str(program.get("Название", "Программа")),
                callback_data=f"tb:{action}:{program['ID']}",
            )
        ]
        for program in programs
    ]
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="tb:menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def exercise_list_keyboard(
    exercises: list[dict[str, Any]],
    action: str,
    program_id: str,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=(
                    str(exercise.get("Название", "Упражнение"))
                    + (
                        " (неактивно)"
                        if str(exercise.get("Активно", "Да")).lower() == "нет"
                        else ""
                    )
                ),
                callback_data=f"tb:{action}:{program_id}:{exercise['ID']}",
            )
        ]
        for exercise in exercises
    ]
    rows.append(
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"tb:program:{program_id}")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def edit_exercise_fields_keyboard() -> InlineKeyboardMarkup:
    fields = (
        ("Название", "name"),
        ("Подходы", "sets"),
        ("Повторения", "reps"),
        ("Отдых", "rest"),
        ("Описание", "description"),
        ("Порядок", "order"),
        ("Активно / неактивно", "active"),
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=f"tb:exfield:{field}")]
            for label, field in fields
        ]
    )


def edit_program_fields_keyboard() -> InlineKeyboardMarkup:
    fields = (
        ("Название", "name"),
        ("День недели", "day"),
        ("Описание", "description"),
        ("Активна / неактивна", "active"),
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=f"tb:prfield:{field}")]
            for label, field in fields
        ]
    )
