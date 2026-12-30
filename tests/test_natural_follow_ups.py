"""Phase 2: natural-language follow-up requests, in many wordings.

Gemini is replaced by a stand-in that returns the reading Gemini gives for each sentence (its request, subject, when and
whether the person wants to hear how it went). The code's checks are real: the words must be in the message, and the
decision, the file, the day and the greeting are all real. No single sentence is special-cased."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from baymaxz.conversation import Conversation
from baymaxz.gemini_brain import BrainReply
from baymaxz.memory import SavedMemory
from baymaxz.memory_commands import MemoryCommands
from baymaxz.remember_intent import RememberIntent
from tests.test_conversation import SETTINGS, StandInBrain

NOW = datetime(2027, 1, 4, 12, tzinfo=timezone.utc)  # a Monday
NEXT_WEEK = date(2027, 1, 11)  # "next week" from Monday 4 January
FRIDAY = date(2027, 1, 8)
PLAIN_REPLY = "That sounds like a good week to have."


def reading(request_words, subject, when="", asks_how_it_went=False, intent="check_in", note_type="ordinary"):
    """What Gemini says it heard. Never trusted: the code checks every part against the message."""
    return RememberIntent(intent, subject, when, note_type, request_words, asks_how_it_went)


# (what the person typed, what Gemini heard, the day of the event, the day the follow-up is due)
POSITIVE = (
    ("I have an important presentation next week. Make sure you ask me how it went when we talk again.",
     reading("Make sure you ask me how it went when we talk again", "I have an important presentation next week", "next week", True), NEXT_WEEK, NEXT_WEEK + timedelta(days=1)),
    ("My presentation is next week, so follow up with me afterwards.",
     reading("follow up with me afterwards", "My presentation is next week", "next week", True), NEXT_WEEK, NEXT_WEEK + timedelta(days=1)),
    ("I have a presentation on Friday. Could you check on me after it?",
     reading("check on me after it", "I have a presentation on Friday", "on Friday", True), FRIDAY, FRIDAY + timedelta(days=1)),
    ("I'm presenting at work next week, so please come back and see how it went.",
     reading("please come back and see how it went", "I'm presenting at work next week", "next week", True), NEXT_WEEK, NEXT_WEEK + timedelta(days=1)),
    ("Big presentation on Friday! Remind me to ask you how it goes, then.",
     reading("Remind me to ask you how it goes", "Big presentation on Friday", "on Friday", True), FRIDAY, FRIDAY + timedelta(days=1)),
    ("I'm giving a talk on Friday. When it's over, ask me how it went.",
     reading("ask me how it went", "I'm giving a talk on Friday", "on Friday", True), FRIDAY, FRIDAY + timedelta(days=1)),
    ("My interview is on Friday. Let me know how I did, please ask me afterwards.",
     reading("please ask me afterwards", "My interview is on Friday", "on Friday", True), FRIDAY, FRIDAY + timedelta(days=1)),
    ("I have a presentation next week. Please ask me about it after it happens.",
     reading("Please ask me about it after it happens", "I have a presentation next week", "next week", True), NEXT_WEEK, NEXT_WEEK + timedelta(days=1)),
    ("I have a presentation next week, so tell me how it went later.",
     reading("tell me how it went later", "I have a presentation next week", "next week", True), NEXT_WEEK, NEXT_WEEK + timedelta(days=1)),
)

# Ordinary and unclear requests must keep their own days, as before.
SAME_DAY = (
    ("Tomorrow I have a second round so remember to ask me again",
     reading("remember to ask me again", "Tomorrow I have a second round", "Tomorrow"), NOW.date() + timedelta(days=1), None),
)

# Refused: the wording is reported speech, negated, or not a request to Baymaxz. Nothing is saved.
REFUSED = (
    "My mum said to ask me how it went, so I'm telling you about the presentation next week.",
    "Don't ask me how it went after the presentation next week.",
    "My presentation is next week. My teacher will ask me how it went.",
)


class _Answer:
    """A command's answer, shaped like a reply so the tests can read memory_line the same way."""
    def __init__(self, text):
        self.text = text
        self.memory_line = text if text.startswith("[") else ""


class NaturalFollowUpTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "memory.sqlite3"
        self.now = NOW
        self.start()
        self.commands.answer("/memory on")

    def start(self, reply=PLAIN_REPLY):
        self.brain = StandInBrain(reply)
        self.conversation = Conversation(SETTINGS, self.brain, SavedMemory(self.path, lambda: self.now))
        self.commands = MemoryCommands(self.conversation, self.path)

    def say(self, message, heard):
        """Commands are answered first, as in __main__. Everything else goes to Gemini, which is the stand-in here."""
        self.brain.replies = [BrainReply(PLAIN_REPLY, request=heard)]
        answer = self.commands.answer(message)
        if answer is not None:
            return _Answer(answer)
        return self.conversation.respond(message)

    def rows(self):
        with closing(sqlite3.connect(self.path)) as database:
            return database.execute("SELECT memory_id, due_at, purpose, status FROM check_in_requests").fetchall()

    def facts(self):
        with closing(sqlite3.connect(self.path)) as database:
            return database.execute("SELECT fact_text, event_date FROM memories").fetchall()

    def due_day(self, due_at):
        return datetime.fromisoformat(due_at).astimezone().date()


class WordingTests(NaturalFollowUpTests):
    def test_each_wording_saves_the_event_and_asks_the_day_after_it(self):
        for message, heard, event_day, follow_up_day in POSITIVE:
            with self.subTest(message=message):
                self.setUp()
                reply = self.say(message, heard)
                self.assertTrue(reply.memory_line.startswith("[Saved: "), reply.memory_line)
                ((memory_id, due_at, purpose, status),) = self.rows()
                self.assertEqual(self.due_day(due_at), follow_up_day)
                self.assertEqual(status, "pending")
                (fact, stored_event) = self.facts()[0]
                self.assertEqual(stored_event, event_day.isoformat())
                self.assertEqual(purpose, "how_it_went")

    def test_the_follow_up_is_raised_after_a_restart_and_then_completed(self):
        message, heard, _, follow_up_day = POSITIVE[0]
        self.say(message, heard)
        self.now = datetime.combine(follow_up_day, datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=12)
        self.start()
        self.assertEqual(self.conversation.greet(), 'Hello, it\'s Baymaxz. Earlier you told me "I have an important presentation next week". How did it go?')
        self.conversation.respond("It went really well, thanks")
        self.assertEqual(self.rows()[0][3], "completed")
        self.start()
        self.assertNotIn("presentation", self.conversation.greet())

    def test_it_is_not_raised_before_the_event_is_over(self):
        message, heard, event_day, _ = POSITIVE[2]
        self.say(message, heard)
        self.now = datetime.combine(event_day, datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=12)
        self.start()
        self.assertNotIn("presentation", self.conversation.greet())

    def test_a_command_asks_on_the_named_day(self):
        """Commands use the real clock, as the check-in tests do, so only the weekday is fixed here."""
        self.say("Ask me about my recital on Friday", reading("Ask me about my recital on Friday", "my recital", "on Friday"))
        ((_, due_at, purpose, _),) = self.rows()
        self.assertEqual((self.due_day(due_at).weekday(), purpose), (4, "check_in"))

    def test_the_same_day_requests_keep_their_day(self):
        for message, heard, expected_day, _ in SAME_DAY:
            with self.subTest(message=message):
                self.setUp()
                self.say(message, heard)
                ((_, due_at, purpose, _),) = self.rows()
                self.assertEqual((self.due_day(due_at), purpose), (expected_day, "check_in"))


class RefusalTests(NaturalFollowUpTests):
    def test_reported_speech_and_negation_save_nothing(self):
        for message in REFUSED:
            with self.subTest(message=message):
                self.setUp()
                heard = reading("ask me how it went", "the presentation next week", "next week", True)
                reply = self.say(message, heard)
                self.assertTrue(reply.memory_line.startswith("[Not saved: "), reply.memory_line)
                self.assertEqual((self.facts(), self.rows()), ([], []))

    def test_request_words_that_are_not_in_the_message_are_refused(self):
        message = "I have a presentation next week."
        reply = self.say(message, reading("ask me how it went", "I have a presentation next week", "next week", True))
        self.assertTrue(reply.memory_line.startswith("[Not saved: "), reply.memory_line)
        self.assertEqual(self.rows(), [])

    def test_request_words_with_no_request_in_them_are_refused(self):
        message = "I have a presentation next week, and the room is nice."
        reply = self.say(message, reading("the room is nice", "I have a presentation next week", "next week", True))
        self.assertTrue(reply.memory_line.startswith("[Not saved: "), reply.memory_line)
        self.assertEqual(self.rows(), [])

    def test_a_subject_that_is_not_in_the_message_is_refused(self):
        message = "I have a presentation next week. Ask me how it went."
        reply = self.say(message, reading("Ask me how it went", "my big speech", "next week", True))
        self.assertTrue(reply.memory_line.startswith("[Not saved: "), reply.memory_line)
        self.assertEqual((self.facts(), self.rows()), ([], []))


class ValidationTests(NaturalFollowUpTests):
    def test_a_request_with_no_day_anywhere_is_asked_on_the_next_start_not_on_a_guessed_day(self):
        message = "I have a presentation, so ask me how it went."
        self.say(message, reading("ask me how it went", "I have a presentation", "", True))
        ((_, due_at, purpose, _),) = self.rows()
        self.assertEqual((self.due_day(due_at), purpose), (NOW.astimezone().date(), "how_it_went"))
        self.assertEqual(self.facts()[0][1], None)  # no event date was given, so none is invented

    def test_a_day_named_only_in_the_request_is_used_as_it_is(self):
        message = "I have a presentation next week. Ask me how it went on Friday."
        self.say(message, reading("Ask me how it went on Friday", "I have a presentation next week", "on Friday", True))
        ((_, due_at, purpose, _),) = self.rows()
        self.assertEqual((self.due_day(due_at), purpose), (FRIDAY, "how_it_went"))


class CommandTests(NaturalFollowUpTests):
    def test_memory_list_shows_the_same_as_memory(self):
        self.commands.answer("Remember that I like jazz")
        self.assertEqual(self.commands.answer("/memory list"), self.commands.answer("/memory"))

    def test_an_unknown_command_suggests_the_closest_valid_one(self):
        reply = self.commands.answer("/memry")
        self.assertIn("Did you mean /memory?", reply)
        self.assertIn("/forget", reply)
        self.assertIn("It was not sent to Gemini", reply)


if __name__ == "__main__":
    unittest.main()
