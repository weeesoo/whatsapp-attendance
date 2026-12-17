import os
import tempfile
import unittest
from datetime import date, datetime, time

from whatsapp_attendance.config import Company, Employee, Policy, Settings, Shift
from whatsapp_attendance.store import Store
from whatsapp_attendance.timesheet import ABSENT, LEAVE, LATE, MISSING_OUT, PRESENT, REST, build_timesheet

MORNING = Shift("m", "صباحي", time(9, 0), time(17, 0), 30, 10, ("sun", "mon", "tue", "wed", "thu"))
NIGHT = Shift("n", "ليلي", time(22, 0), time(6, 0), 0, 10, ("sun", "mon", "tue", "wed", "thu"), overnight=True)


def settings_with(shift=MORNING) -> Settings:
    return Settings(
        company=Company("ورشة", "Africa/Cairo", "+201000000000", "+201000000001"),
        policy=Policy(),
        shifts={shift.id: shift},
        employees=[Employee("e1", "محمد سيد", "+201012345678", "نجار", shift.id)],
    )


class TimesheetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "a.db"))
        self.settings = settings_with()
        self.store.sync_employees(self.settings)
        self.today = date(2026, 12, 1)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def event(self, kind, when):
        self.store.add_event("e1", kind, datetime.fromisoformat(when))

    def row(self, day, settings=None, today=None):
        sheet = build_timesheet(settings or self.settings, self.store, 2026, 11, today=today or self.today)
        return [r for r in sheet.rows_for("e1") if r.day == day][0]

    def test_on_time_day(self):
        self.event("in", "2026-11-01T09:00")
        self.event("out", "2026-11-01T17:00")
        row = self.row(date(2026, 11, 1))
        self.assertEqual(row.status, PRESENT)
        self.assertEqual(row.late_minutes, 0)
        self.assertEqual(row.worked_minutes, 450)   # 8h minus the 30 minute break

    def test_late_after_grace(self):
        self.event("in", "2026-11-01T09:20")
        self.event("out", "2026-11-01T17:00")
        row = self.row(date(2026, 11, 1))
        self.assertEqual(row.status, LATE)
        self.assertEqual(row.late_minutes, 10)

    def test_overtime_is_rounded_down_to_fifteen_minutes(self):
        self.event("in", "2026-11-01T09:00")
        self.event("out", "2026-11-01T17:52")
        self.assertEqual(self.row(date(2026, 11, 1)).overtime_minutes, 45)

    def test_short_overtime_is_not_paid(self):
        self.event("in", "2026-11-01T09:00")
        self.event("out", "2026-11-01T17:20")
        self.assertEqual(self.row(date(2026, 11, 1)).overtime_minutes, 0)

    def test_early_leave(self):
        self.event("in", "2026-11-01T09:00")
        self.event("out", "2026-11-01T16:30")
        self.assertEqual(self.row(date(2026, 11, 1)).early_leave_minutes, 30)

    def test_missing_check_out_is_flagged(self):
        self.event("in", "2026-11-01T09:00")
        row = self.row(date(2026, 11, 1))
        self.assertEqual(row.status, MISSING_OUT)
        self.assertIn("انصراف", row.note)

    def test_absent_workday(self):
        self.assertEqual(self.row(date(2026, 11, 1)).status, ABSENT)

    def test_friday_is_a_rest_day(self):
        self.assertEqual(self.row(date(2026, 11, 6)).status, REST)

    def test_leave_day(self):
        self.store.add_leave("e1", date(2026, 11, 1), note="مريض")
        row = self.row(date(2026, 11, 1))
        self.assertEqual(row.status, LEAVE)
        self.assertEqual(row.note, "مريض")

    def test_work_on_a_rest_day_is_noted(self):
        self.event("in", "2026-11-06T09:00")
        self.event("out", "2026-11-06T13:00")
        row = self.row(date(2026, 11, 6))
        self.assertEqual(row.status, PRESENT)
        self.assertIn("يوم راحة", row.note)

    def test_overnight_shift_counts_until_the_next_morning(self):
        settings = settings_with(NIGHT)
        self.store.sync_employees(settings)
        self.event("in", "2026-11-01T22:05")
        self.event("out", "2026-11-02T06:10")
        row = self.row(date(2026, 11, 1), settings=settings)
        self.assertEqual(row.worked_minutes, 485)
        self.assertEqual(row.late_minutes, 0)
        self.assertEqual(row.overtime_minutes, 0)

    def test_monthly_summary_adds_up(self):
        self.event("in", "2026-11-01T09:00")
        self.event("out", "2026-11-01T17:40")   # 30 minutes overtime
        self.event("in", "2026-11-02T09:25")
        self.event("out", "2026-11-02T17:00")   # 15 minutes late
        self.store.add_leave("e1", date(2026, 11, 3))
        sheet = build_timesheet(self.settings, self.store, 2026, 11, today=self.today)
        summary = sheet.summary_for("e1")
        self.assertEqual(summary.expected_days, 22)   # Sun-Thu in November 2026
        self.assertEqual(summary.days_worked, 2)
        self.assertEqual(summary.days_late, 1)
        self.assertEqual(summary.late_minutes, 15)
        self.assertEqual(summary.overtime_minutes, 30)
        self.assertEqual(summary.days_leave, 1)
        self.assertEqual(summary.days_absent, 19)


if __name__ == "__main__":
    unittest.main()
