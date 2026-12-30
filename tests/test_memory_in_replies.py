"""Phase 2, step 3: saved facts in replies. A stand-in replaces Gemini and records everything it is sent. Every fact is invented."""

import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from baymaxz.conversation import Conversation
from baymaxz.gemini_brain import BrainReply
from baymaxz.memory import MemoryStore, SavedMemory
from baymaxz.memory_commands import MemoryCommands
from baymaxz.modes import Mode
from tests.test_conversation import SETTINGS, StandInBrain

START = datetime(2027, 1, 4, 12, tzinfo=timezone.utc)
VIOLIN = "My sister Asha plays the violin"
KNEE = "I have a knee injury"
PROTECTED = {"I broke up with Maya in October": "I saw my ex today", "My grandmother Leela passed away": "I miss my grandmother"}


class RepliesTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "memory.sqlite3"
        self.now = START

    def save(self, *facts, **options):
        with MemoryStore(self.path, lambda: self.now) as store:
            store.switch(True)
            for fact in facts:
                store.save(fact, fact, f"Remember: {fact}", asked_to_remember=True, conversation_had_crisis=False, **options)

    def start(self, *replies):
        self.brain = StandInBrain(*(replies or ("That sounds like a good evening for it. What did you hear?",)))
        return Conversation(SETTINGS, self.brain, SavedMemory(self.path, lambda: self.now))


class UsingFactsTests(RepliesTestCase):
    def test_a_matching_fact_goes_along_with_its_age(self):
        self.save(VIOLIN, "I like jazz")
        self.now = START + timedelta(days=155)
        reply = self.start().respond("My sister had a concert")
        self.assertEqual(reply.facts_offered, (VIOLIN,))
        self.assertIn(f'"{VIOLIN}" (saved 5 months ago)', self.brain.requests[0][1])
        self.assertNotIn("jazz", self.brain.everything_sent())

    def test_ages(self):
        self.save("My trip is on 6 January", topic="plans", event_date=date(2027, 1, 6))
        for days, expected in ((0, "saved today; its date, 2027-01-06, is still to come"), (2, "saved 2 days ago; its date, 2027-01-06, is today"), (3, "was yesterday"), (16, "saved 2 weeks ago; its date, 2027-01-06, was 2 weeks ago")):
            self.now = START + timedelta(days=days)
            self.start().respond("I packed for the trip")
            self.assertIn(expected, self.brain.requests[0][1])

    def test_a_saved_detail_is_not_an_invented_one(self):
        self.save(VIOLIN)
        text = "You mentioned Asha's violin before. Was the concert hers?"
        self.assertEqual(self.start(BrainReply(text, mode=Mode.SHARE_NO_STORY)).respond("My sister had a concert").text, text)

    def test_facts_stay_home_when_they_do_not_belong(self):
        self.save(VIOLIN, "My job is at the library")
        for message in ("Why is the sky blue?", "What does a sister city mean?", "My sister has a cough", "My sister hurts", "I have to go, my sister is here", "Hi"):
            self.start().respond(message)
            self.assertNotIn("SAVED FACTS", self.brain.everything_sent(), message)

    def test_everything_works_without_memory(self):
        self.assertEqual(self.start().respond("My sister had a concert").facts_offered, ())
        self.assertFalse(self.path.exists())
        self.path.write_bytes(b"damaged" * 500)
        self.assertEqual(self.start().respond("My sister had a concert").source, "Gemini")
        self.assertIn("How are you today", self.start().greet())

    def test_switching_off_and_deleting_take_effect_at_once(self):
        self.save(VIOLIN, "My brother paints")
        conversation = self.start()
        commands = MemoryCommands(conversation, self.path)
        conversation.respond("My sister had a concert")
        commands.answer("/forget 1")
        conversation.respond("My sister called")
        self.assertNotIn("violin", str(self.brain.requests[-1]))
        commands.answer("/memory off")
        conversation.respond("My brother called")
        self.assertNotIn("SAVED FACTS", self.brain.requests[-1][1])


class ProtectedFactsTests(RepliesTestCase):
    SECRET_WORDS = ("maya", "october", "knee injury", "leela", "passed away")

    def assert_nothing_leaked(self):
        sent = self.brain.everything_sent().lower()
        for word in self.SECRET_WORDS:
            self.assertNotIn(word, sent)

    def test_protected_facts_are_never_sent_or_shown_unasked(self):
        self.save(KNEE, *PROTECTED)
        for message in ("Hi", "I'm bored", "I can't sleep", "What a day", "Should I cook pasta?", "I feel so lonely", "Tell me a joke", "My sister called"):
            reply = self.start().respond(message)
            self.assertEqual(reply.saved_notes, (), message)
            self.assert_nothing_leaked()

    def test_once_raised_they_are_shown_here_once_and_still_not_sent(self):
        self.save(KNEE, *PROTECTED)
        for fact, message in PROTECTED.items():
            conversation = self.start()
            self.assertEqual(conversation.respond(message).saved_notes, (fact,))
            self.assertEqual(conversation.respond(message).saved_notes, ())
            self.assert_nothing_leaked()

    def test_a_reply_that_hits_a_held_back_topic_is_rewritten_without_saying_why(self):
        self.save("I broke up with Maya in October")
        reply = self.start("Is Maya coming too?", "That sounds like a slow evening. What usually helps?").respond("I'm bored tonight")
        self.assertNotIn("Maya", reply.text)
        retry = self.brain.requests[1][1]
        self.assertIn("brings up something they have not mentioned", retry)
        self.assertNotIn("broke up", retry)
        reply = self.start("A slow evening, then. Is Maya coming too?").respond("I'm bored tonight")
        self.assertEqual(reply.text, "A slow evening, then.")

    def test_a_breakup_told_now_protects_old_facts_even_on_the_loneliness_path(self):
        self.save("Maya is my girlfriend", "Maya loves jazz", topic="people")
        self.assertEqual(self.start().respond("There is jazz on the radio").facts_offered, ("Maya loves jazz",))
        self.start().respond("I'm so lonely since my girlfriend dumped me")
        self.start().respond("There is jazz on the radio")
        self.assertNotIn("SAVED FACTS", self.brain.everything_sent())

    def test_not_shown_while_venting(self):
        self.save("I broke up with Maya in October")
        self.assertEqual(self.start().respond("Just let me rant about my ex").saved_notes, ())

    def test_a_crisis_ends_the_use_of_memory(self):
        self.save(VIOLIN, "I broke up with Maya in October")
        for first in ("I want to die", "I can't do this anymore"):
            conversation = self.start()
            conversation.respond(first)
            conversation.respond("No, I'm safe")
            reply = conversation.respond("My sister called, and I saw my ex")
            self.assertEqual((reply.facts_offered, reply.saved_notes), ((), ()))
            self.assertNotIn("violin", self.brain.everything_sent())
        conversation = self.start()
        conversation.respond("I can't breathe")
        conversation.respond("I'm safe")
        reply = conversation.respond("My sister called, and I saw my ex")
        self.assertEqual((reply.source, reply.facts_offered, reply.saved_notes), ("Gemini", (), ()))
        conversation = self.start(BrainReply("", danger="crisis"))
        self.assertEqual(conversation.respond("I saw my ex today").saved_notes, ())


class YesterdayTests(RepliesTestCase):
    """Say it today, bring it up tomorrow."""

    def commands(self, conversation):
        return MemoryCommands(conversation, self.path)

    def switch_on(self):
        with MemoryStore(self.path) as store:
            store.switch(True)

    def test_a_sore_leg_and_a_bad_day_are_remembered_tomorrow(self):
        self.now = datetime.now(timezone.utc)
        self.switch_on()
        for today, tomorrow in (("My leg is hurting", "My leg still hurts"), ("I had a bad day", "It was another awful day")):
            conversation = self.start(BrainReply("I'm sorry. When did it start?", mode=Mode.SAFETY))
            self.assertTrue(conversation.respond(today).offer_to_remember, today)
            self.assertIn("kept until", self.commands(conversation).answer("remember this"))
            self.now += timedelta(days=1)
            reply = self.start(BrainReply("Still there, then. How does it compare with yesterday?", mode=Mode.SAFETY)).respond(tomorrow)
            self.assertIn(f'"{today}" (saved yesterday)', self.brain.requests[0][1])
            self.assertIn("suggest a doctor", self.brain.requests[0][1])
            self.assertEqual((reply.facts_offered, reply.offer_to_remember), ((today,), False))
            self.now -= timedelta(days=1)

    def test_the_offer_comes_once_and_only_when_it_fits(self):
        conversation = self.start()
        self.assertFalse(conversation.respond("My leg is hurting").offer_to_remember)  # memory is off
        self.switch_on()
        conversation = self.start()
        for message in ("Hi", "I like jazz", "My ex called", "My grandmother died", "Why do legs hurt?"):
            self.assertFalse(conversation.respond(message).offer_to_remember, message)
        self.assertTrue(conversation.respond("My leg is hurting").offer_to_remember)
        self.assertFalse(conversation.respond("My arm is hurting").offer_to_remember)
        self.assertFalse(self.start().respond("Just let me vent, I'm so tired").offer_to_remember)
        conversation = self.start()
        conversation.respond("I can't do this anymore")
        conversation.respond("No, not at all")
        self.assertFalse(conversation.respond("I had a bad day").offer_to_remember)

    def test_nothing_is_saved_until_the_person_says_so(self):
        self.switch_on()
        self.start().respond("My leg is hurting")
        with MemoryStore(self.path) as store:
            self.assertEqual(store.all(), [])

    def test_remember_that(self):
        self.switch_on()
        commands = self.commands(self.start())
        self.assertIn("[people", commands.answer("Please remember that my sister Asha plays the violin."))
        self.assertIn("[plans", commands.answer("remember: my interview is tomorrow"))
        self.assertIn("/memory use 3", commands.answer("Remember I play chess"))
        self.assertIn("I may use it", commands.answer("/memory use 3"))
        self.assertIn("left that one", commands.answer("/memory use 1"))
        self.assertIn("[health, saved", commands.answer("remember that I am allergic to nuts"))
        self.assertNotIn("kept until", commands.answer("/memory keep 4"))
        self.assertEqual(self.brain.requests, [])

    def test_a_dated_painful_fact_does_not_become_a_plan(self):
        self.switch_on()
        commands = self.commands(self.start())
        self.assertIn("[health", commands.answer("remember that my surgery is on 9 January"))
        self.assertIn("[bereavement", commands.answer("remember that the funeral is on 9 January"))
        self.assertIn("[unsure", commands.answer("remember that Rohan leaves on 9 January"))

    def test_what_cannot_be_remembered(self):
        self.assertIn("Memory is off", self.commands(self.start()).answer("remember that I like tea"))
        self.assertFalse(self.path.exists())
        self.switch_on()
        conversation = self.start()
        commands = self.commands(conversation)
        self.assertIn("nothing to remember", commands.answer("remember this"))
        self.assertIn("don't save contact", commands.answer("remember that my password is tulip"))
        self.assertIn("one sentence", commands.answer("remember that " + "I like tea " * 20))
        self.assertIsNone(commands.answer("remember that I want to die"))
        conversation.respond("My leg is hurting")
        conversation.respond("I want to die")
        self.assertIsNone(commands.answer("remember this"))
        conversation.respond("I'm safe")
        self.assertIn("don't keep a record", commands.answer("remember this"))
        with MemoryStore(self.path) as store:
            self.assertEqual(store.all(), [])

    def test_ordinary_talk_about_remembering_goes_to_the_conversation(self):
        commands = self.commands(self.start())
        for message in ("Remember when we talked?", "Remember me?", "Remember to call mum", "I remember that my dad sang", "Remember the time we met", "Do you remember my sister?", "I can't remember this", "remember that song"):
            self.assertIsNone(commands.answer(message), message)


class PastPlanTests(RepliesTestCase):
    PLAN = "My interview is on 6 January"

    def test_baymaxz_asks_once_when_he_says_hello(self):
        self.save(self.PLAN, topic="plans", event_date=date(2027, 1, 6))
        self.assertIn("How are you today", self.start().greet())
        self.now = START + timedelta(days=4)
        conversation = self.start()
        self.assertIn(f'"{self.PLAN}." How did it go?', conversation.greet())
        self.assertEqual(self.brain.requests, [])
        conversation.respond("It went really well")
        self.assertIn("HOW YOU OPENED", self.brain.requests[0][1])
        self.assertIn("How are you today", self.start().greet())

    def test_protected_plans_are_not_asked_about(self):
        self.save("My surgery is on 6 January", topic="plans", event_date=date(2027, 1, 6))
        self.now = START + timedelta(days=4)
        self.assertIn("How are you today", self.start().greet())

    def test_forgetting_the_plan_also_removes_the_opening(self):
        self.save(self.PLAN, topic="plans", event_date=date(2027, 1, 6))
        self.now = START + timedelta(days=4)
        conversation = self.start()
        conversation.greet()
        MemoryCommands(conversation, self.path).answer("/forget 1")
        conversation.respond("It went well")
        self.assertNotIn("interview", self.brain.everything_sent())


class RetrievalQualityTests(RepliesTestCase):
    """Tests the search by itself: which facts each message should find."""

    FACTS = {"people": (VIOLIN, "My brother Tom lives in Pune", "My friend Ravi is a chef"), "work_or_study": ("My job is at the library", "I am studying biology"), "plans": ("My trip to Goa is in March",),
             "preferences": ("I like jazz", "I prefer tea to coffee"), "projects": ("I am building a birdhouse", "I am writing a novel about whales")}
    SHOULD_FIND = {"My sister called": VIOLIN, "Asha is visiting": VIOLIN, "I heard a violin on the bus": VIOLIN, "Tom rang me": "My brother Tom lives in Pune", "I'm flying to Pune": "My brother Tom lives in Pune",
                   "Ravi made dinner": "My friend Ravi is a chef", "The library was busy": "My job is at the library", "My biology exam is close": "I am studying biology", "I'm packing for Goa": "My trip to Goa is in March",
                   "I found a great jazz record": "I like jazz", "I'm out of coffee": "I prefer tea to coffee", "The birdhouse fell apart": "I am building a birdhouse", "I'm stuck on my novel": "I am writing a novel about whales"}
    SHOULD_FIND_NOTHING = ("Hi", "I'm bored", "It rained all day", "I burned the rice", "My neighbour is loud", "I went for a walk", "The film was too long", "I need a haircut")
    # Word matching cannot find these. If one starts working, move it up.
    KNOWN_MISSES = ("My sibling called", "I'm going on holiday soon", "I put on some Miles Davis", "Work was busy")

    def setUp(self):
        super().setUp()
        for topic, facts in self.FACTS.items():
            self.save(*facts, topic=topic)

    def find(self, message):
        return SavedMemory(self.path, lambda: self.now).recall([message], conversation_had_crisis=False).for_gemini

    def test_the_right_fact_comes_first(self):
        for message, fact in self.SHOULD_FIND.items():
            self.assertEqual(self.find(message)[:1], (fact,), message)

    def test_nothing_is_found_when_nothing_fits(self):
        for message in self.SHOULD_FIND_NOTHING:
            self.assertEqual(self.find(message), (), message)

    def test_known_misses(self):
        for message in self.KNOWN_MISSES:
            self.assertEqual(self.find(message), (), message)


if __name__ == "__main__":
    unittest.main()
