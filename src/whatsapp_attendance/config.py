"""Company profile: shifts, staff, and the lateness policy."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import time
from pathlib import Path


class ConfigError(ValueError):
    pass


def phone_key(value: str) -> str:
    """Compare phone numbers the way WhatsApp reports them (+20...) and staff type them (01...)."""
    digits = re.sub(r"\D", "", value or "")
    if digits.startswith("20"):
        digits = "0" + digits[2:]
    elif digits and not digits.startswith("0"):
        digits = "0" + digits
    return digits


def _parse_time(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


@dataclass(frozen=True)
class Shift:
    id: str
    name_ar: str
    start: time
    end: time
    break_minutes: int
    grace_minutes: int
    days: tuple[str, ...]
    overnight: bool = False

    @property
    def span_minutes(self) -> int:
        start = self.start.hour * 60 + self.start.minute
        end = self.end.hour * 60 + self.end.minute
        if self.overnight or end <= start:
            end += 24 * 60
        return end - start

    def works_on(self, day_key: str) -> bool:
        return day_key in self.days


@dataclass(frozen=True)
class Employee:
    id: str
    name: str
    phone: str
    role: str
    shift_id: str
    active: bool = True


@dataclass(frozen=True)
class Policy:
    grace_minutes: int = 10
    overtime_rounding_minutes: int = 15
    overtime_min_daily_minutes: int = 30
    count_early_leave: bool = True
    round_late_to_minutes: int = 1


@dataclass(frozen=True)
class Company:
    name_ar: str
    timezone: str
    whatsapp_number: str
    manager_phone: str


@dataclass
class Settings:
    company: Company
    policy: Policy
    shifts: dict[str, Shift]
    employees: list[Employee]

    def shift(self, shift_id: str) -> Shift:
        try:
            return self.shifts[shift_id]
        except KeyError as exc:
            raise ConfigError(f"وردية غير معروفة: {shift_id}") from exc

    def employee_by_phone(self, phone: str) -> Employee | None:
        key = phone_key(phone)
        for employee in self.employees:
            if employee.active and phone_key(employee.phone) == key:
                return employee
        return None

    def employee(self, employee_id: str) -> Employee:
        for employee in self.employees:
            if employee.id == employee_id:
                return employee
        raise ConfigError(f"موظف غير معروف: {employee_id}")

    @property
    def active_employees(self) -> list[Employee]:
        return [e for e in self.employees if e.active]


def load_settings(path: str | Path) -> Settings:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    company_raw = raw.get("company", {})
    company = Company(
        name_ar=company_raw.get("name_ar", "الشركة"),
        timezone=company_raw.get("timezone", "Africa/Cairo"),
        whatsapp_number=company_raw.get("whatsapp_number", ""),
        manager_phone=company_raw.get("manager_phone", ""),
    )
    policy_raw = raw.get("policy", {})
    policy = Policy(
        grace_minutes=int(policy_raw.get("grace_minutes", 10)),
        overtime_rounding_minutes=int(policy_raw.get("overtime_rounding_minutes", 15)),
        overtime_min_daily_minutes=int(policy_raw.get("overtime_min_daily_minutes", 30)),
        count_early_leave=bool(policy_raw.get("count_early_leave", True)),
        round_late_to_minutes=max(1, int(policy_raw.get("round_late_to_minutes", 1))),
    )

    shifts: dict[str, Shift] = {}
    for entry in raw.get("shifts", []):
        shift = Shift(
            id=entry["id"],
            name_ar=entry.get("name_ar", entry["id"]),
            start=_parse_time(entry["start"]),
            end=_parse_time(entry["end"]),
            break_minutes=int(entry.get("break_minutes", 0)),
            grace_minutes=int(entry.get("grace_minutes", policy.grace_minutes)),
            days=tuple(entry.get("days", ["sun", "mon", "tue", "wed", "thu"])),
            overnight=bool(entry.get("overnight", False)),
        )
        if shift.id in shifts:
            raise ConfigError(f"وردية مكررة: {shift.id}")
        shifts[shift.id] = shift
    if not shifts:
        raise ConfigError("مفيش ورديات في ملف الإعدادات")

    employees: list[Employee] = []
    seen_phones: set[str] = set()
    for entry in raw.get("employees", []):
        employee = Employee(
            id=entry["id"],
            name=entry["name"],
            phone=entry["phone"],
            role=entry.get("role", ""),
            shift_id=entry["shift_id"],
            active=bool(entry.get("active", True)),
        )
        if employee.shift_id not in shifts:
            raise ConfigError(f"{employee.name}: وردية غير معروفة ({employee.shift_id})")
        key = phone_key(employee.phone)
        if key in seen_phones:
            raise ConfigError(f"رقم مكرر بين الموظفين: {employee.phone}")
        seen_phones.add(key)
        employees.append(employee)
    if not employees:
        raise ConfigError("مفيش موظفين في ملف الإعدادات")
    return Settings(company=company, policy=policy, shifts=shifts, employees=employees)
