import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, datetime
from zoneinfo import ZoneInfo

from whatsapp_attendance.config import load_settings
from whatsapp_attendance.service import AttendanceService
from whatsapp_attendance.store import Store
from whatsapp_attendance.webhook import make_server

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config", "company.json")
TOKEN = "verify-me"
STAMP = int(datetime(2026, 11, 1, 9, 0, tzinfo=ZoneInfo("Africa/Cairo")).timestamp())


def payload(message_id="wamid.http.1", body="حاضر"):
    return {
        "entry": [{
            "changes": [{
                "value": {
                    "contacts": [{"wa_id": "201012345678", "profile": {"name": "محمد"}}],
                    "messages": [{
                        "from": "201012345678",
                        "id": message_id,
                        "timestamp": str(STAMP),
                        "type": "text",
                        "text": {"body": body},
                    }],
                }
            }]
        }]
    }


class WebhookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        settings = load_settings(CONFIG)
        self.store = Store(os.path.join(self.tmp.name, "a.db"))
        self.store.sync_employees(settings)
        self.service = AttendanceService(settings, self.store, today_fn=lambda: date(2026, 11, 5))
        self.sent = []
        self.server = make_server(
            self.service, port=0, verify_token=TOKEN,
            sender=lambda to, text: self.sent.append((to, text)),
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.close()
        self.tmp.cleanup()

    def get(self, token=TOKEN):
        url = (
            f"http://127.0.0.1:{self.port}/webhook"
            f"?hub.mode=subscribe&hub.verify_token={token}&hub.challenge=challenge-42"
        )
        return urllib.request.urlopen(url, timeout=5)

    def post(self, body):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/webhook",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        return urllib.request.urlopen(request, timeout=5)

    def test_verification_echoes_the_challenge(self):
        with self.get() as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.read().decode("utf-8"), "challenge-42")

    def test_wrong_token_is_forbidden(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.get(token="wrong")
        self.assertEqual(caught.exception.code, 403)

    def test_message_is_answered_and_stored(self):
        with self.post(payload()) as response:
            self.assertEqual(response.status, 200)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0][0], "201012345678")
        self.assertIn("محمد", self.sent[0][1])
        self.assertEqual(len(self.store.today_events("emp-1", date(2026, 11, 1))), 1)

    def test_retried_delivery_does_not_double_count(self):
        self.post(payload()).read()
        self.post(payload()).read()
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(len(self.store.today_events("emp-1", date(2026, 11, 1))), 1)

    def test_bad_json_is_rejected(self):
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/webhook",
            data=b"{not json",
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
