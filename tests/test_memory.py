"""Phase 2, step 1: storage, retrieval, the topic rule and deletion. Every fact is invented. Nothing is sent anywhere."""

import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from baymaxz.memory import PROTECTED_TOPICS, MemoryRefused, MemoryStore, Recalled, choose_topic, find_date, memory_path
from baymaxz.modes import Mode
from baymaxz.settings import PROJECT_FOLDER

START = datetime(2027, 1, 4, 12, tzinfo=timezone.utc)


class MemoryTestCase(unittest.TestCase):
    def setUp(self):
        self.now = START
        self.store = MemoryStore(":memory:", now=lambda: self.now)
        self.addCleanup(self.store.close)
        self.store.switch(True)

    def save(self, text, **options):
        options = {"asked_to_remember": True, "conversation_had_crisis": False} | options
        return self.store.save(text, text, options.pop("message", f"Remember this: {text}"), **options)

    def recall(self, *messages, **options):
        return self.store.recall(list(messages), **({"conversation_had_crisis": False} | options))


class StorageTests(MemoryTestCase):
    def test_a_requested_fact_is_saved_with_their_words(self):
        saved = self.store.save("Has a job interview on 9 January", "I have a job interview on 9 January", "Please remember I have a job interview on 9 January.",
                                asked_to_remember=True, conversation_had_crisis=False, topic="plans", event_date=date(2027, 1, 9))
        self.assertEqual((saved.fact_text, saved.their_words, saved.topic, saved.event_date), ("Has a job interview on 9 January", "I have a job interview on 9 January", "plans", "2027-01-09"))
        self.assertEqual(self.store.all(), [saved])

    def test_nothing_is_saved_without_being_asked(self):
        with self.assertRaises(MemoryRefused):
            self.save("My sister is called Asha", asked_to_remember=False)
        self.assertEqual(self.store.all(), [])

    def test_only_what_the_person_said_is_saved(self):
        message = "Remember that my sister plays the violin"
        for fact, words in (("Sister plays the violin", "my sister plays the cello"), ("Sister plays the violin beautifully", "my sister plays the violin"), ("Sister Asha plays the violin", "my sister plays the violin"),
                            ("Sister plays 3 violin", "my sister plays the violin"), ("", "my sister"), ("Sister", "")):
            with self.subTest(fact), self.assertRaises(MemoryRefused):
                self.store.save(fact, words, message, asked_to_remember=True, conversation_had_crisis=False)
        self.assertEqual(self.store.all(), [])

    def test_a_crisis_is_never_saved(self):
        for text in ("I don't want to be alive anymore", "I can't do this anymore", "I took too many pills", "My brother tried suicide", "My uncle killed himself", "My partner hits me", "I used to self-harm", "My father abused me", "My chest hurts"):
            for topic in (None, "people", "health"):
                with self.subTest(text, topic=topic), self.assertRaises(MemoryRefused):
                    self.save(text, topic=topic)
        with self.assertRaises(MemoryRefused):
            self.save("My sister is called Asha", conversation_had_crisis=True)
        with self.assertRaises(MemoryRefused):
            self.save("My sister is called Asha", topic="crisis")
        self.assertEqual(self.store.all(), [])

    def test_the_database_itself_refuses_a_crisis_topic(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.store._database.execute("INSERT INTO memories (fact_text, their_words, topic, cue_words, recorded_at) VALUES ('x', 'x', 'crisis', '', '')")

    def test_private_details_and_scores_are_refused(self):
        for text in ("My password is tulip", "Call me on 555 0100 1234", "I live at 12 Green Park Road", "My email is someone@example.com", "My account number is 12", "My mood is 4 out of 10", "My pain was 3/10"):
            with self.subTest(text), self.assertRaises(MemoryRefused):
                self.save(text)
        self.save("My exam is on 2027-02-01")

    def test_there_are_no_tables_for_tracking(self):
        tables = {name for name, in self.store._database.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}
        self.assertEqual(tables, {"memories", "check_in_requests", "memory_switch"})

    def test_plans_expire_and_other_facts_stay(self):
        self.save("My interview is on 9 January", topic="plans", event_date=date(2027, 1, 9))
        self.save("My sister is called Asha", topic="people")
        self.now = START + timedelta(days=60)
        self.assertEqual(self.recall("The interview went well").for_gemini, ())
        self.assertEqual([memory.fact_text for memory in self.store.all()], ["My sister is called Asha"])

    def test_the_file_is_kept_outside_the_project(self):
        self.assertFalse(memory_path().is_relative_to(PROJECT_FOLDER))
        with self.assertRaises(ValueError):
            MemoryStore(PROJECT_FOLDER / "memory.sqlite3")

    def test_facts_survive_closing_and_opening(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "new" / "test.sqlite3"
            with MemoryStore(path) as store:
                store.switch(True)
                store.save("My sister is called Asha", "My sister is called Asha", "Remember: My sister is called Asha", asked_to_remember=True, conversation_had_crisis=False)
            with MemoryStore(path) as store:
                self.assertEqual((len(store.all()), store.is_on), (1, True))


class SwitchTests(MemoryTestCase):
    def test_memory_is_off_until_switched_on(self):
        with MemoryStore(":memory:") as store:
            self.assertFalse(store.is_on)
            with self.assertRaises(MemoryRefused):
                store.save("My sister paints", "My sister paints", "Remember: My sister paints", asked_to_remember=True, conversation_had_crisis=False)

    def test_switching_off_stops_every_use_but_keeps_control(self):
        saved = self.save("My sister paints")
        self.save("My trip is on 2 January", topic="plans", event_date=date(2027, 1, 2))
        self.store.request_check_in(START)
        self.store.switch(False)
        self.assertEqual((self.recall("my sister"), self.store.take_due_check_ins(), self.store.take_plan_to_ask_about(conversation_had_crisis=False)), (Recalled(), [], None))
        self.assertEqual(len(self.store.all()), 2)
        self.assertTrue(self.store.forget(saved.memory_id))


class PlanTests(MemoryTestCase):
    def ask(self, crisis=False):
        return self.store.take_plan_to_ask_about(conversation_had_crisis=crisis)

    def test_an_ordinary_plan_is_asked_about_once_after_its_day(self):
        self.save("My interview is on 6 January", topic="plans", event_date=date(2027, 1, 6))
        for day in (4, 6):
            self.now = START.replace(day=day)
            self.assertIsNone(self.ask())
        self.now = START.replace(day=8)
        self.assertIsNone(self.ask(crisis=True))
        self.assertEqual(self.ask(), "My interview is on 6 January")
        self.assertIsNone(self.ask())

    def test_protected_plans_and_other_facts_are_never_asked_about(self):
        self.save("My surgery is on 2 January", topic="plans", event_date=date(2027, 1, 2))
        self.save("The funeral is on 2 January", topic="plans", event_date=date(2027, 1, 2))
        self.save("My sister's birthday is 2 January", topic="people", event_date=date(2027, 1, 2))
        self.save("My trip with Maya is on 2 January", topic="plans", event_date=date(2027, 1, 2))
        self.recall("I broke up with Maya")
        self.assertIsNone(self.ask())


class RecentTests(MemoryTestCase):
    def test_a_recent_health_note_goes_after_two_weeks_unless_kept(self):
        self.save("My leg is hurting", recent=True)
        kept = self.save("My wrist is sore", recent=True)
        self.save("I am allergic to nuts")
        self.save("My sister Asha paints", recent=True)
        self.assertIsNone(self.store.keep(kept.memory_id).expires_at)
        self.now = START + timedelta(days=13)
        self.assertEqual(len(self.store.all()), 4)
        self.now = START + timedelta(days=15)
        self.assertEqual([memory.fact_text for memory in self.store.all()], ["My wrist is sore", "I am allergic to nuts", "My sister Asha paints"])

    def test_only_an_unsure_fact_can_be_called_ordinary(self):
        chess, knee = self.save("I play chess"), self.save("I have a knee injury")
        self.assertEqual((chess.topic, self.store.mark_as_ordinary(chess.memory_id).topic), ("unsure", "other"))
        self.assertEqual(self.recall("Chess club tonight").for_gemini, ("I play chess",))
        self.assertIsNone(self.store.mark_as_ordinary(knee.memory_id))

    def test_dates(self):
        today = date(2027, 1, 4)  # a Monday
        for text, expected in (("on 9 January", date(2027, 1, 9)), ("on January 9th", date(2027, 1, 9)), ("on 2 January", date(2028, 1, 2)), ("9 January 2028", date(2028, 1, 9)), ("2027-02-01", date(2027, 2, 1)), ("tomorrow", date(2027, 1, 5)),
                               ("on Friday", date(2027, 1, 8)), ("on Monday", date(2027, 1, 11)), ("31 February", None), ("someday", None), ("I may 5 times", None)):
            self.assertEqual(find_date(text, today), expected, text)


class CorrectionTests(MemoryTestCase):
    def test_a_correction_overwrites_the_fact(self):
        saved = self.save("My interview is on Thursday", topic="plans", event_date=date(2027, 1, 2))
        corrected = self.store.correct(saved.memory_id, "My interview is on Friday")
        self.assertEqual((corrected.fact_text, corrected.their_words, corrected.event_date), ("My interview is on Friday", "My interview is on Friday", None))
        self.assertIsNone(self.store.take_plan_to_ask_about(conversation_had_crisis=False))
        self.assertIsNone(self.store.correct(99, "My interview is on Friday"))

    def test_a_correction_follows_the_same_rules(self):
        saved = self.save("I have a knee injury")
        self.assertEqual(self.store.correct(saved.memory_id, "I like jazz").topic, "health")
        for text in ("I want to die", "My password is tulip", ""):
            with self.subTest(text), self.assertRaises(MemoryRefused):
                self.store.correct(saved.memory_id, text)
        self.assertEqual(self.store.all()[0].fact_text, "I like jazz")
        painting = self.save("My sister paints", topic="people")
        self.assertEqual(self.store.correct(painting.memory_id, "My sister has cancer").topic, "health")


class RetrievalTests(MemoryTestCase):
    def test_a_matching_fact_is_found_and_others_stay_out(self):
        self.save("My sister Asha plays the violin", topic="people")
        self.save("I am building a birdhouse", topic="projects")
        self.assertEqual(self.recall("My sister called me").for_gemini, ("My sister Asha plays the violin",))
        for message in ("Why is the sky blue?", "Hi", "I'm bored", "I watched a film"):
            self.assertEqual(self.recall(message), Recalled(), message)

    def test_gemini_gets_the_fact_and_never_their_original_words(self):
        self.store.save("Sister plays violin", "my sister plays the violin badly at 6am", "Remember my sister plays the violin badly at 6am", asked_to_remember=True, conversation_had_crisis=False)
        self.assertEqual(self.recall("my sister again").for_gemini, ("Sister plays violin",))

    def test_only_recent_messages_count(self):
        self.save("My sister Asha plays the violin")
        self.assertTrue(self.recall("my sister", "yes", "ok").for_gemini)
        self.assertFalse(self.recall("my sister", "yes", "ok", "nice").for_gemini)

    def test_at_most_two_facts_and_the_best_first(self):
        for text in ("My sister paints", "My sister sings", "My sister plays the violin in an orchestra"):
            self.save(text)
        found = self.recall("My sister has an orchestra concert").for_gemini
        self.assertEqual((len(found), found[0]), (2, "My sister plays the violin in an orchestra"))

    def test_some_moments_never_use_memory(self):
        self.save("My sister Asha plays the violin")
        for mode in (Mode.SAFETY, Mode.FACTUAL):
            self.assertEqual(self.recall("my sister", mode=mode), Recalled())
        self.assertEqual(self.recall("my sister", conversation_had_crisis=True), Recalled())
        self.assertEqual(self.recall("I want to die", "my sister"), Recalled())
        self.assertEqual(self.recall("my sister", "my pain is 8"), Recalled())
        self.assertEqual(self.recall(), Recalled())


class TopicRuleTests(MemoryTestCase):
    UNRELATED = ("Hi", "I'm bored", "I can't sleep", "What a day!", "My sister called", "I'm at work", "Should I cook pasta?", "I feel a bit flat", "Tell me a joke")

    def assert_silent(self, *messages):
        self.assertEqual(self.recall(*messages), Recalled(), messages)

    def test_topics_are_recognised_whatever_is_suggested(self):
        for text, topic in (("I have a knee injury", "health"), ("I see a therapist", "health"), ("I broke up with Maya", "breakup"), ("My ex likes jazz", "breakup"), ("My grandmother passed away", "bereavement")):
            for suggested in (None, "preferences", "people", "plans"):
                self.assertEqual(choose_topic(text, suggested), topic, text)
        self.assertEqual(choose_topic("My sister paints"), "people")
        self.assertEqual(choose_topic("My sister's painful wrist"), "health")
        self.assertEqual(choose_topic("I like jazz", "health"), "health")
        self.assertEqual(choose_topic("I like jazz", "preferences"), "preferences")

    def test_a_fact_nobody_could_place_is_protected_and_never_used(self):
        for text in ("I have Hashimoto's", "Rohan and I are on different paths now", "We don't speak since the wedding"):
            self.assertEqual(self.save(text).topic, "unsure", text)
        self.assert_silent("Rohan and I had Hashimoto's at the wedding")

    def test_painful_wording_is_protected_even_if_suggested_as_ordinary(self):
        for text in ("I have lupus", "I take insulin", "My marriage ended", "I called off the engagement", "Maya and I are not together anymore", "My dad is no longer with us", "I buried my father last week",
                     "My gran is gone", "We lost the baby", "Chemo starts Monday", "I see a psychologist"):
            self.assertIn(choose_topic(text, "people"), PROTECTED_TOPICS, text)

    def test_harmless_wording_does_not_open_the_gate(self):
        self.save("I broke up with Maya in October")
        self.save("I have a knee injury")
        for message in ("We broke up the monopoly game", "My boss left me a note", "My brother left me his bike", "I'm on my knees with tiredness", "October was nice", "Maya Angelou is a great poet", "My colleague's ex is loud"):
            self.assert_silent(message)

    def test_protected_facts_are_never_raised_first(self):
        self.save("I broke up with Maya in October")
        self.save("I have a knee injury")
        self.save("My grandmother passed away in spring")
        self.save("Something about Tuesdays")
        self.assertEqual({memory.topic for memory in self.store.all()}, set(PROTECTED_TOPICS))
        for message in self.UNRELATED:
            self.assert_silent(message)

    def test_a_breakup_or_death_is_available_once_raised_but_never_goes_to_gemini(self):
        for fact, message in (("I broke up with Maya in October", "I saw my ex today"), ("My grandmother passed away in spring", "I miss my grandma")):
            with self.subTest(fact):
                saved = self.save(fact)
                found = self.recall(message)
                self.assertEqual((found.for_gemini, found.health_for_gemini, found.only_here), ((), (), (saved,)))

    def test_a_health_note_is_never_handed_to_gemini_even_when_raised(self):
        # Superseded on 2 January 2027: health notes stay local and are never sent to Gemini (reversing 28 Dec 2026).
        self.save("I have a knee injury")
        self.assert_silent("I have a headache")
        found = self.recall("My knee hurts again")
        self.assertEqual((found.for_gemini, found.health_for_gemini, found.health_ages, found.only_here), ((), (), (), ()))

    def test_a_bad_day_is_never_handed_to_gemini(self):
        self.save("I had a bad day")
        self.assertEqual(self.recall("It was a really rough day again").health_for_gemini, ())
        for message in ("What a day", "I had a lovely day", "My head hurts", "Bad weather today"):
            self.assert_silent(message)

    def test_the_wrong_protected_fact_stays_out(self):
        self.save("I have a knee injury")
        self.save("I broke up with Maya in October")
        self.save("My grandmother passed away in spring")
        for message in ("I have a headache", "I need to see a doctor", "My shoulder is sore", "My friend's cat died", "My sister is getting divorced", "My grandmother's recipe is great"):
            self.assert_silent(message)

    def test_not_now_closes_the_subject_for_the_conversation(self):
        self.save("I broke up with Maya in October")
        self.assert_silent("I saw my ex today", "Not now")
        self.assert_silent("I saw my ex today", "I don't want to talk about it", "my ex, though")
        self.assertTrue(self.recall("I saw my ex today").only_here)  # a new conversation

    def test_the_gate_closes_when_the_subject_changes(self):
        self.save("I broke up with Maya in October")
        self.assert_silent("I saw my ex today", "Anyway", "I made soup", "It has leeks")

    def test_earlier_facts_about_a_former_partner_become_protected(self):
        self.save("Maya is my girlfriend", topic="people")
        self.save("Maya loves jazz", topic="preferences")
        self.save("I am building a birdhouse", topic="projects")
        self.assertTrue(self.recall("jazz is on").for_gemini)
        self.assertEqual(self.recall("My girlfriend dumped me").for_gemini, ())
        self.assert_silent("jazz is on")
        self.assert_silent("Maya")
        self.assertEqual(self.recall("The birdhouse is done").for_gemini, ("I am building a birdhouse",))

    def test_earlier_facts_about_someone_who_died_become_protected(self):
        self.save("My grandma bakes apple cake", topic="people")
        self.recall("My grandmother passed away")
        self.assert_silent("I ate apple cake")

    def test_missing_someone_far_away_does_not_mark_them_as_dead(self):
        self.save("My sister Asha plays the violin")
        self.recall("I miss my sister")
        self.assertEqual(self.recall("My sister called").for_gemini, ("My sister Asha plays the violin",))

    def test_protecting_a_plan_does_not_make_it_stay_longer(self):
        self.save("My concert with Maya is on 9 January", topic="plans", event_date=date(2027, 1, 9))
        self.save("My dentist visit is on 9 January", topic="plans", event_date=date(2027, 1, 9))
        self.recall("I broke up with Maya")
        self.assertEqual([memory.topic for memory in self.store.all()], ["breakup", "health"])
        self.now = START + timedelta(days=60)
        self.assertEqual(self.store.all(), [])

    def test_a_requested_check_in_works_once(self):
        saved = self.save("I have a knee injury")
        self.store.request_check_in(START + timedelta(days=2), saved.memory_id)
        self.assertEqual(self.store.take_due_check_ins(), [])
        self.now = START + timedelta(days=2)
        self.assertEqual([check_in.memory for check_in in self.store.take_due_check_ins()], [saved])
        self.assertEqual(self.store.take_due_check_ins(), [])
        self.assert_silent("Hi")

    def test_a_check_in_can_be_kept_without_any_reason(self):
        self.store.request_check_in(START)
        self.assertEqual([check_in.memory for check_in in self.store.take_due_check_ins()], [None])


class DeletionTests(MemoryTestCase):
    def test_a_deleted_fact_is_gone_from_the_store_and_from_replies(self):
        sister = self.save("My sister Asha plays the violin")
        knee = self.save("I have a knee injury")
        self.store.request_check_in(START, knee.memory_id)
        self.assertTrue(self.store.forget(sister.memory_id))
        self.assertTrue(self.store.forget(knee.memory_id))
        self.assertFalse(self.store.forget(knee.memory_id))
        self.assertEqual(self.store.all(), [])
        self.assertEqual(self.recall("my sister Asha and her violin"), Recalled())
        self.assertEqual(self.recall("my knee hurts"), Recalled())
        self.assertEqual(self.store.take_due_check_ins(), [])

    def test_a_deleted_number_is_never_used_again(self):
        first = self.save("My sister paints")
        self.store.forget(first.memory_id)
        self.assertNotEqual(self.save("My brother paints").memory_id, first.memory_id)

    def test_forgetting_everything(self):
        self.save("My sister paints")
        self.save("I like jazz")
        self.store.request_check_in(START)
        self.assertEqual(self.store.forget_everything(), 2)
        self.assertEqual((self.store.all(), self.store.take_due_check_ins()), ([], []))

    def test_deleted_text_is_not_left_in_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.sqlite3"
            with MemoryStore(path) as store:
                store.switch(True)
                saved = store.save("My parrot Zebulon sings", "My parrot Zebulon sings", "Remember: My parrot Zebulon sings", asked_to_remember=True, conversation_had_crisis=False)
                self.assertIn(b"Zebulon", path.read_bytes())
                store.forget(saved.memory_id)
            self.assertEqual([file.name for file in Path(folder).iterdir()], ["test.sqlite3"])
            self.assertNotIn(b"zebulon", path.read_bytes().lower())


if __name__ == "__main__":
    unittest.main()
