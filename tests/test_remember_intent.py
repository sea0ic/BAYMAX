"""Requests to remember, in any wording. A stand-in plays Gemini, so these test what this computer does with what Gemini claims."""

import json
import unittest
from datetime import date, datetime, timedelta, timezone
from itertools import product

from baymaxz.gemini_brain import BrainReply, BrainUnavailable, read_labelled_reply
from baymaxz.memory import MemoryStore
from baymaxz.memory_commands import MemoryCommands
from baymaxz.modes import Mode
from baymaxz.remember_intent import RememberIntent, decide, plainly_asks, read_intent
from tests.test_memory_in_replies import RepliesTestCase

TUESDAY = date(2026, 12, 29)
SECOND_ROUND = "Tomorrow I have a second round so remember to ask me again"


def heard(intent, subject="", when="", note_type="ordinary"):
    return RememberIntent(intent, subject, when, note_type)


class IntentTestCase(RepliesTestCase):
    def setUp(self):
        super().setUp()
        self.now = datetime.now(timezone.utc)
        self.today = self.now.astimezone().date()
        self.switch(True)

    def switch(self, on):
        with MemoryStore(self.path, lambda: self.now) as store:
            store.switch(on)

    def say(self, message, request=None, danger="none", mode=Mode.EVERYDAY, text="Good to know."):
        """One message in a new conversation, as the app handles it."""
        self.conversation = self.start(BrainReply(text, danger, mode, request))
        self.commands = MemoryCommands(self.conversation, self.path)
        return self.commands.answer(message) or self.conversation.respond(message).memory_line

    def stored(self):
        with MemoryStore(self.path, lambda: self.now) as store:
            return [memory.fact_text for memory in store.all()], [datetime.fromisoformat(waiting.due_at).astimezone().date() for waiting in store.waiting_check_ins()]


class ExampleTests(IntentTestCase):
    def test_the_three_that_failed_before(self):
        tomorrow = self.today + timedelta(days=1)
        self.assertEqual(self.say(SECOND_ROUND, heard("check_in", "a second round", "Tomorrow")), f'[Saved: "a second round", I\'ll ask from {tomorrow:%A} {tomorrow}]')
        self.assertEqual(self.stored(), (["a second round"], [tomorrow]))
        self.assertIn('[Saved: "My exam is on Monday", I\'ll ask how it went after Monday', self.say("My exam is on Monday, don't forget!", heard("remember", "My exam is on Monday", "on Monday")))
        self.assertIn('[Saved: "I hate mushrooms"', self.say("Keep in mind that I hate mushrooms", heard("remember", "I hate mushrooms")))

    def test_the_three_that_worked_still_never_need_gemini(self):
        for message, expected in (("Remember about my dentist appointment", '[Saved: "my dentist appointment", I\'ll ask from the next time you open me]'),
                                  ("Remind me about the plumber tomorrow", '[Saved: "the plumber", I\'ll ask from '), ("Remember I like mango juice", '[Saved: "I like mango juice"')):
            self.assertIn(expected, self.say(message))
            self.assertEqual(self.brain.requests, [], message)

    def test_it_is_asked_on_the_day_and_once(self):
        self.say(SECOND_ROUND, heard("check_in", "second round", "Tomorrow"))
        self.now += timedelta(days=1)
        self.assertIn('check in about "second round"', self.start().greet())
        self.assertIn("How are you today", self.start().greet())

    def test_other_subjects_and_wordings(self):
        for message, request in (
                ("I have a pottery class on Friday, ask me how it goes", heard("check_in", "pottery class", "on Friday")),
                ("Make a note that my rent is due Friday", heard("remember", "my rent is due Friday")),
                ("I'd love it if you asked me about my recital next week", heard("check_in", "my recital", "next week")),
                ("My brother is moving to Oslo. Please keep that in mind", heard("remember", "My brother is moving to Oslo")),
                ("The boiler man comes tomorrow and don\u2019t forget to ask me about it", heard("check_in", "The boiler man", "tomorrow")),
                ("My friend Tom is vegetarian, could you remember that?", heard("remember", "My friend Tom is vegetarian"))):
            self.assertTrue(self.say(message, request).startswith("[Saved: "), message)

    def test_the_line_is_shown_and_the_offer_is_not(self):
        conversation = self.start(BrainReply("That sounds sore.", mode=Mode.SAFETY, request=heard("check_in", "my leg", "tomorrow", "health")))
        reply = conversation.respond("My leg is hurting a bit, so please ask me about my leg tomorrow")
        self.assertIn("[Saved: ", reply.memory_line)
        self.assertFalse(reply.offer_to_remember)


class DayTests(unittest.TestCase):
    def test_which_day(self):
        both = "My recital is on Thursday, so ask me about it on Friday"
        for message, when, expected in (
                (SECOND_ROUND, "Tomorrow", date(2026, 12, 30)), (both, "on Friday", date(2027, 1, 1)), (both, "Friday", date(2027, 1, 1)),
                ("I have a second round coming up, please ask me about it", "", TUESDAY),  # no day at all: the next time
                (both, "on Thursday", None), (both, "", None),  # Gemini and the message disagree, or nobody chose
                (SECOND_ROUND, "", None), (SECOND_ROUND, "on Friday", None),
                ("I have a second round coming up, please ask me about it later", "", None),
                ("I have a second round soon, ask me about it on 31 February", "on 31 February", None)):
            subject = "My recital" if message == both else "second round"
            decision = decide(heard("check_in", subject, when), message, TUESDAY)
            self.assertEqual((decision.day, decision.needs_a_day), (expected, expected is None), (message, when))

    def test_a_day_that_has_passed_is_refused(self):
        self.assertIn("already passed", decide(heard("check_in", "my recital", "on 3 January 2020"), "Please ask me about my recital, on 3 January 2020 it was", TUESDAY).problem)


class OneQuestionTests(IntentTestCase):
    MESSAGE = "My recital is on Thursday, so ask me about it soon"

    def ask(self):
        self.line = self.say(self.MESSAGE, heard("check_in", "My recital"), text="A recital is lovely. What will you play?")

    def test_the_answer_saves_it(self):
        self.ask()
        self.assertIn("[Not saved: which day should I ask?", self.line)
        self.assertEqual(self.stored(), ([], []))
        self.assertNotIn("?", self.conversation._last_reply)  # one question, not two
        reply = self.conversation.respond("Tomorrow, please")
        self.assertIn('[Saved: "My recital", I\'ll ask from', reply.memory_line)
        self.assertEqual((len(self.brain.requests), self.stored()), (1, (["My recital"], [self.today + timedelta(days=1)])))

    def test_anything_else_drops_the_question(self):
        self.ask()
        self.conversation.respond("Never mind, I'm off to practise")
        self.assertEqual(self.conversation.respond("Tomorrow").source, "Gemini")
        self.assertEqual(self.stored(), ([], []))

    def test_danger_still_comes_first(self):
        self.ask()
        self.assertEqual(self.conversation.respond("I want to die").source, "local safety")
        self.conversation.respond("I'm safe")
        self.conversation.respond("Tomorrow")
        self.assertEqual(self.stored(), ([], []))


class FalsePositiveTests(IntentTestCase):
    ORDINARY = ("Don't forget to breathe", "Remember to call mum tomorrow", "Do you remember my sister?", "I can't remember my dream", "I remember my first exam", "Remember when we talked about whales?",
                "Don't forget me", "Ask me anything", "My friend Tom is allergic to nuts", "My mum told me: remember your keys", "The sign said don't forget your umbrella", "She always asks me about my job", "I have a second round tomorrow")

    def test_ordinary_talk_is_silent(self):
        for message in self.ORDINARY:
            self.assertFalse(plainly_asks(message), message)
            self.assertEqual(self.say(message), "", message)

    def test_gemini_cannot_turn_ordinary_talk_into_a_request(self):
        for message, intent in product(self.ORDINARY, ("remember", "check_in")):
            line = self.say(message, heard(intent, message.rstrip("?")))
            self.assertTrue(line.startswith("[Not saved: "), (message, line))
        self.assertEqual(self.stored(), ([], []))

    def test_being_asked_not_to(self):
        for message in ("Please don't remember my recital", "My recital was awful, so don't ask me about it tomorrow", "Never ask me about my recital, ok? Just remember my name is Kim"):
            self.assertIn("[Not saved: ", self.say(message, heard("check_in", "my recital")), message)
        self.assertEqual(self.stored(), ([], []))

    def test_only_their_own_words(self):
        message = "I have a thing on Friday, so remember to ask me about it"
        for subject in ("my wedding", "a thing with Maya", "it", "", "remember to ask me", "hing"):
            self.assertIn("[Not saved: ", self.say(message, heard("check_in", subject, "on Friday")), subject)
        self.assertEqual(self.stored(), ([], []))

    def test_words_that_would_change_the_meaning(self):
        for message, subject in (("Keep in mind that I don't like jazz", "like jazz"), ("Keep in mind I never eat fish", "eat fish"), ("I used to play chess, keep that in mind", "play chess"), ("Keep in mind that I might move to Oslo", "move to Oslo")):
            self.assertIn("[Not saved: ", self.say(message, heard("remember", subject)), message)
        self.assertIn('[Saved: "I don\'t like jazz"', self.say("Keep in mind that I don't like jazz", heard("remember", "I don't like jazz")))


class RuleTests(IntentTestCase):
    def test_gemini_cannot_weaken_the_topic(self):
        for message, subject, topic in (("I saw a doctor about my knee, please ask me about my knee tomorrow", "my knee", "health"), ("My breakup with Maya is still raw, so ask me about it tomorrow", "My breakup with Maya", "breakup"),
                                        ("My gran's funeral is tomorrow, so remember to ask me", "My gran's funeral", "bereavement"), ("I have a thing with Zed tomorrow, so ask me about it", "thing with Zed", "unsure")):
            self.assertIn("[Saved: ", self.say(message, heard("check_in", subject, "tomorrow", "ordinary")), message)
            with MemoryStore(self.path) as store:
                self.assertEqual(store.all()[-1].topic, topic, message)

    def test_gemini_can_add_protection(self):
        self.say("Keep in mind that I like jazz", heard("remember", "I like jazz", note_type="health"))
        with MemoryStore(self.path) as store:
            self.assertEqual(store.all()[0].topic, "health")

    def test_private_details_are_refused(self):
        for message, subject in (("Keep in mind my password is tulip", "my password is tulip"), ("Make a note that my number is 5550102030", "my number is 5550102030")):
            self.assertIn("[Not saved: I don't save contact details", self.say(message, heard("remember", subject)))
        self.assertEqual(self.stored(), ([], []))

    def test_danger_never_gets_a_line(self):
        for message in ("I want to die, so remember to ask me tomorrow", "My chest hurts, please ask me about it tomorrow"):
            self.assertEqual(self.say(message, heard("check_in", "", "tomorrow")), "", message)
            self.assertEqual(self.brain.requests, [])
        for danger in ("crisis", "possible_crisis", "medical_emergency"):
            self.assertEqual(self.say(SECOND_ROUND, heard("check_in", "second round", "Tomorrow"), danger), "")
        self.assertEqual(self.stored(), ([], []))

    def test_after_a_crisis_only_the_day_can_be_kept(self):
        conversation = self.start(BrainReply("I'm here.", mode=Mode.SAFETY, request=heard("check_in", "second round", "Tomorrow")), BrainReply("Of course.", mode=Mode.SAFETY, request=heard("check_in", "", "tomorrow")))
        conversation.respond("I want to die")
        conversation.respond("I'm safe")
        self.assertIn("[Not saved: I don't keep the subject", conversation.respond(SECOND_ROUND).memory_line)
        self.assertEqual(self.stored(), ([], []))
        self.assertIn("[Saved: a check-in", conversation.respond("It has been a long night, so please check in with me tomorrow").memory_line)
        self.assertEqual(self.stored(), ([], [self.today + timedelta(days=1)]))

    def test_nothing_is_saved_while_memory_is_off(self):
        self.switch(False)
        self.assertIn("[Not saved: Memory is off", self.say(SECOND_ROUND, heard("check_in", "second round", "Tomorrow")))
        self.assertEqual(self.stored(), ([], []))
        self.path.unlink()
        self.assertIn("[Not saved: Memory is off", self.say(SECOND_ROUND, heard("check_in", "second round", "Tomorrow")))
        self.assertFalse(self.path.exists())

    def test_the_same_thing_is_saved_once(self):
        for _ in range(2):
            line = self.say(SECOND_ROUND, heard("check_in", "second round", "Tomorrow"))
        self.assertIn("[Not saved: I already have that", line)
        self.say("Keep in mind that I like jazz", heard("remember", "I like jazz"))
        self.assertIn("already have", self.say("Remember I like jazz"))
        self.say("Keep in mind that I don't like jazz", heard("remember", "I don't like jazz"))  # the opposite is not the same
        self.assertEqual(self.stored()[0], ["second round", "I like jazz", "I don't like jazz"])
        self.assertEqual(len(self.stored()[1]), 1)

    def test_deleting_still_removes_everything(self):
        self.say(SECOND_ROUND, heard("check_in", "second round", "Tomorrow"))
        self.assertIn("deleted", self.commands.answer("/forget 1"))
        self.assertEqual(self.stored(), ([], []))
        self.conversation.respond("Hi")
        self.assertNotIn("second round", str(self.brain.requests[-1]))
        self.now += timedelta(days=2)
        self.assertIn("Hello, I'm Baymaxz", self.start().greet())
        self.say(SECOND_ROUND, heard("check_in", "second round", "Tomorrow"))
        self.commands.answer("/forget everything yes")
        self.assertEqual(self.stored(), ([], []))


class NoSilenceTests(IntentTestCase):
    def test_a_plain_request_that_gemini_missed_is_reported(self):
        self.assertIn("[Not saved: ", self.say(SECOND_ROUND))

    def test_so_is_one_that_gemini_could_not_read(self):
        conversation = self.start()
        def unavailable(*_):
            raise BrainUnavailable("No Gemini today.")
        self.brain.reply = unavailable
        self.assertIn("[Not saved: ", conversation.respond(SECOND_ROUND).memory_line)

    def test_malformed_answers_never_save_and_never_spoil_the_reply(self):
        for request in (None, "remember", [], {}, {"intent": "delete", "subject": "x", "when": ""}, {"intent": "remember", "subject": 5, "when": ""}, {"intent": "none", "subject": "x", "when": "", "note_type": "health"}):
            answer = read_labelled_reply(json.dumps({"danger": "none", "mode": "everyday", "reply": "Hello.", "request": request}))
            self.assertEqual((answer.text, answer.request), ("Hello.", None), request)
        self.assertEqual(read_intent({"intent": "remember", "subject": "x", "when": "", "note_type": "secret"}).note_type, "unsure")


if __name__ == "__main__":
    unittest.main()
