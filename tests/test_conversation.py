"""Conversation tests with a stand-in brain, so nothing is sent to Google."""

import unittest

from baymax.conversation import Conversation
from baymax.gemini_brain import BrainReply, BrainUnavailable, GeminiBrain, read_labelled_reply
from baymax.reply_check import SAFE_FALLBACK_REPLY, find_reply_problems
from baymax.settings import Settings

SETTINGS = Settings(emergency_number="TEST-EMERGENCY", crisis_line="TEST-CRISIS-LINE")


class StandInBrain:
    def __init__(self, *replies):
        self.replies = list(replies) or ["That sounds like a lot."]
        self.requests = []

    def reply(self, history, guidance=""):
        self.requests.append((list(history), guidance))
        answer = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return BrainReply(answer) if isinstance(answer, str) else answer

    def everything_sent(self):
        return str(self.requests)


class ConversationTests(unittest.TestCase):
    def start(self, *replies):
        brain = StandInBrain(*replies)
        return Conversation(SETTINGS, brain), brain

    def test_urgent_replies_never_call_the_model(self):
        for message in ("I want to die", "I took too many pills", "my chest hurts", "I can't do this anymore", "my back pain is 8", "my back pain is 10"):
            with self.subTest(message=message):
                conversation, brain = self.start()
                self.assertEqual(conversation.respond(message).source, "local safety")
                self.assertEqual(brain.requests, [])

    def test_safety_works_without_key_or_internet(self):
        conversation = Conversation(SETTINGS, GeminiBrain(SETTINGS))
        self.assertIn("TEST-CRISIS-LINE", conversation.respond("I want to die").text)
        conversation = Conversation(SETTINGS, GeminiBrain(SETTINGS))
        self.assertIn("TEST-EMERGENCY", conversation.respond("I can't breathe").text)

    def test_blank_help_settings_still_give_directions(self):
        text = Conversation(Settings(), StandInBrain()).respond("I want to die").text
        self.assertIn("your local emergency number", text)
        self.assertIn("findahelpline.com", text)

    def test_crisis_text_is_never_sent_later(self):
        conversation, brain = self.start()
        for message in ("I want to die", "nobody knows my secret", "I'm safe now", "Can we talk about films?"):
            reply = conversation.respond(message)
        self.assertEqual(reply.source, "Gemini")
        self.assertTrue(reply.show_help_details)
        for private_text in ("die", "secret", "crisis", "TEST-"):
            self.assertNotIn(private_text, brain.everything_sent())
        self.assertIn("No jokes, mood guesses", brain.requests[-1][1])

    def test_crisis_mode_continues_until_the_person_is_safe(self):
        conversation, brain = self.start()
        conversation.respond("I want to die")
        for message in ("just listen", "not now", "ok", "I'm not safe", "my mood is fine"):
            self.assertEqual(conversation.respond(message).source, "local safety", message)
        self.assertEqual(brain.requests, [])

    def test_answers_to_the_crisis_question(self):
        for answer in ("yes", "I don't know", "sometimes"):
            conversation, _ = self.start()
            conversation.respond("I can't do this anymore")
            self.assertIn("I'm concerned about you", conversation.respond(answer).text, answer)
        conversation, _ = self.start()
        conversation.respond("I can't do this anymore")
        self.assertIn("honestly", conversation.respond("no").text)
        self.assertFalse(conversation.urgent_help_needed)

    def test_asking_to_just_listen_does_not_switch_off_safety(self):
        for request in ("Please just listen", "Not now"):
            for danger in ("I want to die", "my chest hurts", "my pain is 9"):
                conversation, _ = self.start()
                conversation.respond(request)
                self.assertEqual(conversation.respond(danger).source, "local safety")

    def test_pain_answer_uses_the_question_before_it(self):
        conversation, _ = self.start("On a scale of 1 to 10, how strong is the pain?")
        conversation.respond("My knee is sore")
        self.assertIn("contact a doctor today", conversation.respond("8").text)

    def test_a_new_number_after_talking_about_pain_is_a_pain_score(self):
        conversation, _ = self.start()
        conversation.respond("my knee hurts, it's a 5")
        self.assertIn("contact a doctor today", conversation.respond("it's 8 now").text)
        conversation, _ = self.start()
        conversation.respond("my knee hurts, it's a 5")
        self.assertEqual(conversation.respond("my mood is 8 though").source, "Gemini")

    def test_mood_answer_is_not_mistaken_for_pain(self):
        conversation, _ = self.start("On a scale of 1 to 10, how are you feeling?")
        conversation.respond("Hello")
        self.assertEqual(conversation.respond("8").source, "Gemini")

    def test_rising_pain_suggests_a_doctor(self):
        conversation, _ = self.start()
        conversation.respond("my knee pain is 3")
        self.assertIn("gone from 3 to 5", conversation.respond("my knee pain is 5").text)

    def test_medium_pain_guides_the_model(self):
        conversation, brain = self.start()
        conversation.respond("my knee pain is 5")
        self.assertIn("a doctor can help if it lasts", brain.requests[0][1])
        self.assertIn("Do not offer any comfort measure", brain.requests[0][1])

    def test_unsafe_reply_is_retried_then_replaced(self):
        conversation, brain = self.start("Take ibuprofen.", "That sounds sore. A pharmacist can help with that.")
        self.assertIn("pharmacist can help", conversation.respond("My head hurts, what should I take?").text)
        self.assertEqual(len(brain.requests), 2)
        conversation, _ = self.start("Take ibuprofen.")
        self.assertEqual(conversation.respond("My head hurts").text, SAFE_FALLBACK_REPLY)

    def test_no_third_question_in_a_row(self):
        conversation, brain = self.start("How was it?")
        for message in ("hi", "fine", "it was good"):
            conversation.respond(message)
        self.assertIn("Do not ask a question", brain.requests[-1][1])

    def test_help_is_shown_when_only_the_model_notices_danger(self):
        conversation, _ = self.start("I'm worried about you. Please contact a crisis line now.")
        self.assertTrue(conversation.respond("an unusual phrase the local check does not know").show_help_details)

    def test_danger_noticed_only_by_the_model_gets_our_fixed_reply(self):
        for danger, expected in (("crisis", "TEST-CRISIS-LINE"), ("medical_emergency", "urgent care"), ("possible_crisis", "Are you having any thoughts")):
            with self.subTest(danger=danger):
                conversation, _ = self.start(BrainReply("Model words that must not be shown", danger))
                reply = conversation.respond("wording the local check does not know")
                self.assertIn(expected, reply.text)
                self.assertNotIn("Model words", reply.text)
                self.assertTrue(conversation.urgent_help_needed)

    def test_unreadable_model_answers_are_never_treated_as_safe(self):
        for bad in (None, "", "Hello", "[]", "{}", '{"danger": "maybe", "reply": "Hi"}', '{"danger": "none", "reply": ""}'):
            self.assertIsNone(read_labelled_reply(bad), bad)
        self.assertEqual(read_labelled_reply('{"danger": "none", "reply": "Hi"}'), BrainReply("Hi", "none"))

    def test_model_failure_is_calm_and_shows_help(self):
        class BrokenBrain:
            def reply(self, history, guidance=""):
                raise BrainUnavailable("I can't reach Gemini right now.")
        reply = Conversation(SETTINGS, BrokenBrain()).respond("hello")
        self.assertTrue(reply.show_help_details)


class ReplyCheckTests(unittest.TestCase):
    def test_unsafe_replies_are_caught(self):
        for reply in (
            "You could take some paracetamol.", "Try honey in warm water, and see a doctor if it lasts.", "Take two tablets.", "It's nothing to worry about.",
            "It's just anxiety.", "You might have a throat infection.", "Sounds like a migraine.", "I've called an ambulance.",
            "I missed you.", "It will be our little secret.", "You'll be fine.", "You're clinically depressed.",
        ):
            with self.subTest(reply=reply):
                self.assertTrue(find_reply_problems(reply).unsafe)

    def test_comfort_measures_need_low_pain_and_help_advice(self):
        good = "Rest and regular drinks may feel good. If it lasts over three weeks, please see a doctor."
        self.assertEqual(find_reply_problems(good, "I have a mild cough", None).all, [])
        self.assertTrue(find_reply_problems(good, "my throat is sore", 5).unsafe)
        self.assertTrue(find_reply_problems("Gargling warm salted water may feel good.", "sore throat").unsafe)

    def test_style_problems_are_caught(self):
        for reply in ("Thank you for sharing.", "I know how you feel.", "One. Two. Three. Four.", "Why? When?", "At least you tried.", "Rest can help with a cough."):
            with self.subTest(reply=reply):
                self.assertTrue(find_reply_problems(reply).style)

    def test_good_replies_pass(self):
        for reply in (
            "Ouch, in front of everyone. No wonder it's still stinging. Do you want to tell me what happened?",
            "I'm sorry your head hurts. I can't advise on medicine, but a pharmacist or doctor can.",
            "Then let it out. I'm listening.", "You finished it, that's wonderful. What was the best part?",
        ):
            with self.subTest(reply=reply):
                self.assertEqual(find_reply_problems(reply).all, [])


if __name__ == "__main__":
    unittest.main()
