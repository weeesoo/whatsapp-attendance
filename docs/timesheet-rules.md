# How the monthly timesheet is calculated

Every number below comes from two WhatsApp messages a day. This page is the
rulebook, so a manager can point at a cell and see how it was produced.

## The day

* A day belongs to the shift, not to the calendar: a night shift that starts at
  22:00 on Sunday and ends at 06:00 on Monday is Sunday's row.
* The first `in` of the day is the check-in, the first `out` after it is the
  check-out. Later messages the same day are ignored for the calculation.
* A message with an explicit time ("حاضر الساعة 8:50") uses that time, not the
  time the message was delivered.

## Statuses

| Status | When |
|---|---|
| حاضر | checked in and out on a work day, no lateness |
| متأخر | checked in after the shift start plus the grace period |
| ناقص انصراف | checked in, never checked out, and the day is over |
| غياب | a work day with no message at all |
| أجازة | the person sent a leave message, or the manager recorded it |
| راحة | a day the shift does not work |

## The arithmetic

| Column | Rule |
|---|---|
| ساعات العمل | check-out minus check-in minus the shift's break, never below zero |
| التأخير | check-in minus (shift start + grace), counted from the end of the grace |
| خروج مبكر | shift end minus check-out, when `count_early_leave` is on |
| إضافي | check-out minus shift end, only if it reaches `overtime_min_daily_minutes` (30 by default), rounded **down** to `overtime_rounding_minutes` (15 by default) |

Rounding down is deliberate: rounding up pays for minutes nobody worked, and a
small shop notices. Both numbers are in `config/company.json` under `policy`, so
a client who pays by the minute can set the rounding to 1.

## Edge cases, decided

* **Double check-in**: the second message gets "انت مسجل حضور بالفعل" and is not
  stored, so a nervous employee cannot create two shifts.
* **Check-out with no check-in**: answered with an error, and the day counts as
  absent. The manager fixes it in the sheet, because guessing an arrival time
  would put a number in payroll that nobody can defend.
* **Duplicate webhook**: Meta retries deliveries. The message id is unique in
  the database, so a retry is silent and never double-counts.
* **Overnight shifts**: the window follows the shift, so a 06:10 check-out is
  matched to the 22:00 check-in of the previous evening.
* **Work on a rest day**: recorded as present, with a note, so the manager sees
  it and decides what to pay.
* **Leave**: one leave per person per day; a second message the same day is
  acknowledged without creating a duplicate.

## What is not calculated

Money. The sheet gives minutes and days; the hourly rate, the deduction policy
and the legal rules are the accountant's, and a wrong wage number is worse than
no number. `timesheet.csv` is shaped for a payroll import.

## Changing the rules

`config/company.json` holds the shifts (start, end, break, grace, working days,
overnight), the staff and their phone numbers, and the policy numbers. Nothing
in the code hard-codes a shift or a grace period.
