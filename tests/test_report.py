import csv
import json
import os
import tempfile
import unittest
from datetime import date, datetime, time

from whatsapp_attendance.config import Company, Employee, Policy, Settings, Shift
from whatsapp_attendance.report import render_markdown, write_csv, write_json
from whatsapp_attendance.store import Store
from whatsapp_attendance.timesheet import build_timesheet


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "a.db"))
        shift = Shift("m", "صباحي", time(9, 0), time(17, 0), 30, 10, ("sun", "mon", "tue", "wed", "thu"))
        self.settings = Settings(
            company=Company("ورشة النور", "Africa/Cairo", "+201000000000", "+201000000001"),
            policy=Policy(),
            shifts={"m": shift},
            employees=[Employee("e1", "محمد سيد", "+201012345678", "نجار", "m")],
        )
        self.store.sync_employees(self.settings)
        self.store.add_event("e1", "in", datetime(2026, 11, 1, 9, 20))
        self.store.add_event("e1", "out", datetime(2026, 11, 1, 17, 45))
        self.sheet = build_timesheet(self.settings, self.store, 2026, 11, today=date(2026, 12, 1))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_markdown_structure(self):
        text = render_markdown(self.sheet)
        self.assertIn("# كشف حضور نوفمبر ٢٠٢٦", text)
        self.assertIn("## الملخص", text)
        self.assertIn("## التفاصيل", text)
        self.assertIn("## طريقة الحساب", text)
        self.assertIn("محمد سيد", text)
        self.assertIn("متأخر", text)

    def test_markdown_hides_rest_days(self):
        text = render_markdown(self.sheet)
        self.assertNotIn("| الجمعة |", text)

    def test_csv_has_a_bom_and_one_row_per_workday(self):
        path = write_csv(os.path.join(self.tmp.name, "sheet.csv"), self.sheet)
        self.assertTrue(open(path, "rb").read().startswith(b"\xef\xbb\xbf"))
        with open(path, encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))
        # Every Sun-Thu day of November, absences included: payroll needs them.
        self.assertEqual(len(rows), 22)
        worked = [row for row in rows if row["status"] == "late"]
        self.assertEqual(len(worked), 1)
        self.assertEqual(worked[0]["employee"], "محمد سيد")
        self.assertEqual(worked[0]["late_minutes"], "10")
        self.assertEqual(worked[0]["overtime_minutes"], "45")

    def test_json_payload(self):
        path = write_json(os.path.join(self.tmp.name, "sheet.json"), self.sheet)
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["month"], "2026-11")
        self.assertEqual(payload["summaries"][0]["name"], "محمد سيد")
        self.assertEqual(payload["summaries"][0]["late_minutes"], 10)
        self.assertEqual(len(payload["days"]), 22)
        self.assertEqual(sum(1 for day in payload["days"] if day["status"] == "absent"), 21)


if __name__ == "__main__":
    unittest.main()
