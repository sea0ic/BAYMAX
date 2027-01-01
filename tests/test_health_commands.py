"""Phase 7: the /health commands and morning-check-in mood capture. Uses a temporary health file. Nothing is sent."""

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from baymaxz import __main__ as entry
from baymaxz.health_log import SavedHealth, read_scale


class ScaleTests(unittest.TestCase):
    def test_reads_a_digit_or_a_phrase(self):
        self.assertEqual(read_scale("about a 6 today"), 6)
        self.assertEqual(read_scale("7/10"), 7)
        self.assertEqual(read_scale("I feel like a four"), 4)
        self.assertEqual(read_scale("a solid 10"), 10)

    def test_no_score_returns_none(self):
        self.assertIsNone(read_scale("not great honestly"))
        self.assertIsNone(read_scale("about a 20"))


class HealthCommandTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.session = object.__new__(entry.Session)
        self.session.health = SavedHealth(self.folder / "health.sqlite3", now=lambda: datetime(2026, 12, 30, 12, tzinfo=timezone.utc))
        self.session.awaiting_morning_mood = False

    def cmd(self, message):
        return self.session._health_command(message)

    def test_not_a_health_command_returns_none(self):
        self.assertIsNone(self.cmd("hello there"))

    def test_on_and_off(self):
        self.assertIn("on", self.cmd("/health on").lower())
        self.assertTrue(self.session.health.is_on)
        self.assertIn("off", self.cmd("/health off").lower())
        self.assertFalse(self.session.health.is_on)

    def test_view_when_empty(self):
        self.assertIn("No health entries", self.cmd("/health"))

    def test_view_shows_a_logged_mood(self):
        self.cmd("/health on")
        self.session.awaiting_morning_mood = True
        self.session._capture_morning_mood("I'm about a 6 today, had some water")
        self.assertIn("mood 6/10", self.cmd("/health"))

    def test_export_needs_a_folder(self):
        self.assertIn("Tell me where", self.cmd("/health export"))

    def test_export_writes_files(self):
        self.cmd("/health on")
        out = self.folder / "out"
        reply = self.cmd(f"/health export {out}")
        self.assertIn("Wrote your health log", reply)
        self.assertTrue((out / "pain.csv").exists())

    def test_delete_reports_count(self):
        self.cmd("/health on")
        self.session.awaiting_morning_mood = True
        self.session._capture_morning_mood("a 5")
        self.assertIn("Deleted 1 health entry", self.cmd("/health delete"))

    def test_unknown_health_subcommand_shows_help(self):
        self.assertIn("Health commands", self.cmd("/health wibble"))


class MoodCaptureTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.session = object.__new__(entry.Session)
        self.session.health = SavedHealth(Path(folder.name) / "health.sqlite3")
        self.session.health.switch(True)
        self.session.awaiting_morning_mood = False

    def logged_moods(self):
        return self.session.health.summary()

    def test_captures_a_mood_only_when_awaiting(self):
        self.session._capture_morning_mood("I'm a 7")
        self.assertIn("No health entries", "\n".join(self.logged_moods()))

    def test_captures_a_mood_when_awaiting(self):
        self.session.awaiting_morning_mood = True
        self.session._capture_morning_mood("feeling about a 7")
        self.assertIn("mood 7/10", "\n".join(self.logged_moods()))
        self.assertFalse(self.session.awaiting_morning_mood)  # cleared, so a later 1-10 is not taken as mood

    def test_a_number_beside_pain_is_not_taken_as_mood(self):
        self.session.awaiting_morning_mood = True
        self.session._capture_morning_mood("my head pain is a 7")
        self.assertIn("No health entries", "\n".join(self.logged_moods()))


if __name__ == "__main__":
    unittest.main()
