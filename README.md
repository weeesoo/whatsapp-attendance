# WhatsApp attendance

Staff check in and out by sending one WhatsApp message, and the owner gets a monthly timesheet with lateness, overtime and absences, without a paper notebook.

## The problem

Small businesses in Egypt run their day on WhatsApp, but attendance still lives in a paper notebook that a supervisor fills in by hand, then types into Excel at the end of the month. That is 5-10 minutes a day of supervision, and it ends in an argument on payday because nobody agrees who was late on the 14th. Worse, the notebook has no answer at all for overtime: whoever stayed late has only their word for it.

## What it does

* Reads Egyptian Arabic WhatsApp messages: "حاضر", "جيت", "بدأت", "مشيت", "خلصت", "انصراف", plus "أجازة" for leave and "رصيدي" for a personal summary.
* Records check-in and check-out against the person's own shift: start, end, break, grace period, working days, and overnight shifts.
* Answers immediately in the same register: on time, late by 15 minutes, "شغلت ٨ ساعات، إضافي ٤٥ دقيقة".
* Refuses what it should not accept: a second check-in, a check-out with no check-in, a message from an unregistered number.
* Survives what WhatsApp does: retried webhook deliveries are ignored by message id, so nothing counts twice.
* Produces the monthly timesheet as Markdown for the manager, CSV with a BOM for Excel and payroll, and JSON for anything else: per day and per person, with hours, lateness, early leave, overtime, absences and leave.
* Runs the real Cloud API webhook (verification handshake included) or replays a saved month offline.

## How it works

```
WhatsApp ─► webhook (verify + POST) ─► messages.classify ─► service.AttendanceService ─► reply
                                                                    │
                                                              SQLite events
                                                                    │
                                                     timesheet.build_timesheet ─► md / csv / json
```

* `src/whatsapp_attendance/messages.py` — intent reading for Egyptian Arabic and the Cloud API payload shape.
* `src/whatsapp_attendance/service.py` — the conversation: check-in, check-out, query, leave, errors.
* `src/whatsapp_attendance/store.py` — SQLite events and leave days, with the message id unique so retries are harmless.
* `src/whatsapp_attendance/timesheet.py` — the month: first in, last out, lateness after grace, overtime rounded down, absences, overnight windows.
* `src/whatsapp_attendance/webhook.py` — the HTTP endpoint Meta calls, plus the Graph API send.
* `src/whatsapp_attendance/report.py` — the Arabic timesheet in three formats.

`docs/timesheet-rules.md` is the rulebook: every status and every column, including the edge cases and what is deliberately not calculated.

## Quickstart

```bash
cd whatsapp-attendance
python3 -m venv .venv && source .venv/bin/activate
python run.py demo
```

The demo replays a full month of messages (`data/demo_messages.jsonl`, four staff on three shifts) through the real handler, prints the conversations and the replies, then builds the November timesheet and writes `out/timesheet.md`, `out/timesheet.csv` and `out/timesheet.json`. `python run.py demo --quiet` prints only the summary, `python run.py webhook --verify-token X` serves the real endpoint, and `python run.py test` runs the suite.

The summary the demo prints:

```
الموظف          الوردية             حضور      تأخير     غياب     أجازة     إجمالي التأخير  إضافي       ساعات
محمد سيد        الوردية الصباحية    ٢٠/٢٢     ٣         ١        ١         ٣١ دقيقة        ١ س ٤٥ د    ١٤٣.٢
سارة أحمد       الوردية الصباحية    ٢٢/٢٢     ١         ٠        ٠         ٤ دقيقة         ٠ دقيقة     ١٦٥.٥
أحمد فتحي       الوردية المسائية    ٢٥/٢٦     ٠         ١        ٠         ٠ دقيقة         ٠ دقيقة     ١٨٨.٢
حسن علي        وردية الأمن الليلية  ٢٦/٢٦     ٣         ٠        ٠         ١٢ دقيقة        ٠ دقيقة     ٢٠٨.٥
```

## Runs without keys

The demo needs no WhatsApp account, no token and no network: `data/demo_messages.jsonl` holds a generated month of real-shaped messages, and the same `AttendanceService`, SQLite store and timesheet code runs as in production. `scripts/generate_demo_month.py` is the generator, kept in the repo so the fixture can be rebuilt or reshaped for a client's own shifts. Going live needs the three Cloud API values in `.env.example` (`WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`) and a public URL for Meta to call. Replies go out inside the 24-hour customer service window because they answer the message that opened it.

## Business value

Who pays: a workshop, restaurant, retail shop, clinic or small factory with 5-50 staff in Egypt or the Gulf, or an accountant who prepares payroll for several of them.

What it saves: the daily paper log, the end-of-month retyping, and the payday argument. It also creates the first real record of overtime, which is the number that quietly costs a small business the most and the one nobody can prove.

What to charge: EGP 5,000-10,000 (SAR 1,000-2,000) setup including the shifts and staff import, then EGP 500-1,500 a month per company, or EGP 30-60 per employee per month. An accountant with 20 clients is the better sale: one integration, twenty subscriptions.

## بالعربي

الموظف بيبعت رسالة واتساب واحدة الصبح وواحدة آخر اليوم، والنظام بيطلع كشف شهري بالحضور والتأخير والإضافي والغياب، بدل الدفتر الورق.

* **المشكلة:** أغلب المشاريع الصغيرة في مصر شغلها كله على واتساب، لكن الحضور لسه في دفتر ورقي بيتكتب بإيد المشرف، وبعدين بيتنقل على إكسل آخر الشهر. ده ٥-١٠ دقايق كل يوم، وبيخلص بخلاف يوم المرتب لأن محدش فاكر مين اتأخر يوم ١٤، والإضافي مالوش أي إثبات غير كلام اللي سهر.
* **بيعمل إيه:** بيفهم «حاضر»، «جيت»، «مشيت»، «خلصت»، «أجازة»، «رصيدي»، ويسجل الحضور والانصراف على وردية كل واحد (بدايتها، نهايتها، البريك، سماح التأخير، أيام الشغل، والوردية الليلية اللي بتعدي نص الليل)، ويرد في نفس اللحظة: «متأخر ١٥ دقيقة»، «شغلت ٨ ساعات، إضافي ٤٥ دقيقة».
* **بيرفض اللي لازم يترفض:** حضور تاني في نفس اليوم، انصراف من غير حضور، ورقم مش مسجل. وبيتجاهل إعادة إرسال واتساب لنفس الرسالة فمفيش حساب مزدوج.
* **بيطلع إيه:** كشف شهري Markdown للمدير، وCSV فيه BOM يفتح في إكسل، وJSON لأي نظام تاني، لكل يوم ولكل موظف.
* **بيشتغل من غير مفاتيح:** `python run.py demo` بيشغّل شهر كامل من الرسائل المحفوظة (٤ موظفين على ٣ ورديات) ويطبع المحادثة والردود ويعمل الكشف في `out/`. للتشغيل الحقيقي محتاج مفاتيح WhatsApp Cloud API في `.env`.
* **القيمة:** بيوفر الدفتر الورقي والنقل على إكسل وخلاف يوم المرتب، وبيدي أول سجل حقيقي للإضافي. التركيب من ٥ لـ ١٠ آلاف جنيه، والاشتراك من ٥٠٠ لـ ١٥٠٠ جنيه شهرياً للشركة، أو ٣٠-٦٠ جنيه للموظف.

## License

MIT. See `LICENSE`.
