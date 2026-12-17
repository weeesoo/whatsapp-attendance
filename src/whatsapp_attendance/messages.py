"""Read a WhatsApp message: what does the person want, and at what time.

Staff do not fill forms. They send "حاضر", "جيت", "مشيت", "خلصت", sometimes with
a time ("مشيت ٦:٣٠"), and the system has to take that as an attendance record.
Anything ambiguous is answered with a question instead of a guess.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, time
from typing import Any

from .arabic import normalize, to_ascii_digits

CHECK_IN = "check_in"
CHECK_OUT = "check_out"
QUERY = "query"
LEAVE = "leave"
HELP = "help"
UNKNOWN = "unknown"

IN_WORDS = (
    "حاضر", "بدات", "جيت", "وصلت", "دخلت", "اتشيكت", "موجود", "استلمت الشغل",
    "check in", "checkin", "in",
)
OUT_WORDS = (
    "مشيت", "خلصت", "انصراف", "خرجت", "روحت", "سلمت", "قفلت", "انتهيت",
    "check out", "checkout", "out", "bye",
)
QUERY_WORDS = (
    "رصيدي", "شغلت كام", "كام ساعه", "تقريري", "ساعاتي", "متاخر كام",
    "حضوري", "ملخصي", "my hours", "report",
)
LEAVE_WORDS = (
    "اجازه", "مريض", "عارض", "مش هقدر اجي", "مش جاي النهارده", "غياب",
    "هتغيب", "leave", "sick",
)
HELP_WORDS = ("مساعده", "help", "ازاي", "بتعمل ايه", "الاوامر")

_HOUR_WORDS = {
    "واحد": 1, "اتنين": 2, "تلاته": 3, "اربعه": 4, "خمسه": 5, "سته": 6,
    "سبعه": 7, "تمنيه": 8, "تسعه": 9, "عشره": 10, "حداشر": 11, "اتناشر": 12,
}


@dataclass
class Incoming:
    wa_id: str
    text: str
    sent_at: datetime
    message_id: str = ""
    kind: str = UNKNOWN
    time_override: time | None = None
    profile_name: str = ""


def classify(text: str) -> str:
    norm = normalize(text)
    if not norm:
        return UNKNOWN
    tokens = set(norm.split())
    # Two-word phrases are checked before single words so "صباح الخير" does not
    # get read as a greeting-only message when it is the check-in.
    for word in LEAVE_WORDS:
        if normalize(word) in norm:
            return LEAVE
    for word in QUERY_WORDS:
        if normalize(word) in norm:
            return QUERY
    for word in OUT_WORDS:
        if normalize(word) in norm or (len(normalize(word)) <= 3 and normalize(word) in tokens):
            return CHECK_OUT
    for word in IN_WORDS:
        if normalize(word) in norm or (len(normalize(word)) <= 3 and normalize(word) in tokens):
            return CHECK_IN
    for word in HELP_WORDS:
        if normalize(word) in norm:
            return HELP
    return UNKNOWN


def parse_time_override(text: str) -> time | None:
    """Read "مشيت ٦:٣٠" or "حاضر الساعة 9" as an explicit time."""
    raw = to_ascii_digits(text)
    match = re.search(r"(\d{1,2})\s*[:٫.]\s*(\d{2})", raw)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return time(hour, minute)
    match = re.search(r"(?:الساعه|الساعة)\s*(\d{1,2})", raw)
    if match:
        hour = int(match.group(1))
        if 0 <= hour <= 23:
            return time(hour, 0)
    norm = normalize(text)
    for word, hour in _HOUR_WORDS.items():
        if re.search(rf"\b{word}\b", norm) and ("الساعه" in norm or "الساعة" in text):
            return time(hour, 0)
    return None


def parse_whatsapp_webhook(payload: dict[str, Any], timezone) -> list[Incoming]:
    """Read the Cloud API webhook shape into messages the service can handle."""
    incoming: list[Incoming] = []
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            contacts = {
                contact.get("wa_id"): (contact.get("profile") or {}).get("name", "")
                for contact in value.get("contacts", []) or []
            }
            for message in value.get("messages", []) or []:
                if message.get("type") != "text":
                    continue
                body = (message.get("text") or {}).get("body", "")
                timestamp = int(message.get("timestamp", "0") or 0)
                sent_at = datetime.fromtimestamp(timestamp, timezone).replace(tzinfo=None)
                incoming.append(
                    Incoming(
                        wa_id=message.get("from", ""),
                        text=body,
                        sent_at=sent_at,
                        message_id=message.get("id", ""),
                        kind=classify(body),
                        time_override=parse_time_override(body),
                        profile_name=contacts.get(message.get("from", ""), ""),
                    )
                )
    return incoming
