"""Phase 6: scheduled check-ins. Uses fixed times, so nothing waits for a real clock or sends anything."""

import unittest
from datetime import datetime, time, timedelta, timezone

from baymaxz.routines import (DEFAULT_EVENING, DEFAULT_MORNING, EVENING_PROMPT, MORNING_PROMPT, Routines, in_quiet_hours, parse_clock,
                              parse_quiet_hours)

ZONE = timezone(timedelta(hours=1))


def at(hour, minute=0, day=30):
    return datetime(2026, 12, day, hour, minute, tzinfo=ZONE)


class ClockTests(unittest.TestCase):
    def test_reads_a_time(self):
        self.assertEqual(parse_clock("08:30", DEFAULT_MORNING), time(8, 30))
        self.assertEqual(parse_clock(" 7:05 ", DEFAULT_MORNING), time(7, 5))

    def test_a_typo_gives_the_default(self):
        self.assertEqual(parse_clock("25:00", DEFAULT_MORNING), DEFAULT_MORNING)
        self.assertEqual(parse_clock("half past eight", DEFAULT_MORNING), DEFAULT_MORNING)

    def test_quiet_hours_cross_midnight(self):
        start, end = parse_quiet_hours("22:00-07:00")
        self.assertTrue(in_quiet_hours(time(23, 0), start, end))
        self.assertTrue(in_quiet_hours(time(3, 0), start, end))
        self.assertFalse(in_quiet_hours(time(7, 0), start, end))
        self.assertFalse(in_quiet_hours(time(12, 0), start, end))

    def test_quiet_hours_within_one_day(self):
        self.assertTrue(in_quiet_hours(time(13, 0), time(12, 0), time(14, 0)))
        self.assertFalse(in_quiet_hours(time(15, 0), time(12, 0), time(14, 0)))

    def test_equal_times_mean_no_quiet_hours(self):
        self.assertFalse(in_quiet_hours(time(3, 0), time(5, 0), time(5, 0)))

    def test_bad_quiet_hours_give_the_default(self):
        self.assertEqual(parse_quiet_hours("night"), (time(22, 0), time(7, 0)))


class DueTests(unittest.TestCase):
    def setUp(self):
        self.asked = []
        self.routines = Routines(lambda kind, prompt: self.asked.append((kind, prompt)), morning=time(8, 30), evening=time(20, 30),
                                 quiet=(time(22, 0), time(7, 0)))

    def test_morning_check_in_is_due_at_its_time(self):
        self.assertIsNone(self.routines.due(at(8, 29)))
        self.assertEqual(self.routines.due(at(8, 30)), "morning")

    def test_evening_check_in_is_due_at_its_time(self):
        self.assertEqual(self.routines.due(at(20, 45)), "evening")

    def test_a_check_in_is_not_started_long_after_its_time(self):
        self.assertIsNone(self.routines.due(at(12, 0)))  # the morning one's window (three hours) has passed
        self.assertIsNone(self.routines.due(at(23, 30)))

    def test_no_check_in_during_quiet_hours(self):
        self.routines.evening = time(23, 0)
        self.assertIsNone(self.routines.due(at(23, 30)))

    def test_disabled_means_none(self):
        self.routines.enabled = False
        self.assertIsNone(self.routines.due(at(8, 30)))

    def test_each_check_in_is_asked_once_a_day(self):
        self.assertEqual(self.routines.tick(at(8, 30)), "morning")
        self.assertIsNone(self.routines.tick(at(8, 45)))
        self.assertEqual(self.routines.tick(at(20, 30)), "evening")
        self.assertEqual(self.routines.tick(at(8, 30, day=31)), "morning")  # a new day asks again

    def test_tick_gives_the_prompt_for_the_check_in(self):
        self.routines.tick(at(8, 30))
        self.routines.tick(at(20, 30))
        self.assertEqual(self.asked, [("morning", MORNING_PROMPT), ("evening", EVENING_PROMPT)])

    def test_prompts_ask_about_mood_on_a_scale_and_water_or_pain(self):
        self.assertIn("1 to 10", MORNING_PROMPT)
        self.assertIn("water", MORNING_PROMPT)
        self.assertIn("hurting", EVENING_PROMPT)


class SnoozeTests(unittest.TestCase):
    def setUp(self):
        self.asked = []
        self.routines = Routines(lambda kind, prompt: self.asked.append(kind), morning=time(8, 30), evening=time(20, 30))

    def test_nothing_to_snooze_before_a_check_in(self):
        self.assertFalse(self.routines.snooze(at(9, 0)))

    def test_not_now_brings_the_check_in_back_later(self):
        self.routines.tick(at(8, 30))
        self.assertTrue(self.routines.snooze(at(8, 31), minutes=30))
        self.assertIsNone(self.routines.tick(at(8, 45)))  # still snoozed
        self.assertEqual(self.routines.tick(at(9, 1)), "morning")  # asked again, still within its window
        self.assertEqual(self.asked, ["morning", "morning"])

    def test_a_snoozed_check_in_is_dropped_when_its_window_has_passed(self):
        self.routines.tick(at(8, 30))
        self.routines.snooze(at(8, 31), minutes=300)
        self.assertIsNone(self.routines.tick(at(13, 0)))

    def test_snooze_only_affects_the_check_in_just_asked(self):
        self.routines.tick(at(8, 30))
        self.routines.snooze(at(8, 31), minutes=30)
        self.assertEqual(self.routines.tick(at(9, 1)), "morning")
        self.assertEqual(self.routines.tick(at(20, 30)), "evening")  # evening is not held back by the morning snooze


class StartTests(unittest.TestCase):
    def test_disabled_routines_do_not_start_a_scheduler(self):
        routines = Routines(lambda kind, prompt: None, enabled=False)
        routines.start()
        self.assertIsNone(routines._scheduler)
        routines.stop()


if __name__ == "__main__":
    unittest.main()
