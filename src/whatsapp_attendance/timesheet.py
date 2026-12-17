"""Turn raw check-in/out events into a month of attendance.

The arithmetic that matters to a small business: how late someone was against
their own shift, how much they worked, how much overtime is payable, and which
days are absences.  Every number is minutes; money is the accountant's job.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from .arabic import day_key, month_range, shift_window, status_label
from .config import Employee, Settings, Shift
from .store import Event, Store

PRESENT = "present"
LATE = "late"
ABSENT = "absent"
LEAVE = "leave"
REST = "rest"
MISSING_OUT = "missing_out"


@dataclass
class DayRow:
    employee_id: str
    employee_name: str
    day: date
    shift_name: str
    status: str
    check_in: datetime | None = None
    check_out: datetime | None = None
    worked_minutes: int = 0
    late_minutes: int = 0
    early_leave_minutes: int = 0
    overtime_minutes: int = 0
    note: str = ""

    @property
    def status_ar(self) -> str:
        return status_label(self.status)

    @property
    def counted(self) -> bool:
        return self.status in (PRESENT, LATE, MISSING_OUT)


@dataclass
class EmployeeSummary:
    employee_id: str
    name: str
    role: str
    shift_name: str
    expected_days: int = 0
    days_worked: int = 0
    days_late: int = 0
    days_absent: int = 0
    days_leave: int = 0
    late_minutes: int = 0
    early_leave_minutes: int = 0
    overtime_minutes: int = 0
    worked_minutes: int = 0

    @property
    def average_worked_minutes(self) -> int:
        return int(self.worked_minutes / self.days_worked) if self.days_worked else 0


@dataclass
class Timesheet:
    year: int
    month: int
    company_name: str
    rows: list[DayRow] = field(default_factory=list)
    summaries: list[EmployeeSummary] = field(default_factory=list)
    generated_at: datetime = field(default_factory=datetime.now)

    def rows_for(self, employee_id: str) -> list[DayRow]:
        return [row for row in self.rows if row.employee_id == employee_id]

    def summary_for(self, employee_id: str) -> EmployeeSummary | None:
        for summary in self.summaries:
            if summary.employee_id == employee_id:
                return summary
        return None


def _minutes(value: timedelta) -> int:
    return int(value.total_seconds() // 60)


def _round_down(value: int, step: int) -> int:
    if step <= 0:
        return value
    return (value // step) * step


def build_day_row(
    settings: Settings,
    employee: Employee,
    shift: Shift,
    day: date,
    store: Store,
    leaves: dict[date, str],
    today: date,
) -> DayRow:
    window_start, window_end = shift_window(day, shift.start, shift.end, shift.overnight)
    events: list[Event] = store.events_in_range(
        employee.id, datetime.combine(day, time(0, 0)), window_end + timedelta(hours=6)
    )
    ins = [e for e in events if e.is_in and e.ts.date() == day]
    first_in = min(ins, key=lambda e: e.ts) if ins else None
    check_out = None
    if first_in is not None:
        outs = [e for e in events if e.is_out and e.ts > first_in.ts]
        check_out = min(outs, key=lambda e: e.ts) if outs else None

    workday = shift.works_on(day_key(day))
    on_leave = day in leaves
    row = DayRow(
        employee_id=employee.id,
        employee_name=employee.name,
        day=day,
        shift_name=shift.name_ar,
        status=PRESENT,
        check_in=first_in.ts if first_in else None,
        check_out=check_out.ts if check_out else None,
    )

    if first_in is None:
        if on_leave:
            row.status = LEAVE
            row.note = leaves.get(day, "")
        elif workday:
            row.status = ABSENT
        else:
            row.status = REST
        return row

    if not workday:
        row.note = "شغل في يوم راحة"

    grace = timedelta(minutes=shift.grace_minutes)
    if first_in.ts > window_start + grace:
        row.late_minutes = _round_down(
            _minutes(first_in.ts - (window_start + grace)), settings.policy.round_late_to_minutes
        )
    if check_out is not None and settings.policy.count_early_leave and check_out.ts < window_end:
        row.early_leave_minutes = _minutes(window_end - check_out.ts)
    if check_out is not None:
        worked = _minutes(check_out.ts - first_in.ts) - shift.break_minutes
        row.worked_minutes = max(0, worked)
        overtime = _minutes(check_out.ts - window_end)
        if overtime >= settings.policy.overtime_min_daily_minutes:
            row.overtime_minutes = _round_down(overtime, settings.policy.overtime_rounding_minutes)
    else:
        if day < today:
            row.status = MISSING_OUT
            row.note = (row.note + " · " if row.note else "") + "مفيش تسجيل انصراف"
        else:
            row.note = (row.note + " · " if row.note else "") + "الوردية لسه مفتوحة"

    if row.status == PRESENT and row.late_minutes > 0:
        row.status = LATE
    return row


def build_timesheet(
    settings: Settings,
    store: Store,
    year: int,
    month: int,
    today: date | None = None,
) -> Timesheet:
    today = today or date.today()
    first, last = month_range(year, month)
    sheet = Timesheet(year=year, month=month, company_name=settings.company.name_ar)

    for employee in settings.active_employees:
        shift = settings.shift(employee.shift_id)
        leaves = store.leaves_in_month(employee.id, first, last)
        summary = EmployeeSummary(
            employee_id=employee.id,
            name=employee.name,
            role=employee.role,
            shift_name=shift.name_ar,
        )
        day = first
        while day <= last:
            row = build_day_row(settings, employee, shift, day, store, leaves, today)
            sheet.rows.append(row)
            if shift.works_on(day_key(day)):
                summary.expected_days += 1
            if row.counted:
                summary.days_worked += 1
                summary.worked_minutes += row.worked_minutes
                summary.late_minutes += row.late_minutes
                summary.early_leave_minutes += row.early_leave_minutes
                summary.overtime_minutes += row.overtime_minutes
                if row.late_minutes:
                    summary.days_late += 1
            elif row.status == ABSENT:
                summary.days_absent += 1
            elif row.status == LEAVE:
                summary.days_leave += 1
            day += timedelta(days=1)
        sheet.summaries.append(summary)
    return sheet
