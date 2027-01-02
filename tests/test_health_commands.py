"""Phase 7: the /health commands and morning-check-in mood capture. Uses a temporary health file. Nothing is sent."""

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from baymaxz import __main__ as entry
from baymaxz.health_consent import ConsentStore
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


class _ConversationStub:
    """The delete-confirmation bridge and the general-memory health-note bridge that /health delete commands touch."""

    def __init__(self, health_memories=0):
        self.delete_armed = False
        self.health_memories = health_memories
        self.forgot_health = False

    def arm_delete_confirmation(self):
        self.delete_armed = True

    def disarm_delete_confirmation(self):
        self.delete_armed = False

    def count_health_memories(self):
        return self.health_memories

    def forget_health_memories(self):
        self.forgot_health, count = True, self.health_memories
        self.health_memories = 0
        return count


class HealthCommandTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.session = object.__new__(entry.Session)
        clock = lambda: datetime(2026, 12, 30, 12, tzinfo=timezone.utc)
        self.session.health = SavedHealth(self.folder / "health.sqlite3", now=clock)
        self.session.consent = ConsentStore(self.folder / "consent.json", now=clock)
        self.session.conversation = _ConversationStub()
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

    def test_delete_is_two_step_and_bare_delete_erases_nothing(self):
        self.cmd("/health on")
        self.session.awaiting_morning_mood = True
        self.session._capture_morning_mood("a 5")
        asked = self.cmd("/health delete")
        self.assertIn("permanently erase", asked)
        self.assertTrue(self.session.conversation.delete_armed)  # a spoken "yes, delete it" can also confirm
        self.assertIn("mood 5/10", self.cmd("/health"))  # nothing deleted yet
        done = self.cmd("/health delete yes")
        self.assertIn("Deleted 1 health entry", done)
        self.assertIn("Health logging is still on", done)  # deleting never changed the on/off state
        self.assertFalse(self.session.conversation.delete_armed)
        self.assertIn("No health entries", self.cmd("/health"))

    def test_delete_confirm_keeps_logging_off_when_it_was_off(self):
        self.cmd("/health on")
        self.session.awaiting_morning_mood = True
        self.session._capture_morning_mood("a 5")
        self.cmd("/health off")
        self.assertIn("Health logging is still off", self.cmd("/health delete yes"))

    def test_delete_also_clears_health_notes_in_general_memory(self):
        self.session.conversation = _ConversationStub(health_memories=2)
        self.cmd("/health on")
        self.session.awaiting_morning_mood = True
        self.session._capture_morning_mood("a 5")
        asked = self.cmd("/health delete")
        self.assertIn("2 health notes saved in your general memory", asked)  # the warning names them
        self.assertFalse(self.session.conversation.forgot_health)  # but nothing is erased before confirmation
        done = self.cmd("/health delete yes")
        self.assertIn("2 health notes from general memory", done)
        self.assertTrue(self.session.conversation.forgot_health)

    def test_unknown_health_subcommand_shows_help(self):
        self.assertIn("Health commands", self.cmd("/health wibble"))

    # Habits

    def test_add_and_list_a_habit(self):
        self.cmd("/health on")
        self.assertIn("Added the habit 'morning walk'", self.cmd("/health habit add morning walk"))
        self.assertIn("morning walk", self.cmd("/health habits"))

    def test_mark_a_habit_done(self):
        self.cmd("/health on")
        self.assertIn("done for today", self.cmd("/health habit done floss"))
        self.assertIn("done today", self.cmd("/health habits"))

    def test_stop_a_habit(self):
        self.cmd("/health on")
        self.cmd("/health habit add walk")
        self.assertIn("Stopped tracking", self.cmd("/health habit stop walk"))
        self.assertIn("No habits yet", self.cmd("/health habits"))

    def test_stop_a_missing_habit(self):
        self.cmd("/health on")
        self.assertIn("couldn't find", self.cmd("/health habit stop nope"))

    def test_habit_add_without_a_name_asks_for_one(self):
        self.cmd("/health on")
        self.assertIn("Tell me the habit", self.cmd("/health habit add"))

    def test_habit_when_logging_is_off(self):
        self.assertIn("Turn logging on", self.cmd("/health habit add walk"))

    def test_habits_command_is_not_mistaken_for_add(self):
        self.cmd("/health on")
        self.assertIn("No habits yet", self.cmd("/health habits"))

    # Free-text notes

    def test_add_and_list_a_note(self):
        self.cmd("/health on")
        self.assertEqual("Saved your note.", self.cmd("/health note started a new medication"))
        self.assertIn("started a new medication", self.cmd("/health notes"))

    def test_note_without_text_asks_for_some(self):
        self.cmd("/health on")
        self.assertIn("Tell me the note", self.cmd("/health note"))

    def test_notes_command_is_not_mistaken_for_a_note(self):
        self.cmd("/health on")
        self.assertIn("No notes", self.cmd("/health notes"))

    def test_note_when_logging_is_off(self):
        self.assertIn("Turn logging on", self.cmd("/health note hello"))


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
