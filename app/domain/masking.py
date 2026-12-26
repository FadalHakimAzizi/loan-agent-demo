"""Masking of NIKs and Indonesian mobile numbers (spec FR-017).

Only the last 4 digits stay visible. mask_nik() is for a NIK field; mask_text() finds and masks
identifiers anywhere in free text, such as a log line or an applicant's purpose. A Redactor also
removes the applicant's own name from what is sent to the AI service or stored in a trace.
"""

import re
from typing import Any

# Any run of exactly 16 digits, not part of a longer number. Every NIK is one.
_SIXTEEN_DIGITS = re.compile(r"(?<!\d)\d{16}(?!\d)")

# An Indonesian mobile number written as 08..., 628..., or +628..., with optional single spaces
# or dashes between digits. After the "8" come 7 to 11 more digits (9 to 13 digits in total).
_MOBILE_NUMBER = re.compile(r"(?<![\d+])(?:\+62|62|0)[ -]?8(?:[ -]?\d){7,11}(?!\d)")

_VISIBLE_DIGITS = 4


def _keep_last_digits(digits: str) -> str:
    hidden = max(len(digits) - _VISIBLE_DIGITS, 0)
    return "*" * hidden + digits[hidden:]


def mask_nik(nik: str) -> str:
    """Return the NIK with every digit except the last 4 replaced by '*'."""
    return _keep_last_digits(nik)


def _mask_match(match: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", match.group())
    return _keep_last_digits(digits)


def mask_text(text: str) -> str:
    """Mask every 16-digit run and every Indonesian mobile number in the text."""
    masked = _SIXTEEN_DIGITS.sub(_mask_match, text)
    return _MOBILE_NUMBER.sub(_mask_match, masked)


class Redactor:
    """Masks identifiers and one applicant's full name in text and in nested JSON data."""

    def __init__(self, full_name: str) -> None:
        words = r"\s+".join(re.escape(word) for word in full_name.split())
        self._name = re.compile(rf"(?<!\w){words}(?!\w)", re.IGNORECASE)

    def text(self, text: str) -> str:
        return mask_text(self._name.sub("[nama]", text))

    def data(self, value: Any) -> Any:
        """Return a copy of JSON data with every string in it redacted, including the keys."""
        match value:
            case str():
                return self.text(value)
            case dict():
                return {self.text(str(key)): self.data(item) for key, item in value.items()}
            case list() | tuple():
                return [self.data(item) for item in value]
            case _:
                return value
