import os
import tempfile
import unittest
from datetime import date, datetime

from whatsapp_attendance.config import load_settings
from whatsapp_attendance.messages import Incoming, classify, parse_time_override
from whatsapp_attendance.service import AttendanceService
from whatsapp_attendance.store import Store

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config", "company.json")
MOHAMED = "+201012345678"
HASSAN = "+201011122233"


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = load_settings(CONFIG)
        self.store = Store(os.path.join(self.tmp.name, "attendance.db"))
        self.store.sync_employees(self.settings)
        self.service = AttendanceService(self.settings, self.store, today_fn=lambda: date(2026, 11, 5))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def send(self, text, when, phone=MOHAMED, message_id=None):
        incoming = Incoming(
            wa_id=phone,
            text=text,
            sent_at=datetime.fromisoformat(when),
            message_id=message_id or f"msg-{text}-{when}",
            kind=classify(text),
            time_override=parse_time_override(text),
        )
        return self.service.handle(incoming)

    def test_on_time_check_in(self):
        reply = self.send("حاضر", "2026-11-01T09:00")
        self.assertEqual(reply.kind, "check_in")
        self.assertIn("في الميعاد", reply.text)
        self.assertIn("محمد", reply.text)

    def test_early_check_in_is_named(self):
        reply = self.send("جيت", "2026-11-01T08:45")
        self.assertIn("قبل الميعاد", reply.text)

    def test_late_check_in_counts_from_the_grace_period(self):
        reply = self.send("حاضر", "2026-11-01T09:25")
        self.assertIn("متأخر ١٥ دقيقة", reply.text)

    def test_within_grace_is_not_late(self):
        reply = self.send("حاضر", "2026-11-01T09:08")
        self.assertIn("في الميعاد", reply.text)

    def test_double_check_in_is_refused(self):
        self.send("حاضر", "2026-11-01T09:00")
        reply = self.send("حاضر", "2026-11-01T09:30")
        self.assertEqual(reply.kind, "already_in")
        self.assertIn("مسجل حضور بالفعل", reply.text)

    def test_check_out_without_check_in(self):
        reply = self.send("مشيت", "2026-11-01T17:00")
        self.assertEqual(reply.kind, "no_check_in")

    def test_check_out_reports_hours_and_overtime(self):
        self.send("حاضر", "2026-11-01T09:00")
        reply = self.send("مشيت", "2026-11-01T17:40")
        self.assertEqual(reply.kind, "check_out")
        self.assertIn("٨ س", reply.text)
        self.assertIn("إضافي", reply.text)

    def test_overnight_check_out_belongs_to_the_previous_day(self):
        self.send("حاضر", "2026-11-01T22:00", phone=HASSAN)
        reply = self.send("مشيت", "2026-11-02T06:10", phone=HASSAN)
        self.assertEqual(reply.kind, "check_out")
        self.assertIn("٨ س", reply.text)

    def test_duplicate_webhook_delivery_is_silent(self):
        first = self.send("حاضر", "2026-11-01T09:00", message_id="wamid.same")
        self.assertIsNotNone(first)
        second = self.send("حاضر", "2026-11-01T09:00", message_id="wamid.same")
        self.assertIsNone(second)

    def test_unknown_number_gets_the_manager_number(self):
        reply = self.send("حاضر", "2026-11-01T09:00", phone="+201099999999")
        self.assertEqual(reply.kind, "unknown_number")
        self.assertIn(self.settings.company.manager_phone, reply.text)

    def test_leave_is_recorded_once(self):
        first = self.send("أجازة النهاردة", "2026-11-01T08:00")
        self.assertIn("سجلت أجازة", first.text)
        second = self.send("أجازة تاني", "2026-11-01T09:00")
        self.assertIn("مسجلة بالفعل", second.text)

    def test_query_returns_the_month_summary(self):
        self.send("حاضر", "2026-11-01T09:00")
        self.send("مشيت", "2026-11-01T17:00")
        reply = self.send("رصيدي كام؟", "2026-11-02T10:00")
        self.assertEqual(reply.kind, "query")
        self.assertIn("الشهر ده", reply.text)

    def test_unclear_message_asks_again(self):
        reply = self.send("تمام", "2026-11-01T09:00")
        self.assertEqual(reply.kind, "unclear")
        self.assertIn("حاضر", reply.text)

    def test_explicit_time_in_the_message_wins(self):
        self.send("حاضر الساعة 8:50", "2026-11-01T09:40")
        events = self.store.today_events("emp-1", date(2026, 11, 1))
        self.assertEqual(events[0].ts.strftime("%H:%M"), "08:50")


if __name__ == "__main__":
    unittest.main()
