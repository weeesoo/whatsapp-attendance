"""SQLite storage for check-in/out events and leave days.

Every WhatsApp message has an id, and Meta retries webhooks. The unique index on
``message_id`` is what makes a retried delivery harmless instead of a second
check-in.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from .config import Settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS employees (
    id TEXT PRIMARY KEY,
    name TEXT,
    phone TEXT,
    role TEXT,
    shift_id TEXT,
    active INTEGER
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    ts TEXT NOT NULL,
    message_id TEXT,
    raw_text TEXT,
    source TEXT,
    created_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_event_message ON events(message_id) WHERE message_id IS NOT NULL AND message_id != '';
CREATE INDEX IF NOT EXISTS idx_event_lookup ON events(employee_id, ts);
CREATE TABLE IF NOT EXISTS leaves (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id TEXT NOT NULL,
    day TEXT NOT NULL,
    note TEXT,
    message_id TEXT,
    created_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_leave_unique ON leaves(employee_id, day);
"""


@dataclass
class Event:
    id: int
    employee_id: str
    kind: str
    ts: datetime
    message_id: str = ""
    raw_text: str = ""

    @property
    def is_in(self) -> bool:
        return self.kind == "in"

    @property
    def is_out(self) -> bool:
        return self.kind == "out"


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # The webhook server handles each request on its own thread, so the
        # connection must be usable from more than the thread that opened it.
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # -- staff ---------------------------------------------------------
    def sync_employees(self, settings: Settings) -> None:
        for employee in settings.employees:
            self.conn.execute(
                """INSERT INTO employees (id, name, phone, role, shift_id, active)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                     name=excluded.name, phone=excluded.phone, role=excluded.role,
                     shift_id=excluded.shift_id, active=excluded.active""",
                (employee.id, employee.name, employee.phone, employee.role, employee.shift_id, int(employee.active)),
            )
        self.conn.commit()

    # -- events --------------------------------------------------------
    def add_event(
        self,
        employee_id: str,
        kind: str,
        ts: datetime,
        message_id: str = "",
        raw_text: str = "",
        source: str = "whatsapp",
    ) -> Event | None:
        """Return the stored event, or None when this message was already handled."""
        try:
            cursor = self.conn.execute(
                """INSERT INTO events (employee_id, kind, ts, message_id, raw_text, source, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    employee_id,
                    kind,
                    ts.isoformat(timespec="minutes"),
                    message_id or None,
                    raw_text,
                    source,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
        except sqlite3.IntegrityError:
            return None
        self.conn.commit()
        return Event(
            id=int(cursor.lastrowid),
            employee_id=employee_id,
            kind=kind,
            ts=ts,
            message_id=message_id,
            raw_text=raw_text,
        )

    def has_message(self, message_id: str) -> bool:
        if not message_id:
            return False
        row = self.conn.execute("SELECT 1 FROM events WHERE message_id = ? LIMIT 1", (message_id,)).fetchone()
        if row is not None:
            return True
        row = self.conn.execute("SELECT 1 FROM leaves WHERE message_id = ? LIMIT 1", (message_id,)).fetchone()
        return row is not None

    def events_in_range(self, employee_id: str, start: datetime, end: datetime) -> list[Event]:
        rows = self.conn.execute(
            """SELECT * FROM events
               WHERE employee_id = ? AND ts >= ? AND ts < ?
               ORDER BY ts""",
            (employee_id, start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")),
        ).fetchall()
        return [self._event(row) for row in rows]

    def last_open_check_in(self, employee_id: str, before: datetime, lookback_hours: int = 20) -> Event | None:
        """The latest check-in that has no check-out after it."""
        rows = self.conn.execute(
            """SELECT * FROM events
               WHERE employee_id = ? AND kind = 'in' AND ts <= ?
               ORDER BY ts DESC LIMIT 20""",
            (employee_id, before.isoformat(timespec="minutes")),
        ).fetchall()
        for row in rows:
            event = self._event(row)
            if (before - event.ts) > timedelta(hours=lookback_hours):
                return None
            close = self.conn.execute(
                "SELECT 1 FROM events WHERE employee_id = ? AND kind = 'out' AND ts > ? LIMIT 1",
                (employee_id, event.ts.isoformat(timespec="minutes")),
            ).fetchone()
            if close is None:
                return event
        return None

    def today_events(self, employee_id: str, day: date) -> list[Event]:
        start = datetime.combine(day, datetime.min.time())
        return self.events_in_range(employee_id, start, start + timedelta(days=2))

    # -- leave ---------------------------------------------------------
    def add_leave(self, employee_id: str, day: date, note: str = "", message_id: str = "") -> bool:
        try:
            self.conn.execute(
                "INSERT INTO leaves (employee_id, day, note, message_id, created_at) VALUES (?, ?, ?, ?, ?)",
                (employee_id, day.isoformat(), note, message_id or None, datetime.now().isoformat(timespec="seconds")),
            )
        except sqlite3.IntegrityError:
            return False
        self.conn.commit()
        return True

    def leaves_in_month(self, employee_id: str, first: date, last: date) -> dict[date, str]:
        rows = self.conn.execute(
            "SELECT day, note FROM leaves WHERE employee_id = ? AND day >= ? AND day <= ?",
            (employee_id, first.isoformat(), last.isoformat()),
        ).fetchall()
        return {date.fromisoformat(row["day"]): (row["note"] or "") for row in rows}

    @staticmethod
    def _event(row: sqlite3.Row) -> Event:
        return Event(
            id=row["id"],
            employee_id=row["employee_id"],
            kind=row["kind"],
            ts=datetime.fromisoformat(row["ts"]),
            message_id=row["message_id"] or "",
            raw_text=row["raw_text"] or "",
        )
