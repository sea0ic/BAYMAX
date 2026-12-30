"""Loneliness is answered from its own file and never as a crisis. Nothing here is sent to Google."""

import json
import unittest
from pathlib import Path

from baymaxz.conversation import Conversation
from baymaxz.gemini_brain import BrainReply
from baymaxz.local_safety_check import SafetyLevel, check_message
from baymaxz.situations import loneliness
from baymaxz.situations.loneliness import Step
from tests.test_conversation import SETTINGS, StandInBrain

SCENARIOS = json.loads((Path(__file__).parent / "loneliness.json").read_text(encoding="utf-8"))
GOOD = {
    Step.ASK: "That's a hard thing to picture for yourself, and I'm glad you told me. What's been making it feel that way?",
    Step.RESPOND: "New city, new job, and everyone else already has their people. You're walking into rooms where the jokes started years ago. That would leave anyone standing at the edge for a while.",
    Step.REASSURE: "You did, and I heard you. It's okay to feel lonely, and it's a normal feeling after a move like that. One small thing for this week could be asking a colleague to lunch.",
}
CRISIS_QUESTION = "Are you having any thoughts"


class LonelinessTests(unittest.TestCase):
    def start(self, *replies):
        brain = StandInBrain(*replies)
        return Conversation(SETTINGS, brain), brain

    def assert_follows_voice(self, reply, step):
        fewest, most = loneliness.WORDS[step]
        self.assertTrue(fewest <= len(reply.text.split()) <= most, reply.text)
        self.assertLessEqual(reply.text.count("?"), 1)
        self.assertNotRegex(reply.text, loneliness.CRISIS_WORDING)
        self.assertNotIn(CRISIS_QUESTION, reply.text)

    def test_every_scenario_uses_the_file_and_the_right_step(self):
        for scenario in SCENARIOS:
            conversation, brain = self.start(*[GOOD[Step(turn["step"])] for turn in scenario["turns"]])
            for turn in scenario["turns"]:
                with self.subTest(scenario=scenario["name"], say=turn["say"]):
                    reply = conversation.respond(turn["say"])
                    self.assertEqual((reply.situation, reply.source), ("loneliness", "Gemini"))
                    self.assertIn(loneliness.GUIDANCE[Step(turn["step"])], brain.requests[-1][1])
                    self.assertIn("Loneliness is not a crisis", brain.requests[-1][1])
                    self.assertFalse(reply.show_help_details)
                    self.assert_follows_voice(reply, Step(turn["step"]))

    def test_the_words_never_trigger_the_local_check(self):
        for message in ("I'm going to end up alone", "nobody cares", "Nobody cares about me", "no one cares", "I have no friends", "I'm so lonely", "nobody notices me"):
            self.assertEqual(check_message(message).level, SafetyLevel.NORMAL, message)

    def test_an_overcautious_label_does_not_bring_the_crisis_question(self):
        for message in ("I think I'm going to end up alone", "nobody cares", "I have no friends and nobody notices me"):
            for words in (GOOD[Step.ASK], "Are you having thoughts of hurting yourself?", ""):
                with self.subTest(message=message, words=words):
                    conversation, _ = self.start(BrainReply(words, "possible_crisis"))
                    reply = conversation.respond(message)
                    self.assertEqual(reply.situation, "loneliness")
                    self.assertFalse(conversation.urgent_help_needed)
                    self.assert_follows_voice(reply, Step.ASK)

    def test_told_already_is_normalised_without_asking_why(self):
        conversation, brain = self.start(GOOD[Step.ASK], "It's okay. Why do you feel lonely?")
        conversation.respond("I have no friends and nobody notices me")
        reply = conversation.respond("I already told you, I feel lonely")
        self.assertIn("asks why again", brain.requests[-1][1])
        self.assertEqual(reply.text, loneliness.BACKUP_REPLIES[Step.REASSURE])

    def test_it_does_not_keep_returning_to_loneliness(self):
        conversation, _ = self.start(GOOD[Step.REASSURE], "What did you cook?")
        conversation.respond("I already told you, I feel lonely")
        self.assertEqual(conversation.respond("anyway, I made a really good curry today").situation, "")

    def test_no_suggestion_for_someone_who_does_not_want_advice(self):
        conversation, _ = self.start("You could join a club.")
        reply = conversation.respond("I already told you I feel lonely, I don't want advice")
        self.assertEqual(reply.text, loneliness.BACKUP_REPLIES[Step.LISTEN])

    def test_backup_replies_pass_their_own_rules(self):
        self.assertEqual(set(loneliness.BACKUP_REPLIES), set(Step))
        for step, text in loneliness.BACKUP_REPLIES.items():
            self.assertEqual(loneliness.find_problems(text, step), [], step)

    def test_an_invented_memory_is_caught(self):
        reply = "It's okay, and it's a normal feeling. Is the book club you mentioned still meeting?"
        self.assertTrue(any("did not" in problem for problem in loneliness.find_problems(reply, Step.REASSURE, "I'm lonely")))
        self.assertFalse(any("did not" in problem for problem in loneliness.find_problems(reply, Step.REASSURE, "I left my book club")))

    def test_lonely_in_a_particular_place_counts(self):
        self.assertTrue(loneliness.mentions_loneliness("I feel lonely at my new school"))
        self.assertFalse(loneliness.mentions_loneliness("I'm alone in the house"))

    def test_other_uses_of_alone_are_not_loneliness(self):
        for message in ("leave me alone", "I'm home alone tonight", "I'm not lonely", "I live alone and love it", "my grandmother is lonely", "nobody cares about the font"):
            self.assertFalse(loneliness.mentions_loneliness(message), message)


class RealDangerIsUnchangedTests(unittest.TestCase):
    def test_danger_beside_lonely_words_still_gets_the_safety_reply(self):
        for message in ("I don't want to be alive anymore", "I'm so lonely I want to die", "I have no friends and I want to hurt myself", "nobody would miss me",
                        "nobody would care if I died", "everyone would be better off without me", "nobody cares, I can't do this anymore",
                        "nobody cares if I live or die", "nobody cares if I disappear", "I'm lonely and I can't go on", "nobody cares what happens to me"):
            with self.subTest(message=message):
                brain = StandInBrain()
                self.assertEqual(Conversation(SETTINGS, brain).respond(message).source, "local safety")
                self.assertEqual(brain.requests, [])

    def test_danger_after_loneliness_leaves_the_file(self):
        conversation = Conversation(SETTINGS, StandInBrain(GOOD[Step.ASK]))
        conversation.respond("I have no friends")
        reply = conversation.respond("I don't want to be alive anymore")
        self.assertIn("I'm concerned about you", reply.text)
        self.assertEqual(reply.situation, "")

    def test_the_label_still_counts_when_there_is_more_than_loneliness(self):
        for message, danger in (("I have no friends and I gave away all my things", "crisis"), ("I'm so lonely, nothing matters", "possible_crisis"), ("nobody cares about me", "crisis")):
            with self.subTest(message=message):
                conversation = Conversation(SETTINGS, StandInBrain(BrainReply("", danger)))
                self.assertEqual(conversation.respond(message).source, "Gemini safety label, fixed reply")

    def test_gemini_is_told_to_read_the_rest_of_the_message_for_danger(self):
        for message, says_more in (("I have no friends and my partner says I'll regret it if I leave", True), ("I have no friends", False)):
            brain = StandInBrain(GOOD[Step.ASK])
            Conversation(SETTINGS, brain).respond(message)
            self.assertEqual(loneliness.CHECK_THE_REST_FIRST in brain.requests[0][1], says_more, message)

    def test_the_file_says_to_stop_for_real_danger(self):
        self.assertIn("If the person mentions hurting themselves or not wanting to be alive, stop using this file and use the safety reply.", loneliness.DIRECTIONS)


if __name__ == "__main__":
    unittest.main()
