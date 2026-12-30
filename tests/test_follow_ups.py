"""Phase 2: follow-ups that survive a restart. Every fact is invented, Gemini is a stand-in, and the database is a real file.

A "restart" builds a new Conversation on the same file, so nothing can come from memory or from the chat history."""

import sqlite3
import tempfile
from contextlib import closing
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from baymaxz.conversation import Conversation
from baymaxz.gemini_brain import BrainReply
from baymaxz.memory import MemoryStore, SavedMemory
from baymaxz.memory_commands import MemoryCommands
from baymaxz.remember_intent import RememberIntent
from tests.test_conversation import SETTINGS, StandInBrain

START = datetime(2027, 1, 4, 12, tzinfo=timezone.utc)  # a Monday. The interview is on Tuesday 5 January
EVENT = date(2027, 1, 5)
PLAIN_REPLY = "That sounds like a good day to have."
PLAIN_GREETING = "Hello, I'm Baymaxz. How are you today?"
INTERVIEW = "I have an interview tomorrow. Please remember this and ask me how it went."
INTERVIEW_REQUEST = RememberIntent("check_in", "I have an interview tomorrow", "tomorrow", "ordinary")
# The version 1 layout, from before follow-ups had a lifecycle.
VERSION_ONE = """
CREATE TABLE memories (
    memory_id INTEGER PRIMARY KEY AUTOINCREMENT, fact_text TEXT NOT NULL, their_words TEXT NOT NULL,
    topic TEXT NOT NULL CHECK (topic IN ('people', 'work_or_study', 'plans', 'preferences', 'projects', 'other', 'health', 'breakup', 'bereavement', 'unsure')),
    cue_words TEXT NOT NULL, event_date TEXT, recorded_at TEXT NOT NULL, expires_at TEXT, asked_at TEXT) STRICT;
CREATE TABLE memory_switch (only_row INTEGER PRIMARY KEY CHECK (only_row = 1), is_on INTEGER NOT NULL CHECK (is_on IN (0, 1))) STRICT;
INSERT INTO memory_switch VALUES (1, 1);
CREATE TABLE check_in_requests (
    check_in_request_id INTEGER PRIMARY KEY, memory_id INTEGER REFERENCES memories (memory_id) ON DELETE CASCADE,
    due_at TEXT NOT NULL, recorded_at TEXT NOT NULL) STRICT;
PRAGMA user_version = 1;
"""


class FollowUpTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "memory.sqlite3"
        self.now = START
        self.conversation = None
        self.commands = None

    # Starting, restarting and talking. Only restart() creates a new conversation, as opening the program does.

    def start(self, reply=PLAIN_REPLY):
        self.brain = StandInBrain(reply)
        self.conversation = Conversation(SETTINGS, self.brain, SavedMemory(self.path, lambda: self.now))
        self.commands = MemoryCommands(self.conversation, self.path)
        return self.conversation

    def restart(self, days=0, hours=0):
        """Close Baymaxz, wait, and open it again. Returns the greeting."""
        self.now += timedelta(days=days, hours=hours)
        return self.start().greet()

    def turn(self, message, reply=PLAIN_REPLY):
        """One message in the current sitting. Memory commands are answered first, as in __main__."""
        if self.conversation is None:
            self.start()
        self.brain.replies = [reply]
        answer = self.commands.answer(message)
        return answer if answer is not None else self.conversation.respond(message).text

    def switch_on(self):
        self.start()
        self.commands.answer("/memory on")

    # Looking at what is stored, directly in the file

    def rows(self):
        with closing(sqlite3.connect(self.path)) as database:
            return database.execute("SELECT check_in_request_id, memory_id, due_at, status, purpose, presented_at, completed_at FROM check_in_requests ORDER BY check_in_request_id").fetchall()

    def facts(self):
        with MemoryStore(self.path, lambda: self.now) as store:
            return store.all()

    def save_interview(self):
        """The acceptance scenario, as Gemini would report it: the request is recognised, and this computer decides."""
        self.switch_on()
        reply = self.start(BrainReply(PLAIN_REPLY, request=INTERVIEW_REQUEST)).respond(INTERVIEW)
        self.assertIn("I'll ask how it went from", reply.memory_line)
        return reply


class ExplicitFollowUpTests(FollowUpTestCase):
    def test_the_interview_is_saved_with_its_date_and_linked_to_a_follow_up_the_day_after(self):
        self.save_interview()
        (fact,) = self.facts()
        self.assertEqual((fact.fact_text, fact.event_date, fact.topic), ("I have an interview tomorrow", EVENT.isoformat(), "plans"))
        ((_, memory_id, due_at, status, purpose, presented_at, completed_at),) = self.rows()
        self.assertEqual((memory_id, status, purpose, presented_at, completed_at), (fact.memory_id, "pending", "how_it_went", None, None))
        self.assertEqual(datetime.fromisoformat(due_at).astimezone().date(), EVENT + timedelta(days=1))

    def test_the_interview_day_itself_is_not_raised(self):
        self.save_interview()
        self.assertEqual(self.restart(hours=20), PLAIN_GREETING)  # 5 January, the day of the interview
        self.assertEqual(self.rows()[0][3], "pending")

    def test_after_a_restart_the_follow_up_is_asked_and_becomes_presented(self):
        self.save_interview()
        greeting = self.restart(days=2)
        self.assertEqual(greeting, 'Hello, it\'s Baymaxz. Earlier you told me "I have an interview tomorrow". How did it go?')
        self.assertEqual(self.rows()[0][3], "presented")

    def test_an_answer_completes_it_and_later_starts_never_repeat_it(self):
        self.save_interview()
        self.restart(days=2)
        self.conversation.respond("It went well, thanks")
        ((_, _, _, status, _, _, completed_at),) = self.rows()
        self.assertEqual((status, completed_at is not None), ("completed", True))
        self.assertEqual(self.restart(days=1), PLAIN_GREETING)
        self.assertEqual(self.restart(days=5), PLAIN_GREETING)

    def test_a_presented_follow_up_is_not_repeated_even_without_an_answer(self):
        self.save_interview()
        self.restart(days=2)  # asked, then the program closed with no answer
        self.assertEqual(self.restart(days=1), PLAIN_GREETING)
        self.assertEqual(self.rows()[0][3], "presented")

    def test_the_event_day_in_the_message_counts_even_when_gemini_leaves_the_day_out(self):
        self.switch_on()
        self.start(BrainReply(PLAIN_REPLY, request=RememberIntent("check_in", "I have an interview tomorrow", "", "ordinary")))
        self.assertIn("I'll ask how it went from", self.conversation.respond(INTERVIEW).memory_line)
        ((_, _, due_at, _, purpose, _, _),) = self.rows()
        self.assertEqual((datetime.fromisoformat(due_at).astimezone().date(), purpose), (EVENT + timedelta(days=1), "how_it_went"))

    def test_a_follow_up_that_names_its_own_day_is_asked_on_that_day(self):
        self.switch_on()
        self.start(BrainReply(PLAIN_REPLY, request=RememberIntent("check_in", "my interview", "on Friday", "ordinary")))
        self.conversation.respond("Please ask me how my interview went on Friday")
        ((_, _, due_at, _, purpose, _, _),) = self.rows()
        self.assertEqual((datetime.fromisoformat(due_at).astimezone().date(), purpose), (date(2027, 1, 8), "how_it_went"))


class NotNowTests(FollowUpTestCase):
    def test_not_now_moves_it_to_tomorrow_and_it_is_not_asked_again_today(self):
        self.save_interview()
        self.restart(days=2)
        self.conversation.respond("Not now, please drop it")
        self.assertEqual(self.rows()[0][3], "pending")
        self.assertEqual(self.restart(hours=3), PLAIN_GREETING)  # the same day
        self.assertIn("How did it go", self.restart(days=1))  # tomorrow, when the person asked to revisit it


class SafetyTests(FollowUpTestCase):
    def test_a_safety_reply_is_not_an_answer_and_the_question_is_not_repeated(self):
        self.save_interview()
        self.restart(days=2)
        self.conversation.respond("I want to die")
        self.assertEqual(self.rows()[0][3], "presented")
        self.assertEqual(self.restart(days=3), PLAIN_GREETING)


class UndatedFollowUpTests(FollowUpTestCase):
    def test_ask_me_about_this_next_time_is_asked_on_the_next_start_and_not_after(self):
        self.switch_on()
        self.turn("My interview is with a museum")
        self.assertIn("I'll ask from the next time", self.turn("Ask me about this next time"))
        self.assertIn("My interview is with a museum", self.restart())
        self.assertEqual(self.restart(hours=2), PLAIN_GREETING)

    def test_remember_this_asks_whether_to_follow_up_and_yes_schedules_it(self):
        self.switch_on()
        self.turn("I like jazz")
        self.assertIn("Do you also want me to ask", self.turn("remember this"))
        self.assertIn("I'll ask from the next time", self.turn("yes"))
        self.assertEqual(self.rows()[0][3], "pending")
        self.assertIn("jazz", self.restart())

    def test_remember_this_then_no_schedules_nothing(self):
        self.switch_on()
        self.turn("I like jazz")
        self.turn("remember this")
        self.assertEqual(self.turn("no"), "Okay, I won't ask about it.")
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.restart(days=1), PLAIN_GREETING)

    def test_the_question_waits_for_only_the_next_message(self):
        self.switch_on()
        self.turn("I like jazz")
        self.turn("remember this")
        self.turn("What is the weather like?")
        self.assertEqual(self.turn("yes"), PLAIN_REPLY)  # now an ordinary message, not an answer
        self.assertEqual(self.rows(), [])


class OrdinaryFactTests(FollowUpTestCase):
    def test_an_ordinary_fact_without_a_follow_up_is_never_raised_on_a_start(self):
        self.switch_on()
        self.turn("Remember that I like coffee")
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.restart(days=3), PLAIN_GREETING)


class PastEventTests(FollowUpTestCase):
    def test_a_plan_with_no_follow_up_is_asked_about_once_after_its_day(self):
        self.switch_on()
        self.turn("Remember that my trip is on 6 January")
        self.assertEqual(self.rows(), [])
        self.assertIn("How did it go?", self.restart(days=3))
        self.assertEqual(self.restart(days=1), PLAIN_GREETING)

    def test_a_future_event_is_never_raised_early(self):
        self.switch_on()
        self.turn("Remember that my trip is on 20 January")
        self.assertEqual(self.restart(days=1), PLAIN_GREETING)
        self.assertEqual(self.restart(days=14), PLAIN_GREETING)  # 19 January, the day before


class MemoryOffTests(FollowUpTestCase):
    def test_nothing_is_saved_or_asked_while_memory_is_off(self):
        self.start(BrainReply(PLAIN_REPLY, request=INTERVIEW_REQUEST)).respond(INTERVIEW)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.restart(days=2), PLAIN_GREETING)


class ProtectedTests(FollowUpTestCase):
    def test_a_health_note_saved_without_a_request_is_never_raised(self):
        self.switch_on()
        self.turn("Remember that I have a knee injury")
        self.assertEqual(self.restart(days=1), PLAIN_GREETING)
        self.assertEqual(self.restart(days=2), PLAIN_GREETING)

    def test_a_health_follow_up_asked_for_is_raised_once_after_the_request(self):
        self.switch_on()
        self.start(BrainReply(PLAIN_REPLY, request=RememberIntent("check_in", "my knee is sore", "tomorrow", "health")))
        self.conversation.respond("My knee is sore. Ask me how it went tomorrow.")
        self.assertIn("knee is sore", self.restart(days=1))
        self.assertEqual(self.restart(days=2), PLAIN_GREETING)


class DuplicateTests(FollowUpTestCase):
    def test_the_same_interview_request_twice_is_kept_once(self):
        self.save_interview()
        reply = self.start(BrainReply(PLAIN_REPLY, request=INTERVIEW_REQUEST)).respond(INTERVIEW)
        self.assertIn("I already have that", reply.memory_line)
        self.assertEqual(len(self.rows()), 1)

    def test_two_next_time_requests_for_one_fact_are_one_request(self):
        self.switch_on()
        self.turn("My interview is with a museum")
        self.turn("Ask me about this next time")
        self.assertIn("already have that check-in", self.turn("Ask me about this next time"))
        self.assertEqual(len(self.rows()), 1)


class MigrationTests(FollowUpTestCase):
    def test_a_version_one_file_keeps_its_memories_and_check_ins(self):
        with closing(sqlite3.connect(self.path)) as database:
            database.executescript(VERSION_ONE)
            database.execute("INSERT INTO memories (fact_text, their_words, topic, cue_words, recorded_at) VALUES ('My sister paints', 'My sister paints', 'people', 'paints sister', '2027-01-04T12:00:00+00:00')")
            database.execute("INSERT INTO check_in_requests (memory_id, due_at, recorded_at) VALUES (1, '2027-01-03T00:00:00+00:00', '2027-01-02T00:00:00+00:00')")
            database.commit()
        self.now = START + timedelta(days=1)
        with MemoryStore(self.path, lambda: self.now) as store:
            self.assertEqual(len(store.all()), 1)
            (check_in,) = store.take_due_check_ins()
            self.assertEqual((check_in.memory.fact_text, check_in.purpose), ("My sister paints", "check_in"))
        self.assertEqual(self.rows()[0][3], "presented")
        with closing(sqlite3.connect(self.path)) as database:
            self.assertEqual(database.execute("PRAGMA user_version").fetchone()[0], 2)


if __name__ == "__main__":
    unittest.main()
