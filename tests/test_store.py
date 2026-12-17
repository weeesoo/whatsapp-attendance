import os
import tempfile
import unittest
from datetime import date, datetime

from whatsapp_attendance.config import load_settings
from whatsapp_attendance.store import Store

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config", "company.json")


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "a.db"))
        self.settings = load_settings(CONFIG)
        self.store.sync_employees(self.settings)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_event_round_trip(self):
        event = self.store.add_event("emp-1", "in", datetime(2026, 11, 1, 9, 0), message_id="w1")
        self.assertIsNotNone(event)
        events = self.store.today_events("emp-1", date(2026, 11, 1))
        self.assertEqual(events[0].ts.hour, 9)

    def test_duplicate_message_id_is_ignored(self):
        self.store.add_event("emp-1", "in", datetime(2026, 11, 1, 9, 0), message_id="w1")
        second = self.store.add_event("emp-1", "in", datetime(2026, 11, 1, 9, 5), message_id="w1")
        self.assertIsNone(second)
        self.assertEqual(len(self.store.today_events("emp-1", date(2026, 11, 1))), 1)

    def test_events_without_a_message_id_are_not_deduplicated(self):
        self.store.add_event("emp-1", "in", datetime(2026, 11, 1, 9, 0))
        self.store.add_event("emp-1", "in", datetime(2026, 11, 1, 9, 0))
        self.assertEqual(len(self.store.today_events("emp-1", date(2026, 11, 1))), 2)

    def test_open_check_in(self):
        self.store.add_event("emp-1", "in", datetime(2026, 11, 1, 9, 0))
        open_event = self.store.last_open_check_in("emp-1", before=datetime(2026, 11, 1, 12, 0))
        self.assertIsNotNone(open_event)
        self.store.add_event("emp-1", "out", datetime(2026, 11, 1, 17, 0))
        self.assertIsNone(self.store.last_open_check_in("emp-1", before=datetime(2026, 11, 1, 18, 0)))

    def test_old_check_in_is_not_treated_as_open(self):
        self.store.add_event("emp-1", "in", datetime(2026, 11, 1, 9, 0))
        self.assertIsNone(self.store.last_open_check_in("emp-1", before=datetime(2026, 11, 3, 9, 0)))

    def test_leave_is_unique_per_day(self):
        self.assertTrue(self.store.add_leave("emp-1", date(2026, 11, 1), note="مريض"))
        self.assertFalse(self.store.add_leave("emp-1", date(2026, 11, 1)))
        self.assertEqual(self.store.leaves_in_month("emp-1", date(2026, 11, 1), date(2026, 11, 30)),
                         {date(2026, 11, 1): "مريض"})

    def test_has_message_covers_leaves(self):
        self.store.add_leave("emp-1", date(2026, 11, 1), message_id="w9")
        self.assertTrue(self.store.has_message("w9"))
        self.assertFalse(self.store.has_message("nope"))
        self.assertFalse(self.store.has_message(""))

    def test_sync_employees_is_idempotent(self):
        self.store.sync_employees(self.settings)
        self.store.sync_employees(self.settings)
        rows = self.store.conn.execute("SELECT count(*) FROM employees").fetchone()[0]
        self.assertEqual(rows, len(self.settings.employees))


if __name__ == "__main__":
    unittest.main()
