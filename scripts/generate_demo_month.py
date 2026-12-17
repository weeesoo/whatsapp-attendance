#!/usr/bin/env python3
"""Build data/demo_messages.jsonl: one realistic month of staff WhatsApp messages.

The month is complete and deterministic: every work day for every shift, with
the cases a real shop produces (late arrival, overtime, a missing check-out, a
double check-in, a check-out with no check-in, a leave day, an absence, an
unknown number, a query, a repeated webhook delivery) placed by hand.

    python scripts/generate_demo_month.py > data/demo_messages.jsonl
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta

YEAR, MONTH = 2026, 11
SUN, MON, TUE, WED, THU, FRI, SAT = 6, 0, 1, 2, 3, 4, 5

STAFF = {
    "emp-1": {"phone": "+201012345678", "start": "09:00", "end": "17:00", "days": {SUN, MON, TUE, WED, THU}},
    "emp-2": {"phone": "+201098765432", "start": "09:00", "end": "17:00", "days": {SUN, MON, TUE, WED, THU}},
    "emp-3": {"phone": "+201055512345", "start": "14:00", "end": "22:00", "days": {SAT, SUN, MON, TUE, WED, THU}},
    "emp-4": {"phone": "+201011122233", "start": "22:00", "end": "06:00", "days": {SAT, SUN, MON, TUE, WED, THU}},
}

# Days whose attendance messages are replaced by hand: (employee, date) -> [(time, text)]
OVERRIDES: dict[tuple[str, str], list[tuple[str, str]]] = {
    ("emp-1", "2026-11-02"): [("09:06", "حاضر"), ("17:40", "مشيت")],
    ("emp-1", "2026-11-03"): [("09:35", "حاضر"), ("18:20", "مشيت")],
    ("emp-1", "2026-11-04"): [("08:58", "جيت")],
    ("emp-1", "2026-11-05"): [("08:40", "أجازة النهاردة عشان مريض")],
    ("emp-1", "2026-11-09"): [("09:00", "حاضر"), ("16:40", "مشيت")],
    ("emp-1", "2026-11-10"): [("09:02", "حاضر"), ("09:03", "حاضر تاني"), ("17:10", "مشيت")],
    ("emp-1", "2026-11-12"): [("08:05", "مشيت"), ("09:05", "حاضر"), ("17:00", "مشيت")],
    ("emp-1", "2026-11-18"): [("09:12", "حاضر"), ("17:00", "مشيت")],
    ("emp-3", "2026-11-29"): [("21:40", "خلصت")],
}

# Messages that sit on top of a normal day without replacing it
ADDITIONS: list[tuple[str, str, str]] = [
    ("emp-2", "2026-11-16", "08:55|صباح الخير"),
    ("emp-2", "2026-11-17", "13:30|رصيدي كام؟"),
    ("emp-2", "2026-11-26", "14:10|مساعدة"),
    ("unknown", "2026-11-08", "09:10|حاضر"),
]

ABSENT_DAYS = {("emp-1", "2026-11-24")}
IN_OFFSETS = [-6, -3, -1, 0, 0, 2, 4, 8, 14, -4, 1, 3]
OUT_OFFSETS = [2, 0, 5, -2, 0, 12, 3, -6, 0, 25, 1, 0]


def _at(day: str, clock: str) -> datetime:
    hour, minute = clock.split(":")
    return datetime.fromisoformat(day).replace(hour=int(hour), minute=int(minute))


def _add(base: str, minutes: int) -> str:
    hour, minute = base.split(":")
    value = datetime(2026, 1, 1, int(hour), int(minute)) + timedelta(minutes=minutes)
    return f"{value:%H:%M}"


def build() -> list[dict]:
    messages: list[dict] = []
    counter = 0

    def push(phone: str, text: str, moment: datetime) -> None:
        nonlocal counter
        counter += 1
        messages.append(
            {
                "wa_id": phone,
                "text": text,
                "at": moment.isoformat(timespec="minutes"),
                "id": f"wamid.demo.{counter:04d}",
            }
        )

    day = date(YEAR, MONTH, 1)
    while day.month == MONTH:
        key = day.isoformat()
        for (employee, when), entries in OVERRIDES.items():
            if when != key:
                continue
            for clock, text in entries:
                push(STAFF[employee]["phone"], text, _at(key, clock))

        for index, (employee, shift) in enumerate(STAFF.items()):
            if (employee, key) in OVERRIDES or (employee, key) in ABSENT_DAYS:
                continue
            if day.weekday() not in shift["days"]:
                continue
            in_clock = _add(shift["start"], IN_OFFSETS[(day.day + index) % len(IN_OFFSETS)])
            out_clock = _add(shift["end"], OUT_OFFSETS[(day.day + index) % len(OUT_OFFSETS)])
            push(shift["phone"], "حاضر", _at(key, in_clock))
            out_day = (day + timedelta(days=1)).isoformat() if employee == "emp-4" else key
            push(shift["phone"], "مشيت", _at(out_day, out_clock))

        for employee, when, payload in ADDITIONS:
            if when != key:
                continue
            clock, text = payload.split("|", 1)
            phone = "+201099999999" if employee == "unknown" else STAFF[employee]["phone"]
            push(phone, text, _at(key, clock))
        day += timedelta(days=1)

    if messages:
        messages.append(dict(messages[7]))
    messages.sort(key=lambda item: (item["at"], item["id"]))
    return messages


def main() -> int:
    for message in build():
        print(json.dumps(message, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
