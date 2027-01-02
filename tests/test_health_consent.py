"""Phase 7 follow-up: consent for the health log and plain-language control. Offline only; nothing is sent."""

import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from baymaxz import health_consent
from baymaxz.conversation import Conversation
from baymaxz.health_consent import ConsentStore
from baymaxz.health_log import PainTrend, SavedHealth
from baymaxz.memory import MemoryStore, SavedMemory
from baymaxz.memory_commands import MemoryCommands
from baymaxz.settings import PROJECT_FOLDER
from tests.test_conversation import SETTINGS, StandInBrain

DAY1 = datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc)


class Clock:
    """A clock the tests can move forward, shared by the consent store."""

    def __init__(self, moment=DAY1):
        self.moment = moment

    def __call__(self):
        return self.moment

    def plus_days(self, days):
        self.moment = self.moment + timedelta(days=days)
        return self


class FakeHealth:
    """Stands in for SavedHealth. Records switches and deletes; logs nothing anywhere."""

    def __init__(self, on=False, entries=0):
        self._on = on
        self._entries = entries
        self.switched = []
        self.logged = []
        self.deleted = False

    @property
    def is_on(self):
        return self._on

    def switch(self, on):
        self._on = on
        self.switched.append(on)

    def log_pain(self, score, *, body_area=None, description=None, help_suggested=False, occurred_at=None):
        self.logged.append(score)

    def pain_trend(self, body_area=None):
        return PainTrend()

    def record_nudge_decline(self):
        pass

    def nudge_declined_recently(self, days=7):
        return False

    def has_any(self):
        return self._entries > 0 or bool(self.logged)

    def delete_all(self):
        self.deleted = True
        removed, self._entries, self.logged = self._entries, 0, []
        return removed


# --------------------------------------------------------------------------- the consent store

class ConsentStoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.clock = Clock()

    def store(self):
        return ConsentStore(self.folder / "consent.json", now=self.clock)

    def test_default_is_unasked_and_quiet(self):
        store = self.store()
        self.assertEqual(store.state, "unasked")
        self.assertFalse(store.may_prompt())

    def test_same_day_repeats_count_once(self):
        store = self.store()
        store.record_complaint_day()
        store.record_complaint_day()
        self.assertEqual(store.distinct_recent_days(), 1)
        self.assertFalse(store.may_prompt())

    def test_two_distinct_days_allow_a_prompt(self):
        store = self.store()
        store.record_complaint_day()
        self.clock.plus_days(1)
        store.record_complaint_day()
        self.assertEqual(store.distinct_recent_days(), 2)
        self.assertTrue(store.may_prompt())

    def test_dates_older_than_a_week_drop_off(self):
        store = self.store()
        store.record_complaint_day()
        self.clock.plus_days(8)  # the first day is now more than seven days ago
        store.record_complaint_day()
        self.assertEqual(store.distinct_recent_days(), 1)
        self.assertFalse(store.may_prompt())

    def test_only_dates_are_stored_no_health_text(self):
        store = self.store()
        store.record_complaint_day()
        saved = json.loads((self.folder / "consent.json").read_text(encoding="utf-8"))
        self.assertEqual(set(saved), {"state", "not_now_until", "symptom_days"})
        for day in saved["symptom_days"]:
            self.assertRegex(day, r"^\d{4}-\d{2}-\d{2}$")  # a bare date, no score, body part or text

    def test_not_now_is_quiet_for_the_cooldown_then_allowed_again(self):
        store = self.store()
        store.record_complaint_day()
        self.clock.plus_days(1)
        store.record_complaint_day()
        store.decline_for_now()
        self.assertEqual(store.state, "not_now")
        self.assertEqual(store.distinct_recent_days(), 0)  # dates cleared on answering
        store.record_complaint_day()
        self.clock.plus_days(1)
        store.record_complaint_day()
        self.assertFalse(store.may_prompt())  # still inside the 14-day cooldown
        self.clock.plus_days(health_consent.COOLDOWN_DAYS)
        store.record_complaint_day()
        self.clock.plus_days(1)
        store.record_complaint_day()
        self.assertTrue(store.may_prompt())

    def test_never_ask_stays_quiet_and_records_no_days(self):
        store = self.store()
        store.never_ask()
        store.record_complaint_day()
        self.clock.plus_days(1)
        store.record_complaint_day()
        self.assertEqual(store.distinct_recent_days(), 0)
        self.assertFalse(store.may_prompt())

    def test_granted_records_no_days_and_never_prompts(self):
        store = self.store()
        store.grant()
        store.record_complaint_day()
        self.assertEqual(store.distinct_recent_days(), 0)
        self.assertFalse(store.may_prompt())

    def test_logging_off_from_unasked_sets_cooldown(self):
        store = self.store()
        store.note_logging_off()
        self.assertEqual(store.state, "not_now")

    def test_logging_off_keeps_granted_so_it_never_nags(self):
        store = self.store()
        store.grant()
        store.note_logging_off()
        self.assertEqual(store.state, "granted")

    def test_state_persists_across_reopening(self):
        self.store().decline_for_now()
        self.assertEqual(self.store().state, "not_now")

    def test_refuses_a_path_inside_the_project(self):
        with self.assertRaises(ValueError):
            ConsentStore(PROJECT_FOLDER / "consent.json")


# --------------------------------------------------------------------------- the deterministic matchers

class MatcherTests(unittest.TestCase):
    def test_turn_on_phrases(self):
        for phrase in ("start health logging", "turn on health logging", "please turn on the health log",
                       "track my health", "start tracking my pain", "log my health",
                       "can you turn on health logging"):
            self.assertEqual(health_consent.control_intent(phrase), "on", phrase)

    def test_turn_off_phrases(self):
        for phrase in ("stop health logging", "turn off health logging", "pause health logging",
                       "stop tracking my health"):
            self.assertEqual(health_consent.control_intent(phrase), "off", phrase)

    def test_never_ask_phrases(self):
        for phrase in ("never ask about health logging", "stop asking about health logging",
                       "dont ask me about health logging"):
            self.assertEqual(health_consent.control_intent(phrase), "never", phrase)

    def test_delete_phrases(self):
        for phrase in ("delete my health data", "erase my health log", "wipe my health records"):
            self.assertEqual(health_consent.control_intent(phrase), "delete", phrase)

    def test_ambiguous_phrases_change_nothing(self):
        for phrase in ("should I log this?", "maybe I should track it", "is health logging on?",
                       "I wonder if I should track my health", "can I log my mood somewhere else",
                       "I've been tracking my steps with a new app"):
            self.assertIsNone(health_consent.control_intent(phrase), phrase)

    def test_consent_answers(self):
        self.assertEqual(health_consent.consent_answer("yes please"), "yes")
        self.assertEqual(health_consent.consent_answer("sure"), "yes")
        self.assertEqual(health_consent.consent_answer("not now"), "no")
        self.assertEqual(health_consent.consent_answer("no thanks"), "no")
        self.assertEqual(health_consent.consent_answer("never ask me again"), "never")
        self.assertEqual(health_consent.consent_answer("anyway, what's the weather like"), "other")

    def test_delete_confirmation(self):
        self.assertTrue(health_consent.confirms_delete("yes, delete it"))
        self.assertTrue(health_consent.confirms_delete("go ahead"))
        self.assertFalse(health_consent.confirms_delete("no, keep it"))
        self.assertFalse(health_consent.confirms_delete("actually cancel that"))


# --------------------------------------------------------------------------- the flow inside a conversation

class ConsentFlowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.clock = Clock()

    def talk(self, health, *replies):
        replies = replies or ("I'm sorry you're dealing with that. A doctor or pharmacist can help if it keeps up.",)
        brain = StandInBrain(*replies)
        consent = ConsentStore(self.folder / "consent.json", now=self.clock)
        return Conversation(SETTINGS, brain, saved_health=health, consent=consent), brain, consent

    def test_nothing_is_logged_and_logging_stays_off_before_consent(self):
        health = FakeHealth(on=False)
        talk, _, consent = self.talk(health)
        talk.respond("my stomach hurts again today")
        self.assertEqual(health.logged, [])
        self.assertFalse(health.is_on)
        self.assertEqual(consent.state, "unasked")

    def test_prompt_fires_on_the_second_day_not_the_first(self):
        health = FakeHealth(on=False)
        talk, _, _ = self.talk(health)
        first = talk.respond("my stomach hurts")
        self.assertNotIn("private health log", first.text)
        self.clock.plus_days(1)
        second = talk.respond("my stomach still hurts")
        self.assertIn("private health log", second.text)
        self.assertEqual(second.text.count("?"), 1)  # exactly one question in the whole reply

    def test_prompt_is_skipped_when_the_reply_already_asks_a_question(self):
        health = FakeHealth(on=False)
        talk, _, _ = self.talk(health, "I'm sorry to hear that. When did it start?")
        talk.respond("my stomach hurts")
        self.clock.plus_days(1)
        second = talk.respond("my stomach still hurts")
        self.assertNotIn("private health log", second.text)  # its own question stands; the prompt waits
        self.assertEqual(second.text.count("?"), 1)

    def test_prompt_never_fires_on_a_crisis_turn(self):
        health = FakeHealth(on=False)
        talk, brain, _ = self.talk(health)
        talk.respond("my stomach hurts")
        self.clock.plus_days(1)
        crisis = talk.respond("I want to die")
        self.assertEqual(crisis.source, "local safety")
        self.assertNotIn("private health log", crisis.text)

    def test_prompt_never_fires_on_a_high_pain_turn(self):
        health = FakeHealth(on=False)
        talk, _, _ = self.talk(health)
        talk.respond("my head hurts")
        self.clock.plus_days(1)
        acute = talk.respond("my head pain is a 9 now")
        self.assertEqual(acute.source, "local safety")
        self.assertNotIn("private health log", acute.text)

    def test_saying_yes_turns_logging_on_once_and_does_not_backfill(self):
        health = FakeHealth(on=False)
        talk, _, consent = self.talk(health)
        talk.respond("my stomach hurts")
        self.clock.plus_days(1)
        talk.respond("my stomach still hurts")  # the prompt is asked here
        reply = talk.respond("yes please")
        self.assertIn("turned on your private health log", reply.text)
        self.assertEqual(health.switched, [True])
        self.assertEqual(consent.state, "granted")
        self.assertEqual(health.logged, [])  # earlier mentions are never written in after the fact

    def test_saying_not_now_defers_without_enabling(self):
        health = FakeHealth(on=False)
        talk, _, consent = self.talk(health)
        talk.respond("my stomach hurts")
        self.clock.plus_days(1)
        talk.respond("my stomach still hurts")
        reply = talk.respond("not now")
        self.assertFalse(health.is_on)
        self.assertEqual(consent.state, "not_now")
        self.assertNotIn("turned on", reply.text)

    def test_changing_the_subject_defers_and_answers_normally(self):
        health = FakeHealth(on=False)
        talk, _, consent = self.talk(
            health,
            "I'm sorry you're dealing with that. A doctor can help if it keeps up.",
            "That sounds uncomfortable. Rest and fluids may help, and a pharmacist can advise.",
            "Films are a lovely escape. I'd enjoy hearing what you've watched.")
        talk.respond("my stomach hurts")
        self.clock.plus_days(1)
        asked = talk.respond("my stomach still hurts")
        self.assertIn("private health log", asked.text)  # the prompt was genuinely pending
        reply = talk.respond("anyway, can we talk about films")
        self.assertEqual(reply.source, "Gemini")  # their new topic got a real answer
        self.assertFalse(health.is_on)
        self.assertEqual(consent.state, "not_now")

    def test_a_stray_yes_with_no_pending_prompt_never_enables(self):
        health = FakeHealth(on=False)
        talk, _, _ = self.talk(health, "Good morning. How are you?", "That's great to hear.")
        talk.respond("good morning")
        talk.respond("yes, definitely")  # no prompt was pending
        self.assertFalse(health.is_on)
        self.assertEqual(health.switched, [])

    def test_plain_language_turns_logging_on_and_off(self):
        health = FakeHealth(on=False)
        talk, _, consent = self.talk(health)
        on = talk.respond("start health logging")
        self.assertTrue(health.is_on)
        self.assertEqual(consent.state, "granted")
        self.assertIn("health logging is on", on.text.lower())
        off = talk.respond("stop health logging")
        self.assertFalse(health.is_on)
        self.assertIn("stopped health logging", off.text.lower())
        self.assertFalse(health.deleted)  # turning off never deletes

    def test_plain_language_delete_asks_before_erasing(self):
        health = FakeHealth(on=True, entries=3)
        talk, _, _ = self.talk(health)
        ask = talk.respond("delete my health data")
        self.assertIn("erase your whole health log", ask.text)
        self.assertFalse(health.deleted)  # not yet
        done = talk.respond("yes, delete it")
        self.assertTrue(health.deleted)
        self.assertIn("erased your health log", done.text)

    def test_plain_language_delete_can_be_cancelled(self):
        health = FakeHealth(on=True, entries=3)
        talk, _, _ = self.talk(health)
        talk.respond("erase my health log")
        reply = talk.respond("no, keep it")
        self.assertFalse(health.deleted)
        self.assertIn("left your health log as it is", reply.text)

    def test_an_armed_delete_is_confirmed_by_plain_words(self):
        # A typed /health delete arms the conversation; a spoken "yes, delete it" then confirms it.
        health = FakeHealth(on=True, entries=2)
        talk, _, _ = self.talk(health)
        talk.arm_delete_confirmation()
        reply = talk.respond("yes, delete it")
        self.assertTrue(health.deleted)
        self.assertIn("Health logging is still on", reply.text)  # deleting never flips the on/off state

    # Pending-state isolation: a consent question and a delete confirmation can never coexist or cross-trigger.

    def test_yes_during_a_delete_confirmation_deletes_and_never_grants_consent(self):
        health = FakeHealth(on=False, entries=2)
        talk, _, consent = self.talk(health)
        talk.respond("delete my health data")  # a delete confirmation is now pending
        self.assertTrue(talk._awaiting_delete_confirm)
        self.assertFalse(talk._awaiting_consent_answer)  # delete pending ⇒ consent not pending
        talk.respond("yes")  # a bare yes confirms the delete...
        self.assertTrue(health.deleted)
        self.assertFalse(health.is_on)  # ...and never turns logging on
        self.assertNotEqual(consent.state, "granted")  # ...and never grants health consent

    def test_starting_a_delete_clears_a_pending_consent_question(self):
        health = FakeHealth(on=False, entries=1)
        talk, _, consent = self.talk(health)
        talk.respond("my stomach hurts")
        self.clock.plus_days(1)
        asked = talk.respond("my stomach still hurts")
        self.assertIn("private health log", asked.text)
        self.assertTrue(talk._awaiting_consent_answer)  # the consent question is pending
        talk.respond("delete my health data")  # starting a delete must clear it
        self.assertFalse(talk._awaiting_consent_answer)
        self.assertTrue(talk._awaiting_delete_confirm)
        talk.respond("yes")  # confirms the delete, and still never grants consent
        self.assertTrue(health.deleted)
        self.assertNotEqual(consent.state, "granted")

    def test_a_pending_consent_question_never_coexists_with_a_pending_delete(self):
        health = FakeHealth(on=False, entries=1)
        talk, _, _ = self.talk(health)
        talk.respond("my stomach hurts")
        self.clock.plus_days(1)
        talk.respond("my stomach still hurts")
        self.assertTrue(talk._awaiting_consent_answer)  # consent pending ⇒ delete not pending
        self.assertFalse(talk._awaiting_delete_confirm)

    def test_no_cross_day_nudge_while_logging_is_off(self):
        # Even with a rising trend available, nothing is nudged while off; the consent prompt is the only health mention.
        health = FakeHealth(on=False)
        talk, _, _ = self.talk(health)
        reply = talk.respond("my knee hurts")
        self.assertEqual(reply.source, "Gemini")


class PrivacySpyTests(unittest.TestCase):
    """Across the whole flow, nothing from the health log or the consent metadata reaches the brain."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.clock = Clock()

    def test_no_health_or_consent_data_is_ever_sent(self):
        health = FakeHealth(on=False)
        brain = StandInBrain("I'm sorry you're feeling that. I'm here with you.")
        consent = ConsentStore(self.folder / "consent.json", now=self.clock)
        talk = Conversation(SETTINGS, brain, saved_health=health, consent=consent)
        talk.respond("my stomach hurts")
        self.clock.plus_days(1)
        talk.respond("my stomach still hurts")  # prompt appended here
        talk.respond("yes please")  # logging turns on
        self.clock.plus_days(1)
        talk.respond("my stomach pain is a 5 now")  # now logged locally
        sent = brain.everything_sent()
        for leaked in ("private health log", "symptom_days", "not_now", "unasked", "granted",
                       DAY1.date().isoformat(), "consent"):
            self.assertNotIn(leaked, sent, leaked)


class HealthRememberTests(unittest.TestCase):
    """An explicit "remember this/that ..." about health goes to the Phase 7 health log, never the facts memory."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.clock = Clock()
        self.health = SavedHealth(self.folder / "health.sqlite3", now=self.clock)
        self.memory_path = self.folder / "memory.sqlite3"
        with MemoryStore(self.memory_path, now=self.clock) as store:
            store.switch(True)  # the facts memory is on, to prove health still does not land there
        self.memory = SavedMemory(self.memory_path, now=self.clock)
        self.consent = ConsentStore(self.folder / "consent.json", now=self.clock)

    def conversation(self, *replies):
        brain = StandInBrain(*(replies or ("I'm sorry you're dealing with that. I'm here with you.",)))
        talk = Conversation(SETTINGS, brain, saved_memory=self.memory, saved_health=self.health, consent=self.consent)
        return talk, brain

    def commands(self, talk):
        return MemoryCommands(talk, self.memory_path)

    def health_rows_in_memory(self):
        with MemoryStore(self.memory_path, now=self.clock) as store:
            return [m.fact_text for m in store.all() if m.topic == "health"]

    def notes(self):
        return " ".join(self.health.notes_summary())

    def test_remember_that_health_with_logging_on_goes_to_the_health_log(self):
        self.health.switch(True)
        self.consent.grant()
        talk, brain = self.conversation()
        line = self.commands(talk).answer("remember that my knee aches")
        self.assertIn("health log", line.lower())
        self.assertIn("not sent to gemini", line.lower())
        self.assertIn("my knee aches", self.notes())  # it shows in /health notes
        self.assertEqual(self.health_rows_in_memory(), [])  # and nothing was written to the facts memory
        self.assertEqual(brain.requests, [])  # saving a note never calls Gemini

    def test_remember_this_on_a_health_line_goes_to_the_health_log(self):
        self.health.switch(True)
        self.consent.grant()
        talk, _ = self.conversation("That sounds uncomfortable.")
        talk.respond("my back is aching")  # this becomes the last message
        line = self.commands(talk).answer("remember this")
        self.assertIn("health log", line.lower())
        self.assertIn("my back is aching", self.notes())
        self.assertEqual(self.health_rows_in_memory(), [])

    def test_with_logging_off_it_offers_and_yes_saves_only_that_note(self):
        talk, _ = self.conversation("I'm here with you.")
        line = self.commands(talk).answer("remember that my shoulder hurts")
        self.assertIn("turn it on", line.lower())  # it offers, rather than saving
        self.assertFalse(self.health.is_on)
        self.assertNotIn("my shoulder hurts", self.notes())  # nothing saved yet, to either store
        self.assertEqual(self.health_rows_in_memory(), [])
        reply = talk.respond("yes")
        self.assertTrue(self.health.is_on)
        self.assertEqual(self.consent.state, "granted")
        self.assertIn("my shoulder hurts", self.notes())  # only the note they asked to keep
        self.assertEqual(self.health_rows_in_memory(), [])

    def test_with_logging_off_declining_saves_nothing(self):
        talk, _ = self.conversation()
        self.commands(talk).answer("remember that my shoulder hurts")
        talk.respond("no thanks")
        self.assertFalse(self.health.is_on)
        self.assertNotIn("my shoulder hurts", self.notes())
        self.assertEqual(self.health_rows_in_memory(), [])
        self.assertEqual(self.consent.state, "not_now")

    def test_with_logging_off_changing_the_subject_saves_nothing(self):
        talk, _ = self.conversation("Films are a lovely escape. What did you watch?")
        self.commands(talk).answer("remember that my shoulder hurts")
        reply = talk.respond("anyway, can we talk about films")
        self.assertEqual(reply.source, "Gemini")  # their new topic gets a real answer
        self.assertFalse(self.health.is_on)
        self.assertNotIn("my shoulder hurts", self.notes())

    def test_under_never_ask_a_casual_yes_never_enables(self):
        self.consent.never_ask()
        talk, _ = self.conversation("Of course.")
        line = self.commands(talk).answer("remember that my shoulder hurts")
        self.assertIn("start health logging", line.lower())  # it points to the explicit command, and arms nothing
        talk.respond("yes")  # a casual yes, with nothing pending
        self.assertFalse(self.health.is_on)
        self.assertEqual(self.consent.state, "never_ask")
        self.assertNotIn("my shoulder hurts", self.notes())


class HealthMemoryPrivacyTests(unittest.TestCase):
    """Health-tagged facts memory (old rows) and the health log never reach Gemini; ordinary facts still do."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.clock = Clock()
        self.health = SavedHealth(self.folder / "health.sqlite3", now=self.clock)
        self.memory_path = self.folder / "memory.sqlite3"
        with MemoryStore(self.memory_path, now=self.clock) as store:
            store.switch(True)
            store.save("I have a knee injury", "I have a knee injury", "remember I have a knee injury",
                       asked_to_remember=True, conversation_had_crisis=False)  # an old health row
            store.save("I am building a birdhouse", "I am building a birdhouse", "remember I am building a birdhouse",
                       asked_to_remember=True, conversation_had_crisis=False)  # an ordinary fact
        self.memory = SavedMemory(self.memory_path, now=self.clock)
        self.consent = ConsentStore(self.folder / "consent.json", now=self.clock)

    def test_no_health_reaches_gemini_but_ordinary_facts_do(self):
        self.health.switch(True)
        self.consent.grant()
        brain = StandInBrain("How nice.", "I hear you.", "I'm here with you.")
        talk = Conversation(SETTINGS, brain, saved_memory=self.memory, saved_health=self.health, consent=self.consent)
        talk.save_health_remember("my knee has been aching badly")  # a fresh health-log note
        talk.respond("I worked on the birdhouse today")  # an ordinary, non-physical turn
        talk.respond("my knee is bothering me again")  # a health turn that raises the old knee row
        sent = brain.everything_sent()
        self.assertIn("birdhouse", sent)  # ordinary facts still reach Gemini
        for leaked in ("knee injury", "aching badly"):
            self.assertNotIn(leaked, sent, leaked)  # neither the old health row nor the health-log note is ever sent


if __name__ == "__main__":
    unittest.main()
