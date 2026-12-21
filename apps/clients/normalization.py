import re

from django.core.exceptions import ValidationError

from apps.core.normalization import validate_phone as validate_phone_number


def normalize_phone(value):
    return "".join(character for character in (value or "") if character.isdigit() or character == "+")


def validate_phone(value):
    return validate_phone_number(value)


def validate_intake_phone(value):
    value = (value or "").strip()
    if not re.fullmatch(r"[0-9]{10}", value):
        raise ValidationError("Enter exactly 10 digits.")
    return value


def normalize_identifier(value):
    return "".join(character for character in (value or "") if character.isalnum()).upper()


def validate_identifier(value):
    value = (value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9\s./-]*", value):
        raise ValidationError(
            "Use only letters, numbers, spaces, periods, hyphens, or slashes."
        )
    if value and not any(character.isalnum() for character in value):
        raise ValidationError("Enter at least one letter or number.")
    return normalize_identifier(value)


def normalize_email(value):
    return (value or "").strip().lower()
