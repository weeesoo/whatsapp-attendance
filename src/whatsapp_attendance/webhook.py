"""The HTTP end of the WhatsApp Cloud API: verification and message delivery.

Meta calls ``GET`` once to verify the webhook (it must echo ``hub.challenge``
when the token matches) and then ``POST``s every message.  Replies go out
through the Graph API; the demo prints them instead, which is the only
difference between running here and running on a server.
"""
from __future__ import annotations

import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Callable

from .messages import parse_whatsapp_webhook
from .service import AttendanceService, Reply

Sender = Callable[[str, str], None]


def send_whatsapp_message(to: str, text: str, phone_number_id: str | None = None, token: str | None = None) -> int:
    """Send one text through the Graph API.  Needs WHATSAPP_TOKEN and WHATSAPP_PHONE_ID."""
    phone_number_id = phone_number_id or os.environ.get("WHATSAPP_PHONE_ID", "")
    token = token or os.environ.get("WHATSAPP_TOKEN", "")
    if not phone_number_id or not token:
        raise RuntimeError("محتاج WHATSAPP_PHONE_ID و WHATSAPP_TOKEN للإرسال الحقيقي")
    url = f"https://graph.facebook.com/v21.0/{phone_number_id}/messages"
    body = json.dumps(
        {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text}},
        ensure_ascii=False,
    ).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return response.status


def console_sender(to: str, text: str) -> None:
    print(f"→ {to}: {text}")


class WebhookHandler(BaseHTTPRequestHandler):
    service: AttendanceService | None = None
    verify_token: str = ""
    sender: Sender = staticmethod(console_sender)

    def log_message(self, format: str, *args) -> None:  # noqa: A002 - stdlib signature
        return  # keep the console for the conversation, not for access logs

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        from urllib.parse import parse_qs, urlparse

        query = parse_qs(urlparse(self.path).query)
        mode = (query.get("hub.mode") or [""])[0]
        token = (query.get("hub.verify_token") or [""])[0]
        challenge = (query.get("hub.challenge") or [""])[0]
        if mode == "subscribe" and token and token == self.verify_token:
            self._respond(200, challenge)
        else:
            self._respond(403, "forbidden")

    def do_POST(self) -> None:  # noqa: N802 - stdlib naming
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError:
            self._respond(400, "bad json")
            return

        service = self.service
        if service is None:
            self._respond(503, "no service")
            return

        from zoneinfo import ZoneInfo

        try:
            timezone = ZoneInfo(service.settings.company.timezone)
        except Exception:  # pragma: no cover - hosts without tzdata
            from datetime import timezone as fixed

            timezone = fixed.utc

        for message in parse_whatsapp_webhook(payload, timezone):
            reply: Reply | None = service.handle(message)
            if reply is not None:
                self.sender(message.wa_id, reply.text)
        self._respond(200, "ok")

    def _respond(self, status: int, body: str) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def make_server(service: AttendanceService, port: int = 8080, verify_token: str = "", sender: Sender | None = None) -> HTTPServer:
    handler = type(
        "BoundWebhookHandler",
        (WebhookHandler,),
        {
            "service": service,
            "verify_token": verify_token,
            "sender": staticmethod(sender or console_sender),
        },
    )
    return HTTPServer(("0.0.0.0", port), handler)
