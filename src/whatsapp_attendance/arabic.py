"""Arabic text and time helpers used across the project."""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
AR_DIGITS = str.maketrans("0123456789", "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669")
_MARKS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
_PUNCT = re.compile(r"[^\w\s:]", re.UNICODE)

AR_DAYS = {
    "sat": "السبت", "sun": "الأحد", "mon": "الاتنين", "tue": "الثلاثاء",
    "wed": "الأربعاء", "thu": "الخميس", "fri": "الجمعة",
}
DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

AR_MONTHS = {
    1: "يناير", 2: "فبراير", 3: "مارس", 4: "أبريل", 5: "مايو", 6: "يونيو",
    7: "يوليو", 8: "أغسطس", 9: "سبتمبر", 10: "أكتوبر", 11: "نوفمبر", 12: "ديسمبر",
}

_STATUS_WORDS = {
    "present": "حاضر",
    "late": "متأخر",
    "absent": "غياب",
    "leave": "أجازة",
    "rest": "راحة",
    "missing_out": "ناقص انصراف",
}


def to_ascii_digits(text: str) -> str:
    return text.translate(DIGITS)


def arabic_digits(value: str | int) -> str:
    return str(value).translate(AR_DIGITS)


def normalize(text: str) -> str:
    if not text:
        return ""
    out = to_ascii_digits(text)
    out = _MARKS.sub("", out)
    out = _PUNCT.sub(" ", out)
    for src, dst in (
        ("\u0623", "\u0627"), ("\u0625", "\u0627"), ("\u0622", "\u0627"),
        ("\u0649", "\u064a"), ("\u0629", "\u0647"), ("\u0624", "\u0648"), ("\u0626", "\u064a"),
    ):
        out = out.replace(src, dst)
    return " ".join(out.split()).strip().lower()


def day_key(value: date) -> str:
    return DAY_KEYS[value.weekday()]


def format_clock(value: time | datetime | None) -> str:
    if value is None:
        return "—"
    return arabic_digits(f"{value.hour:02d}:{value.minute:02d}")


def format_date_ar(value: date) -> str:
    return f"{AR_DAYS[day_key(value)]} {arabic_digits(value.day)} {AR_MONTHS[value.month]}"


def format_duration(minutes: int | float | None) -> str:
    if minutes is None:
        return "—"
    total = int(round(minutes))
    sign = "-" if total < 0 else ""
    total = abs(total)
    hours, mins = divmod(total, 60)
    if hours and mins:
        return f"{sign}{arabic_digits(hours)} س {arabic_digits(mins)} د"
    if hours:
        return f"{sign}{arabic_digits(hours)} ساعة"
    return f"{sign}{arabic_digits(mins)} دقيقة"


def format_hours(minutes: int | float | None) -> str:
    if minutes is None:
        return "—"
    return arabic_digits(f"{minutes / 60:.1f}")


def parse_month(text: str) -> tuple[int, int]:
    """Accept "2026-11", "11/2026" or "نوفمبر 2026"."""
    raw = to_ascii_digits(text).strip()
    match = re.match(r"^(\d{4})[-/](\d{1,2})$", raw)
    if match:
        return int(match.group(1)), int(match.group(2))
    match = re.match(r"^(\d{1,2})[-/](\d{4})$", raw)
    if match:
        return int(match.group(2)), int(match.group(1))
    for month, name in AR_MONTHS.items():
        if name in text:
            year = re.search(r"(20\d{2})", to_ascii_digits(text))
            if year:
                return int(year.group(1)), month
    raise ValueError(f"صيغة شهر غير مفهومة: {text}")


def month_range(year: int, month: int) -> tuple[date, date]:
    first = date(year, month, 1)
    last = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return first, last


def shift_window(day: date, start: time, end: time, overnight: bool) -> tuple[datetime, datetime]:
    starts = datetime.combine(day, start)
    ends = datetime.combine(day + timedelta(days=1) if overnight else day, end)
    return starts, ends


def status_label(status: str) -> str:
    return _STATUS_WORDS.get(status, status)
