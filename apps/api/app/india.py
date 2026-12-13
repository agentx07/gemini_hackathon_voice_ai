"""India on the sign-up form. Country is fixed. Every state and union territory is listed."""

from __future__ import annotations

import re

# GST state codes. Andhra Pradesh and the merged Dadra UT still use both codes.
STATES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Andhra Pradesh", ("28", "37")),
    ("Arunachal Pradesh", ("12",)),
    ("Assam", ("18",)),
    ("Bihar", ("10",)),
    ("Chhattisgarh", ("22",)),
    ("Goa", ("30",)),
    ("Gujarat", ("24",)),
    ("Haryana", ("06",)),
    ("Himachal Pradesh", ("02",)),
    ("Jharkhand", ("20",)),
    ("Karnataka", ("29",)),
    ("Kerala", ("32",)),
    ("Madhya Pradesh", ("23",)),
    ("Maharashtra", ("27",)),
    ("Manipur", ("14",)),
    ("Meghalaya", ("17",)),
    ("Mizoram", ("15",)),
    ("Nagaland", ("13",)),
    ("Odisha", ("21",)),
    ("Punjab", ("03",)),
    ("Rajasthan", ("08",)),
    ("Sikkim", ("11",)),
    ("Tamil Nadu", ("33",)),
    ("Telangana", ("36",)),
    ("Tripura", ("16",)),
    ("Uttar Pradesh", ("09",)),
    ("Uttarakhand", ("05",)),
    ("West Bengal", ("19",)),
    ("Andaman and Nicobar Islands", ("35",)),
    ("Chandigarh", ("04",)),
    ("Dadra and Nagar Haveli and Daman and Diu", ("25", "26")),
    ("Delhi", ("07",)),
    ("Jammu and Kashmir", ("01",)),
    ("Ladakh", ("38",)),
    ("Lakshadweep", ("31",)),
    ("Puducherry", ("34",)),
)

STATE_CODES = {name: codes for name, codes in STATES}
_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_GSTIN = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_USER = re.compile(r"^[a-z0-9][a-z0-9_]{2,31}$")


def state_names() -> list[str]:
    return [name for name, _codes in STATES]


def example_gstin(state: str) -> str:
    """A valid sample for the state's code. The shopkeeper replaces it with their own."""
    code = STATE_CODES[state][0]
    body = f"{code}AAAAA0000A1Z"
    return body + checksum_char(body)


def gstin_examples() -> dict[str, str]:
    return {name: example_gstin(name) for name, _codes in STATES}


def checksum_char(body: str) -> str:
    total = 0
    for index, char in enumerate(body):
        product = _CHARS.index(char) * ((index % 2) + 1)
        total += product // 36 + product % 36
    return _CHARS[(36 - (total % 36)) % 36]


def valid_gstin(gstin: str, state: str) -> bool:
    if not _GSTIN.match(gstin):
        return False
    if checksum_char(gstin[:14]) != gstin[14]:
        return False
    return gstin[:2] in STATE_CODES.get(state, ())


def valid_email(value: str) -> bool:
    return bool(_EMAIL.match(value)) and len(value) <= 120


def valid_username(value: str) -> bool:
    return bool(_USER.match(value))


def shop_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40].strip("-")
    return slug or "shop"
