import re


class ValidationError(ValueError):
    pass


def _parse_decimal(value: str, field_name: str) -> float:
    normalized = value.strip().replace(",", ".")
    try:
        return float(normalized)
    except ValueError as error:
        raise ValidationError(f"{field_name} должен быть числом.") from error


def normalize_weight_value(
    value: object,
    *,
    repair_legacy_thousands: bool = True,
) -> float:
    if isinstance(value, bool):
        raise ValidationError("Вес должен быть числом.")
    if isinstance(value, (int, float)):
        weight = float(value)
    else:
        text = str(value).strip().strip('"').replace(",", ".")
        try:
            weight = float(text)
        except ValueError as error:
            raise ValidationError("Вес должен быть числом.") from error
    if repair_legacy_thousands and weight > 200 and weight.is_integer():
        repaired = weight / 10
        if 35 <= repaired <= 200:
            weight = repaired
    if not 35 <= weight <= 200:
        raise ValidationError("Вес должен быть от 35 до 200 кг.")
    return weight


def parse_weight(value: str) -> float:
    return normalize_weight_value(value, repair_legacy_thousands=False)


def parse_distance(value: str) -> float:
    distance = _parse_decimal(value, "Дистанция")
    if not 0.1 <= distance <= 100:
        raise ValidationError("Дистанция должна быть от 0.1 до 100 км.")
    return distance


def parse_heart_rate(value: str) -> int:
    try:
        heart_rate = int(value.strip())
    except ValueError as error:
        raise ValidationError("Пульс должен быть целым числом.") from error
    if not 40 <= heart_rate <= 230:
        raise ValidationError("Пульс должен быть от 40 до 230.")
    return heart_rate


def parse_wellbeing(value: str) -> int:
    try:
        wellbeing = int(value.strip())
    except ValueError as error:
        raise ValidationError("Самочувствие должно быть целым числом от 1 до 10.") from error
    if not 1 <= wellbeing <= 10:
        raise ValidationError("Самочувствие должно быть от 1 до 10.")
    return wellbeing


def parse_run_time(value: str) -> int:
    text = value.strip().lower()
    minute_match = re.fullmatch(r"(\d+)\s*(?:мин|минута|минуты|минут)", text)
    if minute_match:
        total_seconds = int(minute_match.group(1)) * 60
    else:
        parts = text.split(":")
        if len(parts) == 2 and all(part.isdigit() for part in parts):
            minutes, seconds = map(int, parts)
            if seconds >= 60:
                raise ValidationError("Секунды должны быть от 00 до 59.")
            total_seconds = minutes * 60 + seconds
        elif len(parts) == 3 and all(part.isdigit() for part in parts):
            hours, minutes, seconds = map(int, parts)
            if minutes >= 60 or seconds >= 60:
                raise ValidationError("Минуты и секунды должны быть от 00 до 59.")
            total_seconds = hours * 3600 + minutes * 60 + seconds
        else:
            raise ValidationError(
                "Введите время в формате 25:30, 1:05:20 или 65 минут."
            )

    if total_seconds <= 0 or total_seconds > 24 * 3600:
        raise ValidationError("Время пробежки должно быть больше нуля.")
    return total_seconds


def calculate_pace(total_seconds: int, distance_km: float) -> int:
    if total_seconds <= 0 or distance_km <= 0:
        raise ValidationError("Для расчёта темпа нужны положительные время и дистанция.")
    return round(total_seconds / distance_km)


WEEKDAYS = {
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
}


def parse_clock_time(value: str) -> str:
    match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", value)
    if not match:
        raise ValidationError("Введите время в формате ЧЧ:ММ, например 08:00.")
    hours, minutes = map(int, match.groups())
    if hours > 23 or minutes > 59:
        raise ValidationError("Укажите корректное время от 00:00 до 23:59.")
    return f"{hours:02d}:{minutes:02d}"


def parse_weight_days(value: str) -> str:
    aliases = {
        "понедельник": "monday",
        "вторник": "tuesday",
        "среда": "wednesday",
        "четверг": "thursday",
        "пятница": "friday",
        "суббота": "saturday",
        "воскресенье": "sunday",
    }
    days = []
    for raw_day in value.split(","):
        day = raw_day.strip().lower()
        day = aliases.get(day, day)
        if day not in WEEKDAYS:
            raise ValidationError(f"Неизвестный день недели: {raw_day.strip()}.")
        if day not in days:
            days.append(day)
    if not days:
        raise ValidationError("Выберите хотя бы один день взвешивания.")
    return ",".join(days)
