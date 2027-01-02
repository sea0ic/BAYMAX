"""Phase 7: the local health log. Uses a temporary file and invented entries. Nothing is sent anywhere."""

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from baymaxz.health_log import DE_NAG_DAYS, HealthLog, PainTrend, health_path
from baymaxz.settings import PROJECT_FOLDER

NOON = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)

# The health schema exactly as it was in version 1, before the doctor-nudge-declines table was added.
VERSION_1_SCHEMA = """
CREATE TABLE mood_entries (mood_entry_id INTEGER PRIMARY KEY, occurred_at TEXT NOT NULL, recorded_at TEXT NOT NULL,
    mood_score INTEGER NOT NULL CHECK (mood_score BETWEEN 1 AND 10), feeling_words TEXT, note TEXT) STRICT;
CREATE TABLE water_entries (water_entry_id INTEGER PRIMARY KEY, occurred_at TEXT NOT NULL, recorded_at TEXT NOT NULL,
    amount_millilitres INTEGER NOT NULL CHECK (amount_millilitres > 0), note TEXT) STRICT;
CREATE TABLE sleep_entries (sleep_entry_id INTEGER PRIMARY KEY, occurred_at TEXT NOT NULL, recorded_at TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes BETWEEN 0 AND 1440),
    quality_score INTEGER CHECK (quality_score BETWEEN 1 AND 10), note TEXT) STRICT;
CREATE TABLE pain_entries (pain_entry_id INTEGER PRIMARY KEY, occurred_at TEXT NOT NULL, recorded_at TEXT NOT NULL,
    pain_score INTEGER NOT NULL CHECK (pain_score BETWEEN 0 AND 10), body_area TEXT, description TEXT,
    help_suggested INTEGER NOT NULL DEFAULT 0 CHECK (help_suggested IN (0, 1))) STRICT;
CREATE TABLE health_switch (is_on INTEGER NOT NULL CHECK (is_on IN (0, 1)));
INSERT INTO health_switch (is_on) VALUES (1);
PRAGMA user_version = 1;
"""

# The health schema exactly as it was in version 2, before habits and free-text notes were added.
VERSION_2_SCHEMA = VERSION_1_SCHEMA.replace("PRAGMA user_version = 1;", """
CREATE TABLE doctor_nudge_declines (decline_id INTEGER PRIMARY KEY, occurred_at TEXT NOT NULL) STRICT;
PRAGMA user_version = 2;
""")


def clock(moment):
    return lambda: moment


class HealthLogTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "health.sqlite3"

    def open(self, now=NOON):
        log = HealthLog(self.path, now=clock(now))
        self.addCleanup(log.close)
        return log

    # The switch

    def test_logging_is_off_by_default(self):
        self.assertFalse(self.open().is_on)

    def test_nothing_is_logged_while_off(self):
        log = self.open()
        self.assertIsNone(log.log_pain(5))
        self.assertIsNone(log.log_mood(3))
        self.assertFalse(log.has_any())

    def test_switch_persists_across_opening_again(self):
        self.open().switch(True)
        self.assertTrue(self.open().is_on)

    # Logging and range checks

    def test_logs_each_kind_when_on(self):
        log = self.open()
        log.switch(True)
        self.assertIsNotNone(log.log_pain(6, body_area="knee", description="dull ache"))
        self.assertIsNotNone(log.log_mood(4, feeling_words="flat"))
        self.assertIsNotNone(log.log_water(250))
        self.assertIsNotNone(log.log_sleep(420, quality=6))
        self.assertTrue(log.has_any())

    def test_out_of_range_values_are_refused(self):
        log = self.open()
        log.switch(True)
        self.assertIsNone(log.log_pain(11))
        self.assertIsNone(log.log_mood(0))
        self.assertIsNone(log.log_water(0))
        self.assertIsNone(log.log_sleep(2000))
        self.assertIsNone(log.log_sleep(400, quality=11))
        self.assertFalse(log.has_any())

    def test_a_pain_score_of_zero_is_allowed(self):
        log = self.open()
        log.switch(True)
        self.assertIsNotNone(log.log_pain(0))

    # Pain trend (SAFETY section 6)

    def test_no_trend_from_a_single_entry(self):
        log = self.open()
        log.switch(True)
        log.log_pain(8)
        self.assertEqual(log.pain_trend(now=NOON), PainTrend())
        self.assertFalse(log.pain_trend(now=NOON).suggests_a_doctor)

    def test_three_rising_days_in_a_row_is_a_trend(self):
        log = self.open()
        log.switch(True)
        log.log_pain(2, occurred_at=NOON - timedelta(days=2))
        log.log_pain(4, occurred_at=NOON - timedelta(days=1))
        log.log_pain(6, occurred_at=NOON)
        trend = log.pain_trend(now=NOON)
        self.assertTrue(trend.rising_three_days)
        self.assertTrue(trend.suggests_a_doctor)

    def test_not_rising_is_not_a_trend(self):
        log = self.open()
        log.switch(True)
        log.log_pain(6, occurred_at=NOON - timedelta(days=2))
        log.log_pain(5, occurred_at=NOON - timedelta(days=1))
        log.log_pain(6, occurred_at=NOON)
        self.assertFalse(log.pain_trend(now=NOON).rising_three_days)

    def test_four_or_higher_on_three_days_in_a_week(self):
        log = self.open()
        log.switch(True)
        log.log_pain(4, occurred_at=NOON - timedelta(days=5))
        log.log_pain(2, occurred_at=NOON - timedelta(days=3))  # below 4, does not count
        log.log_pain(5, occurred_at=NOON - timedelta(days=2))
        log.log_pain(4, occurred_at=NOON)
        trend = log.pain_trend(now=NOON)
        self.assertTrue(trend.high_three_in_a_week)
        self.assertTrue(trend.suggests_a_doctor)

    def test_old_entries_fall_out_of_the_week(self):
        log = self.open()
        log.switch(True)
        for days_ago in (10, 9, 8):
            log.log_pain(8, occurred_at=NOON - timedelta(days=days_ago))
        self.assertFalse(log.pain_trend(now=NOON).suggests_a_doctor)

    def test_trend_can_be_limited_to_one_body_area(self):
        log = self.open()
        log.switch(True)
        for days_ago in (2, 1, 0):
            log.log_pain(4 + (2 - days_ago), body_area="back", occurred_at=NOON - timedelta(days=days_ago))
        log.log_pain(9, body_area="head", occurred_at=NOON)
        self.assertTrue(log.pain_trend(body_area="back", now=NOON).rising_three_days)
        self.assertFalse(log.pain_trend(body_area="head", now=NOON).rising_three_days)

    # De-nagging the doctor nudge

    def test_no_decline_recorded_to_start(self):
        log = self.open()
        log.switch(True)
        self.assertFalse(log.nudge_declined_recently(now=NOON))

    def test_a_recorded_decline_is_seen_within_the_window(self):
        log = self.open()
        log.switch(True)
        self.assertIsNotNone(log.record_nudge_decline())
        self.assertTrue(log.nudge_declined_recently(now=NOON))

    def test_a_decline_is_not_recorded_while_logging_is_off(self):
        log = self.open()
        self.assertIsNone(log.record_nudge_decline())
        self.assertFalse(log.nudge_declined_recently(now=NOON))

    def test_an_old_decline_falls_out_of_the_window(self):
        log = self.open()
        log.switch(True)
        log.record_nudge_decline(occurred_at=NOON - timedelta(days=DE_NAG_DAYS))
        self.assertFalse(log.nudge_declined_recently(now=NOON))

    def test_a_decline_on_the_last_day_of_the_window_still_counts(self):
        log = self.open()
        log.switch(True)
        log.record_nudge_decline(occurred_at=NOON - timedelta(days=DE_NAG_DAYS - 1))
        self.assertTrue(log.nudge_declined_recently(now=NOON))

    def test_delete_all_also_clears_declines(self):
        log = self.open()
        log.switch(True)
        log.log_pain(5)
        log.record_nudge_decline()
        log.delete_all()
        self.assertFalse(log.nudge_declined_recently(now=NOON))

    # Migration

    def test_a_version_1_file_is_migrated_and_keeps_its_data(self):
        with sqlite3.connect(self.path) as old:
            old.executescript(VERSION_1_SCHEMA)
            old.execute("INSERT INTO pain_entries (occurred_at, recorded_at, pain_score) VALUES (?, ?, 6)",
                        (NOON.isoformat(), NOON.isoformat()))
        old.close()
        log = self.open()  # opening runs the migration, all the way to the current version
        self.assertEqual(log._database.execute("PRAGMA user_version").fetchone()[0], 3)
        self.assertTrue(log.is_on)  # the switch survives
        self.assertTrue(log.has_any())  # the pain entry survives
        log.record_nudge_decline()  # the version-2 table is now usable
        self.assertTrue(log.nudge_declined_recently(now=NOON))
        self.assertIsNotNone(log.mark_habit("walk"))  # the version-3 tables are now usable too

    def test_a_version_2_file_is_migrated_to_3_and_keeps_its_data(self):
        with sqlite3.connect(self.path) as old:
            old.executescript(VERSION_2_SCHEMA)
            old.execute("INSERT INTO mood_entries (occurred_at, recorded_at, mood_score) VALUES (?, ?, 5)",
                        (NOON.isoformat(), NOON.isoformat()))
            old.execute("INSERT INTO doctor_nudge_declines (occurred_at) VALUES (?)", (NOON.isoformat(),))
        old.close()
        log = self.open()  # opening runs the 2->3 migration
        self.assertEqual(log._database.execute("PRAGMA user_version").fetchone()[0], 3)
        self.assertTrue(log.has_any())  # the mood entry survives
        self.assertTrue(log.nudge_declined_recently(now=NOON))  # the decline survives
        self.assertIsNotNone(log.mark_habit("walk"))  # the new tables are usable
        self.assertIsNotNone(log.add_note("saw the doctor"))

    # Habits

    def test_no_habits_to_start(self):
        log = self.open()
        log.switch(True)
        self.assertEqual(log.list_habits(), [])
        self.assertIn("No habits yet", log.habits_summary(now=NOON)[0])

    def test_habits_need_logging_on(self):
        log = self.open()
        self.assertIsNone(log.add_habit("walk"))
        self.assertIsNone(log.mark_habit("walk"))
        self.assertEqual(log.list_habits(), [])

    def test_add_then_mark_a_habit(self):
        log = self.open()
        log.switch(True)
        self.assertIsNotNone(log.add_habit("morning walk"))
        self.assertIsNotNone(log.mark_habit("morning walk", occurred_at=NOON))
        names = [name for _, name, _ in log.list_habits()]
        self.assertEqual(names, ["morning walk"])

    def test_adding_a_habit_is_idempotent_and_case_insensitive(self):
        log = self.open()
        log.switch(True)
        first = log.add_habit("Walk")
        again = log.add_habit("walk")
        self.assertEqual(first, again)
        self.assertEqual(len(log.list_habits()), 1)

    def test_marking_a_new_habit_creates_it(self):
        log = self.open()
        log.switch(True)
        log.mark_habit("floss", occurred_at=NOON)
        self.assertEqual([name for _, name, _ in log.list_habits()], ["floss"])

    def test_habit_days_counts_each_day_once(self):
        log = self.open()
        log.switch(True)
        log.mark_habit("walk", occurred_at=NOON)
        log.mark_habit("walk", occurred_at=NOON)  # twice the same day
        log.mark_habit("walk", occurred_at=NOON - timedelta(days=1))
        habit_id = log.list_habits()[0][0]
        self.assertEqual(log._habit_days_completed(habit_id, NOON.astimezone().date() - timedelta(days=6)), 2)

    def test_stopping_a_habit_hides_it_but_keeps_history(self):
        log = self.open()
        log.switch(True)
        log.mark_habit("walk", occurred_at=NOON)
        self.assertTrue(log.set_habit_active("walk", False))
        self.assertEqual(log.list_habits(active_only=True), [])
        self.assertEqual(len(log.list_habits(active_only=False)), 1)

    def test_marking_a_stopped_habit_brings_it_back(self):
        log = self.open()
        log.switch(True)
        log.add_habit("walk")
        log.set_habit_active("walk", False)
        log.mark_habit("walk", occurred_at=NOON)
        self.assertEqual(len(log.list_habits(active_only=True)), 1)

    def test_habits_show_in_the_summary(self):
        log = self.open()
        log.switch(True)
        log.mark_habit("walk", occurred_at=NOON)
        self.assertTrue(any("habit 'walk'" in line for line in log.summary(now=NOON)))

    # Free-text notes

    def test_notes_need_logging_on(self):
        log = self.open()
        self.assertIsNone(log.add_note("hello"))

    def test_an_empty_note_is_refused(self):
        log = self.open()
        log.switch(True)
        self.assertIsNone(log.add_note("   "))

    def test_a_note_is_stored_and_shown(self):
        log = self.open()
        log.switch(True)
        log.add_note("started a new medication", occurred_at=NOON)
        self.assertTrue(any("started a new medication" in line for line in log.notes_summary(now=NOON)))
        self.assertTrue(any("note (" in line for line in log.summary(now=NOON)))

    def test_old_notes_fall_out_of_the_window(self):
        log = self.open()
        log.switch(True)
        log.add_note("long ago", occurred_at=NOON - timedelta(days=30))
        self.assertIn("No notes", log.notes_summary(days=14, now=NOON)[0])

    # Viewing, exporting, deleting

    def test_summary_is_empty_when_nothing_is_logged(self):
        self.assertEqual(self.open().summary(now=NOON), ["No health entries in the last 14 days."])

    def test_summary_lists_entries_factually(self):
        log = self.open()
        log.switch(True)
        log.log_pain(6, occurred_at=NOON)
        log.log_mood(3, occurred_at=NOON)
        lines = log.summary(now=NOON)
        self.assertTrue(any("pain up to 6/10" in line for line in lines))
        self.assertTrue(any("mood 3/10" in line for line in lines))
        # the topic rule: no spoken trend judgement in the view
        self.assertFalse(any("days" in line and "low" in line for line in lines))

    def test_export_writes_one_csv_per_kind(self):
        log = self.open()
        log.switch(True)
        log.log_pain(5)
        out = log.export(self.folder / "export")
        for kind in ("mood", "water", "sleep", "pain"):
            self.assertTrue((out / f"{kind}.csv").exists())
        self.assertIn("pain_score", (out / "pain.csv").read_text(encoding="utf-8"))

    def test_export_also_writes_habits_and_notes(self):
        log = self.open()
        log.switch(True)
        log.mark_habit("walk")
        log.add_note("a note")
        out = log.export(self.folder / "export")
        for filename in ("habits.csv", "habit_entries.csv", "free_text_notes.csv"):
            self.assertTrue((out / filename).exists())
        self.assertIn("a note", (out / "free_text_notes.csv").read_text(encoding="utf-8"))

    def test_delete_all_removes_every_entry(self):
        log = self.open()
        log.switch(True)
        log.log_pain(5)
        log.log_mood(4)
        self.assertEqual(log.delete_all(), 2)
        self.assertFalse(log.has_any())

    def test_delete_all_clears_habits_and_notes(self):
        log = self.open()
        log.switch(True)
        log.mark_habit("walk")  # one habit definition plus one habit entry
        log.add_note("a note")  # one free-text note
        removed = log.delete_all()
        self.assertEqual(removed, 2)  # the habit entry and the note; the definition is not counted
        self.assertFalse(log.has_any())
        self.assertEqual(log.list_habits(active_only=False), [])

    # Privacy

    def test_refuses_a_path_inside_the_project(self):
        with self.assertRaises(ValueError):
            HealthLog(PROJECT_FOLDER / "health.sqlite3")

    def test_health_file_is_separate_from_the_memory_file(self):
        self.assertEqual(health_path().name, "baymaxz_health.sqlite3")


if __name__ == "__main__":
    unittest.main()
