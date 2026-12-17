import unittest
from datetime import datetime, time
from zoneinfo import ZoneInfo

from whatsapp_attendance.messages import (
    CHECK_IN, CHECK_OUT, HELP, LEAVE, QUERY, UNKNOWN, classify, parse_time_override,
    parse_whatsapp_webhook,
)


class ClassifyTests(unittest.TestCase):
    def test_check_in_variants(self):
        for text in ("حاضر", "جيت", "بدأت", "وصلت الشغل", "اتشيكت", "check in"):
            self.assertEqual(classify(text), CHECK_IN, text)

    def test_check_out_variants(self):
        for text in ("مشيت", "خلصت", "انصراف", "خرجت", "روحت", "check out"):
            self.assertEqual(classify(text), CHECK_OUT, text)

    def test_leave_and_query_and_help(self):
        self.assertEqual(classify("أجازة النهاردة عشان مريض"), LEAVE)
        self.assertEqual(classify("رصيدي كام؟"), QUERY)
        self.assertEqual(classify("مساعدة"), HELP)

    def test_greeting_is_not_a_check_in(self):
        self.assertEqual(classify("صباح الخير"), UNKNOWN)

    def test_empty_and_rubbish(self):
        self.assertEqual(classify(""), UNKNOWN)
        self.assertEqual(classify("تمام شكرا"), UNKNOWN)


class TimeOverrideTests(unittest.TestCase):
    def test_explicit_clock(self):
        self.assertEqual(parse_time_override("مشيت 6:30"), time(6, 30))
        self.assertEqual(parse_time_override("حاضر الساعة ٩:٠٥"), time(9, 5))

    def test_hour_only(self):
        self.assertEqual(parse_time_override("وصلت الساعة 8"), time(8, 0))

    def test_no_time(self):
        self.assertIsNone(parse_time_override("حاضر"))


class WebhookParsingTests(unittest.TestCase):
    def payload(self, body="حاضر", message_type="text", timestamp="1762000000"):
        return {
            "entry": [{
                "changes": [{
                    "value": {
                        "contacts": [{"wa_id": "201012345678", "profile": {"name": "محمد"}}],
                        "messages": [{
                            "from": "201012345678",
                            "id": "wamid.1",
                            "timestamp": timestamp,
                            "type": message_type,
                            "text": {"body": body},
                        }],
                    }
                }]
            }]
        }

    def test_reads_one_text_message(self):
        messages = parse_whatsapp_webhook(self.payload(), ZoneInfo("Africa/Cairo"))
        self.assertEqual(len(messages), 1)
        message = messages[0]
        self.assertEqual(message.wa_id, "201012345678")
        self.assertEqual(message.kind, CHECK_IN)
        self.assertEqual(message.profile_name, "محمد")
        self.assertIsInstance(message.sent_at, datetime)

    def test_ignores_non_text_messages(self):
        self.assertEqual(parse_whatsapp_webhook(self.payload(message_type="image"), ZoneInfo("Africa/Cairo")), [])

    def test_empty_payload(self):
        self.assertEqual(parse_whatsapp_webhook({}, ZoneInfo("Africa/Cairo")), [])


if __name__ == "__main__":
    unittest.main()
