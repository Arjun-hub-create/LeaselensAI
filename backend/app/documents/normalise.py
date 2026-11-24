"""Turn text that a model copied from a document into clean, comparable values.

These rules are plain code, not model output, because business rules must not be left to
a language model. Every function returns None when the text is missing or ambiguous.
None means "a person must look at this". Nothing here ever guesses.
"""

import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

FieldKind = Literal["text", "date", "money", "integer"]

MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}

_ORDINAL = re.compile(r"(?<=\d)(?:st|nd|rd|th)\b")
_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_DAY_MONTH_NAME = re.compile(r"^(\d{1,2}) ([a-z]+) (\d{4})$")
_MONTH_NAME_DAY = re.compile(r"^([a-z]+) (\d{1,2}) (\d{4})$")
_NUMERIC = re.compile(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})$")


def _clean_date_text(raw: str) -> str:
    text = unicodedata.normalize("NFKC", raw).casefold().replace(",", " ")
    text = _ORDINAL.sub("", text)
    return " ".join(text.split()).strip(" .")


def _valid_date(year: int, month: int, day: int) -> str | None:
    if not 1900 <= year <= 2100:
        return None
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def normalise_date(raw: str) -> str | None:
    """Return YYYY-MM-DD, or None if the text is not one clear, valid date."""
    text = _clean_date_text(raw)

    if match := _ISO.match(text):
        year, month, day = (int(group) for group in match.groups())
        return _valid_date(year, month, day)

    if match := _DAY_MONTH_NAME.match(text):
        day_text, month_name, year_text = match.groups()
        month_number = MONTHS.get(month_name)
        if month_number is None:
            return None
        return _valid_date(int(year_text), month_number, int(day_text))

    if match := _MONTH_NAME_DAY.match(text):
        month_name, day_text, year_text = match.groups()
        month_number = MONTHS.get(month_name)
        if month_number is None:
            return None
        return _valid_date(int(year_text), month_number, int(day_text))

    if match := _NUMERIC.match(text):
        first, second, year = (int(group) for group in match.groups())
        if first > 12:  # it must be the day
            return _valid_date(year, second, first)
        if second > 12:  # it must be the day, with the month written first
            return _valid_date(year, first, second)
        if first == second:
            return _valid_date(year, first, second)
        return None  # 03/04/2027 could be 3 April or 4 March: a person must decide

    return None


# A number, with an optional minus sign attached directly in front of it.
_SIGNED_NUMBER = re.compile(r"(-?)(\d[\d,]*(?:\.\d+)?)")
_CURRENCY_CODE = re.compile(r"\b(inr|gbp|usd|eur)\b")
_RUPEE_WORD = re.compile(r"\b(?:rs|rupees?)\b")
# Rupee, pound and euro signs. "$" is deliberately missing: it can mean US, Canadian,
# Australian and other dollars, so we refuse to guess.
_SYMBOLS = {"\u20b9": "INR", "\u00a3": "GBP", "\u20ac": "EUR"}


def _currencies_in(text: str) -> set[str]:
    found = {code.upper() for code in _CURRENCY_CODE.findall(text)}
    found.update(code for symbol, code in _SYMBOLS.items() if symbol in text)
    if _RUPEE_WORD.search(text):
        found.add("INR")
    return found


def normalise_money(raw: str) -> str | None:
    """Return 'INR 42000.00' style text, or None if there is not exactly one clear amount."""
    text = unicodedata.normalize("NFKC", raw).casefold()
    currencies = _currencies_in(text)
    numbers = _SIGNED_NUMBER.findall(text)
    if len(currencies) != 1 or len(numbers) != 1:
        return None
    sign, digits = numbers[0]
    if sign:
        return None  # negative amounts are not valid rent or fees
    try:
        amount = Decimal(digits.replace(",", ""))
        rounded = amount.quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    if amount <= 0 or amount != rounded:  # also refuses more than two decimal places
        return None
    return f"{next(iter(currencies))} {rounded}"


_SIGNED_INTEGER = re.compile(r"(-?)(\d+)")
_OTHER_TIME_UNITS = re.compile(r"\b(?:week|month|year)s?\b")
MAX_DAYS = 3650


def normalise_integer(raw: str) -> str | None:
    """Return a whole number of days as text, or None if it is not clearly one."""
    text = unicodedata.normalize("NFKC", raw).casefold()
    if _OTHER_TIME_UNITS.search(text):
        return None  # "2 months" is not "2 days"
    numbers = _SIGNED_INTEGER.findall(text)
    if len(numbers) != 1:
        return None
    sign, digits = numbers[0]
    if sign:
        return None
    value = int(digits)
    return str(value) if value <= MAX_DAYS else None


def normalise_text(raw: str) -> str | None:
    text = " ".join(unicodedata.normalize("NFKC", raw).split())
    return text or None


def normalise_value(kind: FieldKind, raw: str | None) -> str | None:
    """Normalise a copied value according to the kind of field it belongs to."""
    if raw is None:
        return None
    if kind == "date":
        return normalise_date(raw)
    if kind == "money":
        return normalise_money(raw)
    if kind == "integer":
        return normalise_integer(raw)
    return normalise_text(raw)