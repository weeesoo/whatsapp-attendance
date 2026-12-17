"""The conversation: what the agent replies to a staff WhatsApp message."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .arabic import day_key, format_clock, format_duration, format_hours, status_label
from .config import Settings, Shift
from .messages import CHECK_IN, CHECK_OUT, HELP, LEAVE, QUERY, UNKNOWN, Incoming
from .store import Store
from .timesheet import build_timesheet

GREETING_HELP = (
    "ابعت «حاضر» أول ما توصل، و«مشيت» قبل ما تمشي، وهحسبلك الشهر في آخره.\n"
    "لو عايز تعرف رصيدك ابعت «رصيدي»، ولو عندك أجازة ابعت «أجازة النهاردة»."
)


@dataclass
class Reply:
    text: str
    kind: str
    employee_id: str | None = None


class AttendanceService:
    def __init__(self, settings: Settings, store: Store, today_fn=None) -> None:
        self.settings = settings
        self.store = store
        self._today_fn = today_fn or date.today

    # ------------------------------------------------------------------ api --
    def handle(self, incoming: Incoming) -> Reply | None:
        employee = self.settings.employee_by_phone(incoming.wa_id)
        if employee is None:
            return Reply(
                text=(
                    "الرقم ده مش مسجل عندنا. كلم المدير على "
                    f"{self.settings.company.manager_phone} يضيف رقمك، وبعدها ابعت «حاضر» عادي."
                ),
                kind="unknown_number",
            )

        if self.store.has_message(incoming.message_id):
            # Meta retried a delivery we already handled: stay silent.
            return None

        moment = incoming.sent_at
        if incoming.time_override is not None:
            moment = datetime.combine(moment.date(), incoming.time_override)

        if incoming.kind == CHECK_IN:
            return self._check_in(employee, moment, incoming)
        if incoming.kind == CHECK_OUT:
            return self._check_out(employee, moment, incoming)
        if incoming.kind == QUERY:
            return self._query(employee, moment)
        if incoming.kind == LEAVE:
            return self._leave(employee, moment, incoming)
        if incoming.kind == HELP:
            return Reply(text=GREETING_HELP, kind="help", employee_id=employee.id)
        return Reply(
            text=(
                "معلش مفهمتش. لو جاي الشغل ابعت «حاضر»، ولو ماشي ابعت «مشيت». "
                "وللتفاصيل ابعت «مساعدة»."
            ),
            kind="unclear",
            employee_id=employee.id,
        )

    # ------------------------------------------------------------ handlers --
    def _check_in(self, employee, moment: datetime, incoming: Incoming) -> Reply | None:
        shift = self.settings.shift(employee.shift_id)
        open_event = self.store.last_open_check_in(employee.id, before=moment + timedelta(minutes=1))
        if open_event is not None:
            return Reply(
                text=(
                    f"انت مسجل حضور بالفعل الساعة {format_clock(open_event.ts)}. "
                    "لو خلصت شغل ابعت «مشيت»."
                ),
                kind="already_in",
                employee_id=employee.id,
            )

        stored = self.store.add_event(
            employee.id, "in", moment, message_id=incoming.message_id, raw_text=incoming.text
        )
        if stored is None:  # duplicate webhook delivery
            return None

        scheduled = datetime.combine(moment.date(), shift.start)
        grace = timedelta(minutes=shift.grace_minutes)
        first = employee.name.split()[0]
        lines = [f"تمام يا {first}، سجلت حضورك {format_clock(moment)}."]
        if moment > scheduled + grace:
            late = int((moment - (scheduled + grace)).total_seconds() // 60)
            lines.append(f"متأخر {format_duration(late)} عن بداية {shift.name_ar} ({format_clock(shift.start)}).")
        elif moment < scheduled:
            early = int((scheduled - moment).total_seconds() // 60)
            lines.append(f"وصلت قبل الميعاد بـ {format_duration(early)}. يوم سعيد.")
        else:
            lines.append("في الميعاد.")
        if not shift.works_on(day_key(moment.date())):
            lines.append("ملاحظة: النهاردة مش يوم شغل في جدولك، هسجله برضه.")
        return Reply(text=" ".join(lines), kind="check_in", employee_id=employee.id)

    def _check_out(self, employee, moment: datetime, incoming: Incoming) -> Reply | None:
        shift = self.settings.shift(employee.shift_id)
        open_event = self.store.last_open_check_in(employee.id, before=moment + timedelta(minutes=1))
        if open_event is None:
            return Reply(
                text=(
                    "مفيش حضور مفتوح باسمك. ابعت «حاضر» أول ما توصل، "
                    "ولو نسيت تسجل الصبح كلم المدير يظبطها."
                ),
                kind="no_check_in",
                employee_id=employee.id,
            )

        stored = self.store.add_event(
            employee.id, "out", moment, message_id=incoming.message_id, raw_text=incoming.text
        )
        if stored is None:
            return None

        shift_day = open_event.ts.date()
        from .arabic import shift_window

        _, window_end = shift_window(shift_day, shift.start, shift.end, shift.overnight)
        worked = int((moment - open_event.ts).total_seconds() // 60) - shift.break_minutes
        overtime = int((moment - window_end).total_seconds() // 60)
        first = employee.name.split()[0]
        lines = [
            f"تمام يا {first}، سجلت انصرافك {format_clock(moment)}. "
            f"شغلت {format_duration(max(0, worked))}."
        ]
        if overtime >= self.settings.policy.overtime_min_daily_minutes:
            rounded = (overtime // self.settings.policy.overtime_rounding_minutes) * self.settings.policy.overtime_rounding_minutes
            lines.append(f"إضافي {format_duration(rounded)}.")
        elif moment < window_end:
            short = int((window_end - moment).total_seconds() // 60)
            lines.append(f"مشيت قبل نهاية الوردية بـ {format_duration(short)}.")
        lines.append("تصبح على خير.")
        return Reply(text=" ".join(lines), kind="check_out", employee_id=employee.id)

    def _query(self, employee, moment: datetime) -> Reply:
        today = self._today_fn()
        sheet = build_timesheet(self.settings, self.store, today.year, today.month, today=today)
        summary = sheet.summary_for(employee.id)
        todays = [row for row in sheet.rows_for(employee.id) if row.day == moment.date()]
        lines = []
        if todays:
            row = todays[0]
            if row.check_in and row.check_out:
                lines.append(
                    f"النهاردة: حضور {format_clock(row.check_in)}، انصراف {format_clock(row.check_out)}."
                )
            elif row.check_in:
                lines.append(f"النهاردة: حضور {format_clock(row.check_in)}، لسه مفتوح.")
            else:
                lines.append(f"النهاردة: {status_label(row.status)}.")
        if summary:
            lines.append(
                f"الشهر ده: حضور {summary.days_worked} يوم، تأخير {format_duration(summary.late_minutes)}، "
                f"إضافي {format_duration(summary.overtime_minutes)}، غياب {summary.days_absent} يوم."
            )
        return Reply(text=" ".join(lines) or "مفيش بيانات لسه.", kind="query", employee_id=employee.id)

    def _leave(self, employee, moment: datetime, incoming: Incoming) -> Reply:
        added = self.store.add_leave(
            employee.id, moment.date(), note=incoming.text, message_id=incoming.message_id
        )
        first = employee.name.split()[0]
        if not added:
            return Reply(
                text=f"فاهم يا {first}، الأجازة مسجلة بالفعل النهاردة.",
                kind="leave",
                employee_id=employee.id,
            )
        return Reply(
            text=(
                f"سجلت أجازة النهاردة يا {first}. "
                f"لو محتاج موافقة رسمية كلم المدير على {self.settings.company.manager_phone}."
            ),
            kind="leave",
            employee_id=employee.id,
        )

    # ------------------------------------------------------------- helpers --
    def shift_for(self, employee) -> Shift:
        return self.settings.shift(employee.shift_id)

    @staticmethod
    def at(day: date, clock: time) -> datetime:
        return datetime.combine(day, clock)
