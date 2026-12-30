"""Phase 2, step 5: check-ins the person asks for. A stand-in replaces Gemini, and every fact is invented."""

import unittest
from datetime import date, datetime, timedelta, timezone

from baymaxz.check_ins import ALREADY_PAST, ONE_AT_A_TIME, WHICH_DAY, read_check_in_request
from baymaxz.gemini_brain import BrainReply
from baymaxz.memory import MemoryRefused, MemoryStore
from baymaxz.memory_commands import MemoryCommands
from baymaxz.modes import Mode
from tests.test_memory_in_replies import RepliesTestCase

TUESDAY = date(2026, 12, 29)


class ReadingTests(unittest.TestCase):
    def test_the_day_and_the_subject(self):
        for message, day, subject in (
                ("Ask me about my knee on Friday", date(2027, 1, 1), "my knee"),
                ("ask me on Friday about my Thursday interview", date(2027, 1, 1), "my Thursday interview"),
                ("Baymaxz, can you ask me how my interview went tomorrow?", date(2026, 12, 30), "my interview"),
                ("Check in with me about my essay next Friday", date(2027, 1, 8), "my essay"),
                ("Ask me about it in 3 days", date(2027, 1, 1), "it"),
                ("Check in with me tomorrow, please.", date(2026, 12, 30), ""),
                ("check on me in two weeks", date(2027, 1, 12), ""),
                ("Ask me how I\u2019m doing on 4 January", date(2027, 1, 4), ""),
                ("check in with me next time", TUESDAY, ""),
                ("Check in with me on Tuesday", date(2027, 1, 5), "")):
            found = read_check_in_request(message, TUESDAY)
            self.assertEqual((found.day, found.subject, found.problem), (day, subject, ""), message)

    def test_an_unclear_day_is_asked_about_and_never_guessed(self):
        for message, problem in (("Check in with me", WHICH_DAY), ("check in with me soon", WHICH_DAY), ("Ask me about my trip on 31 February", WHICH_DAY),
                                 ("Check in with me every day", ONE_AT_A_TIME), ("Ask me about my knee every Friday", ONE_AT_A_TIME), ("Check in with me on 3 January 2020", ALREADY_PAST)):
            self.assertEqual(read_check_in_request(message, TUESDAY).problem, problem, message)

    def test_remember_about_something_means_ask_me(self):
        """Reported on 29 December 2026: these went to Gemini, which said it would remember, and nothing was saved."""
        for message, day in (("Remember about my interview", TUESDAY), ("Please remember about my interview tomorrow", date(2026, 12, 30)), ("can you remember about my interview?", TUESDAY),
                             ("I want you to remember about my interview", TUESDAY), ("Remember to ask me about my interview", TUESDAY), ("Don\u2019t forget to ask me about my interview on Friday", date(2027, 1, 1)),
                             ("Remind me about my interview tomorrow", date(2026, 12, 30))):
            found = read_check_in_request(message, TUESDAY)
            self.assertEqual((found.day, found.subject, found.problem), (day, "my interview", ""), message)
        self.assertEqual(read_check_in_request("Remember to ask me about my interview later", TUESDAY).problem, WHICH_DAY)

    def test_ordinary_talk_is_left_alone(self):
        for message in ("Ask me anything", "Ask me tomorrow", "Ask me again tomorrow", "Ask me about my day", "Ask me about my day today", "My boss will ask me about it tomorrow",
                        "I check in at the hotel on Friday", "Don't ask me about my knee", "She always asks me about my job", "They want to check in with me tomorrow", "Remember to call mum tomorrow", "I remember about the interview", "That song reminds me about home", "Do you remember about my interview?"):
            self.assertIsNone(read_check_in_request(message, TUESDAY), message)


class CheckInTestCase(RepliesTestCase):
    """The commands use the real clock, so "now" starts there and tests move it forward."""

    def setUp(self):
        super().setUp()
        self.now = datetime.now(timezone.utc)
        self.commands = self.open()

    def open(self, *replies):
        self.conversation = self.start(*replies)
        return MemoryCommands(self.conversation, self.path)

    def ask(self, message):
        self.commands.answer("/memory on")
        return self.commands.answer(message)

    def later(self, days, *replies):
        self.now += timedelta(days=days)
        self.commands = self.open(*replies)
        return self.conversation.greet()

    def stored(self):
        with MemoryStore(self.path, lambda: self.now) as store:
            return store.all(), store.waiting_check_ins()


class AskingTests(CheckInTestCase):
    def test_nothing_is_saved_while_memory_is_off(self):
        self.assertIn("Memory is off", self.commands.answer("Check in with me tomorrow"))
        self.assertFalse(self.path.exists())
        self.commands.answer("/memory on")
        self.commands.answer("/memory off")
        for message in ("Check in with me tomorrow", "Ask me about my knee tomorrow"):
            self.assertIn("Memory is off", self.commands.answer(message))
        self.assertEqual(self.stored(), ([], []))
        with MemoryStore(self.path) as store, self.assertRaises(MemoryRefused):
            store.request_check_in(self.now)

    def test_it_is_asked_on_the_day_and_only_once(self):
        self.assertIn('about "my interview"', self.ask("Ask me about my interview in 2 days"))
        self.assertIn("How are you today", self.later(1))
        self.assertIn('check in about "my interview"', self.later(1))
        self.assertIn("How are you today", self.later(1))

    def test_a_late_opening_still_gets_it(self):
        self.ask("Check in with me tomorrow")
        self.assertIn("You asked me to check in. How are you today?", self.later(6))

    def test_several_are_asked_together_so_none_is_lost(self):
        self.ask("Ask me about my interview tomorrow")
        self.ask("Ask me about my garden tomorrow")
        self.ask("Check in with me tomorrow")
        self.assertIn('"my interview" and "my garden"', self.later(2))
        self.assertEqual(self.stored()[1], [])

    def test_a_known_fact_is_used_only_when_it_clearly_fits(self):
        self.save("My interview is at the library")
        self.ask("Ask me about my interview tomorrow")
        self.assertEqual(len(self.stored()[0]), 1)
        self.ask("Ask me about my library books tomorrow")
        self.assertEqual([memory.fact_text for memory in self.stored()[0]], ["My interview is at the library", "my library books"])

    def test_this_means_the_last_thing_they_said(self):
        self.commands.answer("/memory on")
        self.assertIn("not sure what", self.commands.answer("Ask me about this tomorrow"))
        self.conversation.respond("My interview is with a museum")
        self.commands.answer("Ask me about this tomorrow")
        self.assertIn("My interview is with a museum", self.later(1))

    def test_a_plan_is_not_asked_about_a_second_time(self):
        day = self.now.date() + timedelta(days=2)
        self.save("My interview is at the museum", topic="plans", event_date=day)
        self.ask("Ask me about my interview in 3 days")
        self.assertIn("check in about", self.later(4))
        self.assertIn("How are you today", self.later(1))

    def test_notes_last_until_the_check_in_and_then_go(self):
        self.save("My knee is sore", recent=True)  # would go after 14 days
        self.ask("Ask me about my knee in 30 days")
        self.ask("Ask me about my interview in 30 days")
        self.assertIn('"My knee is sore" and "my interview"', self.later(31))
        self.now += timedelta(days=20)
        self.assertEqual(self.stored(), ([], []))


class HonestyTests(CheckInTestCase):
    def test_saving_a_fact_says_whether_he_will_ask(self):
        self.commands.answer("/memory on")
        self.assertIn("won't ask about it", self.commands.answer("Remember my interview is at the museum"))
        self.assertIn("ask how it went", self.commands.answer("Don't forget my interview tomorrow"))
        self.assertIn("Saved", self.commands.answer("I want you to remember my job is at the library"))

    def test_gemini_cannot_claim_to_remember(self):
        for claim in ("I'll remember that.", "I will keep that in mind.", "I won't forget.", "I've noted your interview.", "Yes, I have your interview saved.", "I've got that in mind.", "Yes, I remember your interview.", "I'll ask you about it tomorrow.", "I'll remind you.", "I\u2019ll check in with you on Friday."):
            conversation = self.start(f"An interview is a big thing to have coming up. {claim}")
            reply = conversation.respond("I have an interview soon and you should keep it in mind")
            self.assertNotIn(claim.replace("\u2019", "'"), reply.text.replace("\u2019", "'"), claim)
            self.assertIn("claims or promises", " ".join(reply.faults_found), claim)

    def test_honest_wording_is_allowed(self):
        text = "I can't save things by myself. Typing \"ask me about this next time\" by itself makes me ask."
        self.assertEqual(self.start(BrainReply(text, mode=Mode.EVERYDAY)).respond("Will you keep my interview in mind?").faults_found, ())


class ControlTests(CheckInTestCase):
    def test_they_can_be_seen_exported_and_cancelled(self):
        self.ask("Ask me about my interview tomorrow")
        self.ask("Check in with me tomorrow")
        shown = self.commands.answer("/memory")
        self.assertIn("about memory 1", shown)
        self.assertIn("ask how you are", shown)
        self.assertIn("Cancelled 2 check-ins", self.commands.answer("/forget check-ins"))
        self.assertIn("no check-ins", self.commands.answer("/forget check-ins"))
        self.assertIn("How are you today", self.later(2))
        self.assertEqual(len(self.stored()[0]), 1)

    def test_deleting_the_fact_removes_its_check_in(self):
        self.ask("Ask me about my interview tomorrow")
        self.commands.answer("/forget 1")
        self.assertIn("Hello, I'm Baymaxz", self.later(2))

    def test_deleting_it_after_the_greeting_removes_the_opening(self):
        self.ask("Ask me about my interview tomorrow")
        self.later(1)
        self.commands.answer("/forget 1")
        self.conversation.respond("It went well")
        self.assertNotIn("interview", self.brain.everything_sent())

    def test_switching_memory_off_stops_it(self):
        self.ask("Check in with me tomorrow")
        self.commands.answer("/memory off")
        self.assertIn("Hello, I'm Baymaxz", self.later(2))


class ProtectedTests(CheckInTestCase):
    def test_a_protected_subject_never_reaches_gemini_because_of_a_check_in(self):
        for subject, word in (("my knee", "knee"), ("my breakup with Maya", "Maya"), ("my grandmother's funeral", "funeral"), ("the thing with Zed", "Zed")):
            with self.subTest(subject):
                self.ask(f"Ask me about {subject} tomorrow")
                self.assertIn(word, self.later(2))
                self.assertEqual(self.brain.requests, [])
                self.conversation.respond("A little better, thanks")
                sent = self.brain.everything_sent()
                self.assertNotIn(word, sent)
                self.assertIn("something private", sent)

    def test_an_ordinary_subject_goes_along(self):
        self.ask("Ask me about my interview tomorrow")
        self.later(1)
        self.conversation.respond("It went well")
        self.assertIn('"my interview"', self.brain.everything_sent())

    def test_an_answer_about_a_symptom_may_get_safety_wording(self):
        self.ask("Ask me about my knee tomorrow")
        self.later(1, BrainReply("I'm sorry it's worse. How long has it been like this?", mode=Mode.SAFETY))
        self.assertEqual(self.conversation.respond("Worse than before").mode, Mode.SAFETY)

    def test_a_number_after_a_pain_check_in_is_a_pain_score(self):
        self.ask("Ask me about my knee pain tomorrow")
        self.later(1)
        self.assertEqual(self.conversation.respond("9").source, "local safety")


class CrisisTests(CheckInTestCase):
    def test_after_a_crisis_only_the_day_is_kept(self):
        self.commands.answer("/memory on")
        self.conversation.respond("I want to die")
        self.assertIsNone(self.commands.answer("Check in with me tomorrow"))  # help comes first
        self.conversation.respond("I'm safe")
        self.assertIn("don't keep the subject", self.commands.answer("Ask me about tonight tomorrow"))
        self.assertIn("ask how you are", self.commands.answer("Check in with me tomorrow"))
        memories, waiting = self.stored()
        self.assertEqual((memories, [check_in.memory for check_in in waiting]), ([], [None]))
        self.assertEqual(self.later(1), "Hello, it's Baymaxz. You asked me to check in. How are you today?")

    def test_danger_in_a_request_gets_the_safety_reply(self):
        self.commands.answer("/memory on")
        for message in ("Ask me about my chest pain tomorrow", "Check in with me about wanting to kill myself tomorrow"):
            self.assertIsNone(self.commands.answer(message), message)
            self.assertEqual(self.start().respond(message).source, "local safety", message)
        self.assertEqual(self.stored(), ([], []))

    def test_private_details_are_refused(self):
        self.assertIn("Nothing was changed", self.ask("Ask me about my password tomorrow"))
        self.assertEqual(self.stored(), ([], []))


if __name__ == "__main__":
    unittest.main()
