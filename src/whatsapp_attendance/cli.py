"""Command line: demo (replay a month), webhook (serve WhatsApp), timesheet, test."""
from __future__ import annotations

import argparse
import json
import os
import sys
import unittest
from datetime import date, datetime
from pathlib import Path

from .arabic import arabic_digits, format_duration, format_hours, parse_month
from .config import ConfigError, load_settings
from .messages import Incoming, classify, parse_time_override
from .report import month_title, render_markdown, write_csv, write_json
from .service import AttendanceService
from .store import Store
from .timesheet import build_timesheet

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "config" / "company.json"
DEMO_MESSAGES = ROOT / "data" / "demo_messages.jsonl"
OUT = ROOT / "out"
DEMO_MONTH = "2026-11"


def _reset(path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(path) + suffix)
        if candidate.exists():
            candidate.unlink()


def _print_summary(sheet) -> None:
    print(f"\n=== كشف {month_title(sheet)} — {sheet.company_name} ===")
    header = ("الموظف", "الوردية", "حضور", "تأخير", "غياب", "أجازة", "إجمالي التأخير", "إضافي", "ساعات")
    widths = (14, 18, 8, 8, 7, 8, 14, 10, 8)
    print("  ".join(title.ljust(width) for title, width in zip(header, widths)))
    print("  ".join("-" * width for width in widths))
    for summary in sheet.summaries:
        row = (
            summary.name,
            summary.shift_name,
            f"{arabic_digits(summary.days_worked)}/{arabic_digits(summary.expected_days)}",
            arabic_digits(summary.days_late),
            arabic_digits(summary.days_absent),
            arabic_digits(summary.days_leave),
            format_duration(summary.late_minutes),
            format_duration(summary.overtime_minutes),
            format_hours(summary.worked_minutes),
        )
        print("  ".join(str(cell).ljust(width) for cell, width in zip(row, widths)))


def cmd_demo(args: argparse.Namespace) -> int:
    settings = load_settings(args.config or DEFAULT_CONFIG)
    OUT.mkdir(exist_ok=True)
    db_path = OUT / "attendance.db"
    if not args.keep:
        _reset(db_path)
    store = Store(db_path)
    store.sync_employees(settings)
    service = AttendanceService(settings, store)

    messages = [
        json.loads(line)
        for line in (args.messages or DEMO_MESSAGES).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not messages:
        print("ملف الرسائل فاضي. شغّل scripts/generate_demo_month.py الأول.", file=sys.stderr)
        store.close()
        return 2
    if not args.quiet:
        print("=== المحادثات على واتساب ===")
    replies = 0
    for entry in messages:
        incoming = Incoming(
            wa_id=entry["wa_id"],
            text=entry["text"],
            sent_at=datetime.fromisoformat(entry["at"]),
            message_id=entry.get("id", ""),
            kind=classify(entry["text"]),
            time_override=parse_time_override(entry["text"]),
        )
        reply = service.handle(incoming)
        employee = settings.employee_by_phone(entry["wa_id"])
        who = employee.name if employee else entry["wa_id"]
        if not args.quiet:
            print(f"{entry['at'][:10]} {entry['at'][11:]}  {who}: {entry['text']}")
        if reply is not None:
            replies += 1
            if not args.quiet:
                print(f"                       ↳ {reply.text}")
    print(f"\nرسائل: {arabic_digits(len(messages))} · ردود: {arabic_digits(replies)}")

    year, month = parse_month(args.month or DEMO_MONTH)
    sheet = build_timesheet(settings, store, year, month, today=date(year, month, 28))
    _print_summary(sheet)

    md_path = OUT / "timesheet.md"
    csv_path = OUT / "timesheet.csv"
    json_path = OUT / "timesheet.json"
    md_path.write_text(render_markdown(sheet), encoding="utf-8")
    write_csv(csv_path, sheet)
    write_json(json_path, sheet)
    print(f"\nالكشف: {md_path}\nCSV: {csv_path}\nJSON: {json_path}\nقاعدة البيانات: {db_path}")
    store.close()
    return 0


def cmd_timesheet(args: argparse.Namespace) -> int:
    settings = load_settings(args.config or DEFAULT_CONFIG)
    store = Store(args.db or OUT / "attendance.db")
    store.sync_employees(settings)
    year, month = parse_month(args.month)
    sheet = build_timesheet(settings, store, year, month)
    _print_summary(sheet)
    out_dir = Path(args.out or OUT)
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "timesheet.md"
    md_path.write_text(render_markdown(sheet), encoding="utf-8")
    write_csv(out_dir / "timesheet.csv", sheet)
    write_json(out_dir / "timesheet.json", sheet)
    print(f"\nالكشف: {md_path}")
    store.close()
    return 0


def cmd_webhook(args: argparse.Namespace) -> int:
    from .webhook import make_server, send_whatsapp_message

    settings = load_settings(args.config or DEFAULT_CONFIG)
    store = Store(args.db or OUT / "attendance.db")
    store.sync_employees(settings)
    service = AttendanceService(settings, store)
    token = args.verify_token or os.environ.get("WHATSAPP_VERIFY_TOKEN", "")
    if not token:
        print("محتاج --verify-token أو WHATSAPP_VERIFY_TOKEN", file=sys.stderr)
        return 2

    def sender(to: str, text: str) -> None:
        print(f"→ {to}: {text}")
        if os.environ.get("WHATSAPP_TOKEN") and os.environ.get("WHATSAPP_PHONE_ID"):
            try:
                send_whatsapp_message(to, text)
            except Exception as exc:  # pragma: no cover - network path
                print(f"تعذّر الإرسال: {exc}", file=sys.stderr)

    server = make_server(service, port=args.port, verify_token=token, sender=sender)
    print(f"الويب هوك شغال على المنفذ {args.port}. اضغط Ctrl+C للإيقاف.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nتم الإيقاف.")
    finally:
        server.server_close()
        store.close()
    return 0


def cmd_test(_: argparse.Namespace) -> int:
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))
    return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="whatsapp-attendance",
        description="حضور وانصراف على واتساب، وكشف شهري بالتأخير والإضافي.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="شغّل شهر كامل من الرسائل المحفوظة واطلع الكشف")
    demo.add_argument("--config")
    demo.add_argument("--messages")
    demo.add_argument("--month", help="الشهر المطلوب للكشف (2026-11)")
    demo.add_argument("--quiet", action="store_true", help="اطبع الملخص بس")
    demo.add_argument("--keep", action="store_true", help="متسحش قاعدة البيانات")
    demo.set_defaults(func=cmd_demo)

    sheet = sub.add_parser("timesheet", help="اطبع كشف شهر من قاعدة البيانات")
    sheet.add_argument("--month", required=True, help="2026-11 أو 11/2026 أو نوفمبر 2026")
    sheet.add_argument("--config")
    sheet.add_argument("--db")
    sheet.add_argument("--out")
    sheet.set_defaults(func=cmd_timesheet)

    hook = sub.add_parser("webhook", help="شغّل سيرفر ويب هوك واتساب")
    hook.add_argument("--port", type=int, default=8080)
    hook.add_argument("--verify-token")
    hook.add_argument("--config")
    hook.add_argument("--db")
    hook.set_defaults(func=cmd_webhook)

    test = sub.add_parser("test", help="شغّل الاختبارات")
    test.set_defaults(func=cmd_test)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ConfigError as exc:
        print(f"خطأ في الإعدادات: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"خطأ: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
