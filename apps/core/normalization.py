import re

from django.core.exceptions import ValidationError


_PHONE_FORMAT = re.compile(r"\+?[0-9\s().-]+\Z")


def validate_phone(value):
    value = (value or "").strip()
    if not value:
        return ""
    if not _PHONE_FORMAT.fullmatch(value):
        raise ValidationError("Enter a valid phone number.")

    digits = "".join(character for character in value if character.isdigit())
    if not 7 <= len(digits) <= 15:
        raise ValidationError("Enter a phone number containing 7 to 15 digits.")
    return ("+" if value.startswith("+") else "") + digits
