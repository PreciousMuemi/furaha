import re
from datetime import date, datetime, timedelta


class InvalidInput(ValueError):
    """Raised when a USSD answer is not valid for its current prompt."""


def normalize_ke_phone(value: str) -> str:
    phone = re.sub(r"[\s()-]", "", value)
    if phone.startswith("+254"):
        phone = phone[4:]
    elif phone.startswith("254"):
        phone = phone[3:]
    elif phone.startswith("0"):
        phone = phone[1:]
    if not re.fullmatch(r"[17]\d{8}", phone):
        raise InvalidInput("Enter a valid Kenyan mobile number.")
    return f"254{phone}"


def clean_text(value: str, label: str, minimum: int, maximum: int) -> str:
    cleaned = " ".join(value.strip().split())
    if any(ord(character) < 32 for character in cleaned):
        raise InvalidInput(f"Enter a valid {label.lower()}.")
    if not minimum <= len(cleaned) <= maximum:
        raise InvalidInput(f"{label} must be {minimum}-{maximum} characters.")
    return cleaned


def validate_name(value: str) -> str:
    name = clean_text(value, "Name", 2, 80)
    if not all(char.isalpha() or char in " '-." for char in name):
        raise InvalidInput("Use letters only for the name.")
    return name


def validate_place(value: str, label: str = "Location") -> str:
    return clean_text(value, label, 2, 60)


def validate_short(value: str, label: str, maximum: int = 60) -> str:
    return clean_text(value, label, 2, maximum)


def validate_description(value: str, maximum: int = 200) -> str:
    return clean_text(value, "Duties", 5, maximum)


def validate_integer(
    value: str, label: str, minimum: int, maximum: int
) -> int:
    if not re.fullmatch(r"\d{1,6}", value.strip()):
        raise InvalidInput(f"Enter a number for {label.lower()}.")
    number = int(value)
    if not minimum <= number <= maximum:
        raise InvalidInput(f"{label} must be between {minimum} and {maximum}.")
    return number


def validate_work_date(value: str) -> date:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()):
        raise InvalidInput("Use date format YYYY-MM-DD.")
    try:
        parsed = datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError as error:
        raise InvalidInput("Use date format YYYY-MM-DD.") from error
    if parsed < date.today() or parsed > date.today() + timedelta(days=365):
        raise InvalidInput("Date must be within the next 12 months.")
    return parsed


def validate_choice(value: str, maximum: int) -> int:
    if not value.isdigit():
        raise InvalidInput("Choose a number from the menu.")
    choice = int(value)
    if not 1 <= choice <= maximum:
        raise InvalidInput("Choose a number from the menu.")
    return choice
