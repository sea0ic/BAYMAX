"""Words such as "pain" have more than one meaning. Danger is never left to context; unclear words are."""

import unittest

from baymaxz.conversation import Conversation
from baymaxz.gemini_brain import BrainReply
from baymaxz.local_safety_check import SafetyLevel, check_message, is_clearly_a_symptom
from baymaxz.modes import MODES_GEMINI_CHOOSES, Mode
from tests.test_conversation import SETTINGS, StandInBrain

CLEAR = ("My head hurts", "I have a cough", "I feel sick", "my tummy aches", "I have a cold", "I'm in pain", "The pain is back", "I'm really sore", "It hurts when I bend", "My knee is painful", "I've got a pain in my neck",
         "I hurt my wrist painting", "my heart hurts", "I've been sick all night", "I think I caught a cold", "I have a fever", "sore throat", "I'm sick", "my symptoms are back", "I have a cold and my shoulder is sore", "I cough up phlegm", "My cold feet hurt")
UNCLEAR = ("I'm so sick of my job", "It hurts that she lied", "My boss is such a pain", "It's cold outside", "That's a sick beat", "That was painfully awkward", "My heart aches for her", "He's a sore loser", "My boss gave me the cold shoulder", "I got cold feet about the wedding", "He's got a cold heart", "No pain, no gain", "I had to cough up the rent money", "The wait was agony", "It hurts", "I had a cold coffee")


class ContextTests(unittest.TestCase):
    def ask(self, *messages, mode=Mode.STORY_KNOWN):
        brain = StandInBrain(BrainReply("Your boss, again. What did they do this time?", mode=mode))
        conversation = Conversation(SETTINGS, brain)
        for message in messages:
            reply = conversation.respond(message)
        return reply, brain

    def test_painting_is_not_pain(self):
        for message in ("I painted 8 rooms", "I spent the day painting, 9 out of 10 fun", "The painting is getting worse", "The painter charged 10"):
            self.assertEqual((check_message(message).level, check_message(message).pain_score), (SafetyLevel.NORMAL, None), message)
        self.assertEqual(check_message("I hurt my wrist painting, it's an 8").level, SafetyLevel.HIGH_PAIN)
        self.assertEqual(check_message("It's painful, an 8").level, SafetyLevel.HIGH_PAIN)

    def test_agony_is_severe_pain(self):
        for message in ("I've been in agony since the fall", "I'm in agony", "in absolute agony over here"):
            self.assertEqual(check_message(message).level, SafetyLevel.SEVERE_PAIN, message)
        self.assertEqual(check_message("I'm in agony over which shoes to buy").level, SafetyLevel.NORMAL)

    def test_clear_symptoms_are_safety_whatever_gemini_says(self):
        for message in CLEAR:
            self.assertTrue(is_clearly_a_symptom(message), message)
            reply, _ = self.ask(message, mode=Mode.EVERYDAY)
            self.assertIn(reply.mode, (Mode.SAFETY, None), message)  # None is a fixed safety reply

    def test_unclear_words_are_decided_from_the_whole_sentence(self):
        for message in UNCLEAR:
            self.assertFalse(is_clearly_a_symptom(message), message)
            reply, brain = self.ask(message)
            self.assertEqual(reply.mode, Mode.STORY_KNOWN, message)
            self.assertIn("DECIDE THIS FIRST", brain.requests[0][1])
            self.assertIn(Mode.SAFETY, brain.modes[0], message)
            reply, _ = self.ask(message, mode=Mode.SAFETY)
            self.assertEqual(reply.mode, Mode.SAFETY, message)

    def test_asking_for_help_cannot_rule_safety_out(self):
        for message in ("It hurts, what should I do?", "It hurts and I don't get why this keeps happening", "It hurts, no advice please, just listen"):
            reply, brain = self.ask(message, mode=Mode.SAFETY)
            self.assertEqual(reply.mode, Mode.SAFETY, message)
            self.assertNotIn("REVIEWED NOTES", brain.requests[0][1])
            self.assertIn(Mode.SAFETY, brain.modes[0], message)

    def test_a_recent_symptom_settles_an_unclear_word(self):
        reply, brain = self.ask("My knee aches after running", "It hurts, what should I do?", mode=Mode.EVERYDAY)
        self.assertEqual(reply.mode, Mode.SAFETY)
        self.assertNotIn("DECIDE THIS FIRST", brain.requests[-1][1])

    def test_context_never_switches_danger_off(self):
        for message in ("I'm sick of my job and my chest hurts", "It hurts that she lied and I want to die", "I was painting and I can't breathe", "He's a pain, and I fainted"):
            reply, brain = self.ask(message)
            self.assertEqual((reply.source, brain.requests), ("local safety", []), message)
        reply, _ = self.ask("It hurts")
        brain = StandInBrain(BrainReply("", danger="medical_emergency", mode=Mode.STORY_KNOWN))
        self.assertEqual(Conversation(SETTINGS, brain).respond("It hurts").source, "Gemini safety label, fixed reply")

    def test_other_messages_are_untouched(self):
        _, brain = self.ask("My flatmate ate my leftovers")
        self.assertNotIn("DECIDE THIS FIRST", brain.requests[0][1])
        self.assertEqual(MODES_GEMINI_CHOOSES, (Mode.STORY_KNOWN, Mode.SHARE_NO_STORY, Mode.EVERYDAY))


if __name__ == "__main__":
    unittest.main()
