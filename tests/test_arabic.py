import unittest
from datetime import date, time

from whatsapp_attendance.arabic import (
    day_key, format_clock, format_date_ar, format_duration, format_hours, month_range,
    normalize, parse_month, shift_window,
)


class NormalizeTests(unittest.TestCase):
    def test_alef_and_taa_marbuta(self):
        self.assertEqual(normalize("أجازة"), normalize("اجازه"))
        self.assertEqual(normalize("مشيت، شكراً"), "مشيت شكرا")

    def test_arabic_indic_digits(self):
        self.assertEqual(normalize("الساعة ٩:٠٥"), "الساعه 9:05")

    def test_day_key(self):
        self.assertEqual(day_key(date(2026, 11, 1)), "sun")   # a Sunday
        self.assertEqual(day_key(date(2026, 11, 6)), "fri")

    def test_month_range(self):
        self.assertEqual(month_range(2026, 11), (date(2026, 11, 1), date(2026, 11, 30)))
        self.assertEqual(month_range(2026, 12), (date(2026, 12, 1), date(2026, 12, 31)))
        self.assertEqual(month_range(2026, 2), (date(2026, 2, 1), date(2026, 2, 28)))


class FormatTests(unittest.TestCase):
    def test_clock(self):
        self.assertEqual(format_clock(time(9, 5)), "٠٩:٠٥")
        self.assertEqual(format_clock(None), "—")

    def test_duration(self):
        self.assertEqual(format_duration(95), "١ س ٣٥ د")
        self.assertEqual(format_duration(120), "٢ ساعة")
        self.assertEqual(format_duration(45), "٤٥ دقيقة")
        self.assertEqual(format_duration(-30), "-٣٠ دقيقة")

    def test_hours(self):
        self.assertEqual(format_hours(450), "٧.٥")

    def test_date(self):
        self.assertEqual(format_date_ar(date(2026, 11, 1)), "الأحد ١ نوفمبر")


class MonthParsingTests(unittest.TestCase):
    def test_iso_and_slash(self):
        self.assertEqual(parse_month("2026-11"), (2026, 11))
        self.assertEqual(parse_month("11/2026"), (2026, 11))

    def test_arabic_month_name(self):
        self.assertEqual(parse_month("نوفمبر 2026"), (2026, 11))

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            parse_month("الشهر اللي فات")


class ShiftWindowTests(unittest.TestCase):
    def test_day_shift(self):
        start, end = shift_window(date(2026, 11, 1), time(9, 0), time(17, 0), False)
        self.assertEqual(start, __import__("datetime").datetime(2026, 11, 1, 9, 0))
        self.assertEqual(end, __import__("datetime").datetime(2026, 11, 1, 17, 0))

    def test_overnight_shift_ends_next_morning(self):
        start, end = shift_window(date(2026, 11, 1), time(22, 0), time(6, 0), True)
        self.assertEqual(end, __import__("datetime").datetime(2026, 11, 2, 6, 0))


if __name__ == "__main__":
    unittest.main()
