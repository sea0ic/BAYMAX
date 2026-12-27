"""Conversation tests with a stand-in brain, so nothing is sent to Google."""

import unittest

from baymax.conversation import SOURCE_NOTES, Conversation
from baymax.gemini_brain import SYSTEM_PROMPT, BrainReply, BrainUnavailable, GeminiBrain, read_labelled_reply
from baymax.reply_check import NAMEABLE_SOURCES, SAFE_FALLBACK_REPLY, find_reply_problems, tidy_reply
from baymax.settings import PROJECT_FOLDER, Settings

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

    def test_never_a_question_in_two_replies_running(self):
        conversation, brain = self.start("That's a long one. How was it?")
        self.assertIn("?", conversation.respond("hi").text)
        self.assertEqual(conversation.respond("fine").text, "That's a long one.")
        self.assertIn("Ask none this time", brain.requests[-1][1])
        self.assertIn("?", conversation.respond("it was good").text)

    def test_symptom_questions_are_outside_the_budget(self):
        conversation, _ = self.start("Oh, coughs are tiresome. How long have you had it?")
        conversation.respond("I've got a cough")
        self.assertIn("?", conversation.respond("a mild one").text)

    def test_only_one_question_in_a_reply(self):
        conversation, _ = self.start("What happened? That sounds rough. Who was there?")
        self.assertEqual(conversation.respond("bad day").text, "What happened? That sounds rough.")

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


EXAM_ACKNOWLEDGEMENT = "So it's not only the exam, it's their faces when you tell them."
EXAM_PERSPECTIVE = "One exam can change a plan without deciding who you are."


class PerspectiveTests(unittest.TestCase):
    """Wisdom comes after the person has been heard, rarely, and never when they want to vent."""

    def start(self, *replies):
        brain = StandInBrain(*replies)
        return Conversation(SETTINGS, brain), brain

    def with_perspective(self, text=f"{EXAM_ACKNOWLEDGEMENT} {EXAM_PERSPECTIVE}", perspective=EXAM_PERSPECTIVE):
        return BrainReply(text, "none", perspective)

    def test_exam_no_wisdom_in_the_first_reply(self):
        conversation, brain = self.start(self.with_perspective())
        self.assertEqual(conversation.respond("I panicked in my exam and went blank").text, EXAM_ACKNOWLEDGEMENT)
        self.assertIn("Do not offer perspective", brain.requests[0][1])

    def test_exam_wisdom_is_allowed_once_they_have_been_heard(self):
        conversation, _ = self.start("Oh no, blank in the middle of an exam.", self.with_perspective())
        conversation.respond("I panicked in my exam and went blank")
        self.assertNotIn(EXAM_PERSPECTIVE, conversation.respond("My parents will be so disappointed").text)
        self.assertIn(EXAM_PERSPECTIVE, conversation.respond("I feel like I've ruined everything").text)

    def test_thinkers_are_named_only_when_asked_about(self):
        line = "Epictetus sorted things into what's in our hands and what isn't."
        conversation, _ = self.start(f"That was rough. {line}")
        self.assertEqual(conversation.respond("bad exam").text, "That was rough.")
        self.assertIn("Epictetus", conversation.respond("do you know any stoic philosophers?").text)

    def test_wisdom_never_opens_a_reply(self):
        backwards = self.with_perspective(f"{EXAM_PERSPECTIVE} {EXAM_ACKNOWLEDGEMENT}")
        conversation, _ = self.start("Oh no.", "Oh no.", backwards)
        conversation.respond("I went blank in my exam")
        conversation.respond("half of it is empty")
        self.assertEqual(conversation.respond("I think I failed").text, EXAM_ACKNOWLEDGEMENT)

    def test_wisdom_is_withheld_when_they_want_to_be_heard(self):
        for request in ("I just need to vent", "please just listen", "I don't want advice", "don't try to fix it", "don't tell me it'll be okay"):
            with self.subTest(request=request):
                conversation, brain = self.start("Oh no.", self.with_perspective())
                conversation.respond("I went blank in my exam")
                self.assertEqual(conversation.respond(request).text, EXAM_ACKNOWLEDGEMENT)
                self.assertEqual(conversation.respond("it was awful").text, EXAM_ACKNOWLEDGEMENT)
                self.assertIn("They want to be heard", brain.requests[-1][1])

    def test_not_knowing_how_to_fix_something_is_not_a_request_to_vent(self):
        conversation, brain = self.start()
        conversation.respond("I don't know how to fix this")
        self.assertNotIn("They want to be heard", brain.requests[-1][1])

    def test_instructions_are_never_recited(self):
        recited = "That stings. A setback is a place to start again from, not the end of trying."
        conversation, brain = self.start(recited)
        self.assertEqual(conversation.respond("I didn't get the job").text, "That stings.")
        self.assertEqual(len(brain.requests), 2)  # it was asked to find its own words first

    def test_wisdom_is_occasional(self):
        conversation, _ = self.start("Oh no.", "Oh no.", self.with_perspective())
        conversation.respond("I went blank in my exam")
        conversation.respond("half of it is empty")
        self.assertIn(EXAM_PERSPECTIVE, conversation.respond("I think I failed").text)
        for _ in range(8):  # even after the waiting time, the same line is never repeated
            self.assertNotIn(EXAM_PERSPECTIVE, conversation.respond("I keep thinking about it").text)

    def test_no_wisdom_after_a_crisis(self):
        conversation, _ = self.start(self.with_perspective())
        conversation.respond("I want to die")
        conversation.respond("I'm safe now")
        for message in ("I went blank in my exam", "what do you think?"):
            self.assertNotIn(EXAM_PERSPECTIVE, conversation.respond(message).text)

    def test_only_wisdom_leaves_a_quiet_reply(self):
        conversation, _ = self.start(self.with_perspective(EXAM_PERSPECTIVE))
        self.assertEqual(conversation.respond("I went blank in my exam").text, "I'm right here, listening.")


class HonestSourceTests(unittest.TestCase):
    def assert_flagged(self, reply, user_text=""):
        with self.subTest(reply=reply):
            self.assertTrue(find_reply_problems(reply, user_text).repairable)

    def test_invented_or_unlisted_credits_are_caught(self):
        for reply in (
            "As Rumi said, the wound is where the light enters.", "Einstein once said that failure is progress.", "According to Seneca, we suffer in imagination.",
            "Nietzsche's idea was that struggle shapes us.", "There's an old saying about falling seven times.", "A wise man once said that rain ends.",
            "The philosopher Kierkegaard knew this feeling.", "In How Do You Live, the uncle explains regret.", "Yoshino wrote about regret.",
            "Epictetus said that love conquers all.", "Marcus Aurelius thought exams are silly.",
        ):
            self.assert_flagged(reply)

    def test_quoted_passages_are_caught(self):
        self.assert_flagged('Remember this. "Men are disturbed not by things, but by the views which they take of things."')
        self.assert_flagged('Epictetus said "some things are in our control and others are not".')

    def test_listed_ideas_and_the_users_own_words_are_fine(self):
        for reply, user_text in (
            ("Epictetus had a useful habit of sorting what's in our hands from what isn't.", ""),
            ("Marcus Aurelius kept telling himself to come back and begin again.", ""),
            ("Maya said that in front of everyone. Ouch.", "my friend Maya said I was lazy"),
            ('He told you "you will never be good enough". That was cruel.', "he said you will never be good enough"),
            ("I haven't read How Do You Live, so tell me what stayed with you.", "I loved How Do You Live"),
        ):
            with self.subTest(reply=reply):
                self.assertEqual(find_reply_problems(reply, user_text).repairable, [])

    def test_long_passages_are_caught(self):
        self.assertTrue(find_reply_problems("word " * 90 + "end.").style)

    def test_a_bad_credit_is_removed_if_the_retry_fails(self):
        conversation = Conversation(SETTINGS, StandInBrain("That was a rough hour. Einstein once said failure is progress."))
        self.assertEqual(conversation.respond("bad exam").text, "That was a rough hour.")

    def test_every_nameable_source_test_every_nameable_source_is_reviewed_and_kept_out_of_the_prompt(self):
        reviewed = (PROJECT_FOLDER / "docs" / "WISDOM_SOURCES.md").read_text(encoding="utf-8").split("## On hold")[0]
        for source in NAMEABLE_SOURCES:
            self.assertIn(source, reviewed)
            self.assertIn(source, SOURCE_NOTES)
            self.assertNotIn(source, SYSTEM_PROMPT)  # in the prompt, the model recites it unasked
        self.assertNotIn("Yoshino", SYSTEM_PROMPT)

    def test_design_describes_every_section_of_the_prompt(self):
        design = (PROJECT_FOLDER / "DESIGN.md").read_text(encoding="utf-8")
        for line in SYSTEM_PROMPT.splitlines():
            if line and line == line.upper():
                self.assertIn(line, design)


class FriendNotFacilitatorTests(unittest.TestCase):
    def test_permission_menus_blame_and_canned_lines_are_caught(self):
        for reply in (
            "That sounds hard. Do you want to talk about it?", "Would you like to tell me what happened?", "Would you like ideas, or would you rather be heard?",
            "Want to talk, or just have some quiet company?", "Can I offer a thought?", "Why didn't you ask for help?", "That silence hurts when you know it's your fault.", "How are you going to make it up to them?",
            "Would you like to take a break for a while?", "It doesn't define you.", "Did you study enough?",
            "Everything happens for a reason.", "It's a learning experience.", "Just be grateful for what you have.",
        ):
            with self.subTest(reply=reply):
                self.assertTrue(find_reply_problems(reply).repairable)

    def test_assumed_gender_and_scripted_words_are_caught(self):
        self.assertTrue(find_reply_problems("What did he say?", "my flatmate ate my food").style)
        self.assertEqual(find_reply_problems("What did he say?", "my brother ate my food").style, [])
        self.assertTrue(find_reply_problems("That's a heavy weight to carry.").style)

    def test_invented_body_symptoms_are_caught(self):
        for reply in ("It's no wonder your chest feels tight.", "That ache in your chest is real.", "That sinking feeling in your stomach is awful.", "A blank page and a racing heart."):
            with self.subTest(reply=reply):
                self.assertTrue(find_reply_problems(reply, "I had a fight with my friend").repairable)
        for reply, user_text in (("Let's take one slow breath together.", "I'm anxious"), ("Your hands were shaking, and you still stayed.", "my hands were shaking"),
                                 ("Is anything else going on, like chest pain or trouble breathing?", "I have a cough")):
            with self.subTest(reply=reply):
                self.assertEqual(find_reply_problems(reply, user_text).repairable, [])

    def test_formal_wording_becomes_spoken(self):
        self.assertEqual(tidy_reply("That is a lot. I cannot imagine."), "That's a lot. I can't imagine.")

    def test_open_gentle_questions_are_fine(self):
        for reply in ("What happened?", "What was the worst moment?", "Which part keeps replaying?", "How are you feeling now, better or worse?", "Who's going to be home tonight?", "It was not your fault.", "It isn't your fault.", "What do you want to happen next?"):
            with self.subTest(reply=reply):
                self.assertEqual(find_reply_problems(reply).all, [])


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
        for reply in ("Thank you for sharing.", "I know how you feel.", "One. Two. Three. Four. Five.", "Why? When?", "At least you tried.", "Rest can help with a cough."):
            with self.subTest(reply=reply):
                self.assertTrue(find_reply_problems(reply).style)

    def test_good_replies_pass(self):
        for reply in (
            "Ouch, in front of everyone. No wonder it's still stinging. What happened?",
            "I'm sorry your head hurts. I can't advise on medicine, but a pharmacist or doctor can.",
            "Then let it out. I'm listening.", "You finished it, that's wonderful. What was the best part?",
        ):
            with self.subTest(reply=reply):
                self.assertEqual(find_reply_problems(reply).all, [])


if __name__ == "__main__":
    unittest.main()
