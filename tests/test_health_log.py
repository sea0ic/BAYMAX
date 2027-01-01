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
        log = self.open()  # opening runs the migration
        self.assertEqual(log._database.execute("PRAGMA user_version").fetchone()[0], 2)
        self.assertTrue(log.is_on)  # the switch survives
        self.assertTrue(log.has_any())  # the pain entry survives
        log.record_nudge_decline()  # the new table is now usable
        self.assertTrue(log.nudge_declined_recently(now=NOON))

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

    def test_delete_all_removes_every_entry(self):
        log = self.open()
        log.switch(True)
        log.log_pain(5)
        log.log_mood(4)
        self.assertEqual(log.delete_all(), 2)
        self.assertFalse(log.has_any())

    # Privacy

    def test_refuses_a_path_inside_the_project(self):
        with self.assertRaises(ValueError):
            HealthLog(PROJECT_FOLDER / "health.sqlite3")

    def test_health_file_is_separate_from_the_memory_file(self):
        self.assertEqual(health_path().name, "baymaxz_health.sqlite3")


if __name__ == "__main__":
    unittest.main()
