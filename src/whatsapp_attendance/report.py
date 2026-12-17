"""The monthly timesheet: Markdown for the manager, CSV for payroll, JSON for anything else."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .arabic import (
    AR_MONTHS, arabic_digits, day_key, format_clock, format_duration, format_hours, status_label,
)
from .timesheet import REST, Timesheet


def month_title(sheet: Timesheet) -> str:
    return f"{AR_MONTHS[sheet.month]} {arabic_digits(sheet.year)}"


def render_markdown(sheet: Timesheet) -> str:
    lines: list[str] = []
    add = lines.append
    add(f"# كشف حضور {month_title(sheet)} — {sheet.company_name}")
    add("")
    add(
        f"**عدد الموظفين:** {arabic_digits(len(sheet.summaries))} · "
        f"**تاريخ التقرير:** {sheet.generated_at:%Y-%m-%d %H:%M}"
    )
    add("")

    add("## الملخص")
    add("")
    add("| الموظف | الوظيفة | الوردية | أيام العمل | أيام التأخير | غياب | أجازات | إجمالي التأخير | إجمالي الإضافي | ساعات العمل |")
    add("|---|---|---|---|---|---|---|---|---|---|")
    for summary in sheet.summaries:
        add(
            f"| {summary.name} | {summary.role} | {summary.shift_name} | "
            f"{arabic_digits(summary.days_worked)} من {arabic_digits(summary.expected_days)} | "
            f"{arabic_digits(summary.days_late)} | {arabic_digits(summary.days_absent)} | "
            f"{arabic_digits(summary.days_leave)} | {format_duration(summary.late_minutes)} | "
            f"{format_duration(summary.overtime_minutes)} | {format_hours(summary.worked_minutes)} |"
        )
    add("")

    add("## التفاصيل")
    add("")
    for summary in sheet.summaries:
        rows = [row for row in sheet.rows_for(summary.employee_id) if row.status != REST or row.check_in]
        add(f"### {summary.name} — {summary.role} · {summary.shift_name}")
        add("")
        add("| اليوم | التاريخ | حضور | انصراف | ساعات | تأخير | إضافي | الحالة |")
        add("|---|---|---|---|---|---|---|---|")
        for row in rows:
            add(
                f"| {format_weekday(row.day)} | {arabic_digits(row.day.day)} | "
                f"{format_clock(row.check_in)} | {format_clock(row.check_out)} | "
                f"{format_hours(row.worked_minutes) if row.check_out else '—'} | "
                f"{format_duration(row.late_minutes) if row.late_minutes else '—'} | "
                f"{format_duration(row.overtime_minutes) if row.overtime_minutes else '—'} | "
                f"{status_label(row.status)}"
                + (f" ({row.note})" if row.note else "")
                + " |"
            )
        add("")

    add("## طريقة الحساب")
    add("")
    add("- التأخير بيتحسب بعد سماح الوردية، والإضافي بيتحسب بعد نهاية الوردية ويتربّط لأقرب ١٥ دقيقة.")
    add("- الإضافي أقل من ٣٠ دقيقة في اليوم مبيتحسبش.")
    add("- يوم الشغل من غير أي رسالة بيتحسب غياب، والرسالة اللي فيها «أجازة» بتتحول لأجازة.")
    add("- يوم من غير تسجيل انصراف بيتحسب «ناقص انصراف» وبيتعرض على المدير يظبطه.")
    add("")
    return "\n".join(lines)


def format_weekday(day) -> str:
    from .arabic import AR_DAYS

    return AR_DAYS[day_key(day)]


def write_csv(path: str | Path, sheet: Timesheet) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "employee", "role", "shift", "date", "weekday", "status",
                "check_in", "check_out", "worked_hours", "late_minutes",
                "early_leave_minutes", "overtime_minutes", "note",
            ]
        )
        for row in sheet.rows:
            if row.status == REST and not row.check_in:
                continue
            writer.writerow(
                [
                    row.employee_name,
                    _role_of(sheet, row.employee_id),
                    row.shift_name,
                    row.day.isoformat(),
                    format_weekday(row.day),
                    row.status,
                    row.check_in.strftime("%H:%M") if row.check_in else "",
                    row.check_out.strftime("%H:%M") if row.check_out else "",
                    f"{row.worked_minutes / 60:.2f}",
                    row.late_minutes,
                    row.early_leave_minutes,
                    row.overtime_minutes,
                    row.note,
                ]
            )
    return path


def _role_of(sheet: Timesheet, employee_id: str) -> str:
    summary = sheet.summary_for(employee_id)
    return summary.role if summary else ""


def write_json(path: str | Path, sheet: Timesheet) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "company": sheet.company_name,
        "month": f"{sheet.year:04d}-{sheet.month:02d}",
        "generated_at": sheet.generated_at.isoformat(timespec="seconds"),
        "summaries": [
            {
                "employee_id": s.employee_id,
                "name": s.name,
                "role": s.role,
                "shift": s.shift_name,
                "expected_days": s.expected_days,
                "days_worked": s.days_worked,
                "days_late": s.days_late,
                "days_absent": s.days_absent,
                "days_leave": s.days_leave,
                "late_minutes": s.late_minutes,
                "early_leave_minutes": s.early_leave_minutes,
                "overtime_minutes": s.overtime_minutes,
                "worked_minutes": s.worked_minutes,
            }
            for s in sheet.summaries
        ],
        "days": [
            {
                "employee_id": row.employee_id,
                "employee": row.employee_name,
                "date": row.day.isoformat(),
                "status": row.status,
                "check_in": row.check_in.strftime("%H:%M") if row.check_in else None,
                "check_out": row.check_out.strftime("%H:%M") if row.check_out else None,
                "worked_minutes": row.worked_minutes,
                "late_minutes": row.late_minutes,
                "early_leave_minutes": row.early_leave_minutes,
                "overtime_minutes": row.overtime_minutes,
                "note": row.note,
            }
            for row in sheet.rows
            if row.status != REST or row.check_in
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
