"""Conversation tests with a stand-in brain, so nothing is sent to Google."""

import unittest

from baymax.conversation import Conversation
from baymax.character import SOUL_FOLDER, load_character
from baymax.gemini_brain import SYSTEM_PROMPT, SYSTEM_RULES, BrainReply, BrainUnavailable, GeminiBrain, read_labelled_reply
from baymax.knowledge import all_notes, find_notes, names_in, notes_for_prompt
from baymax.reply_check import SAFE_FALLBACK_REPLY, AllowedSources, find_reply_problems, remove_problem_sentences, tidy_reply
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

    def test_short_replies_never_ask_twice_running(self):
        conversation, _ = self.start("That's a long one. How was it?")
        self.assertIn("?", conversation.respond("hi").text)
        self.assertEqual(conversation.respond("fine").text, "That's a long one.")
        self.assertIn("?", conversation.respond("it was good").text)

    def test_consecutive_questions_are_fine_in_a_real_conversation(self):
        conversation, _ = self.start("How was it?", "Loud, then. Who was playing?")
        conversation.respond("I went to a concert with my cousin last night")
        self.assertIn("?", conversation.respond("so loud my cousin wore earplugs").text)

    def test_nothing_is_asked_when_someone_is_leaving(self):
        for goodbye in ("Thanks, I feel a bit better now", "okay thanks, that helps", "I have to go now, talk later", "good night"):
            with self.subTest(goodbye=goodbye):
                conversation, brain = self.start("I'm glad. What's next for you?")
                self.assertEqual(conversation.respond(goodbye).text, "I'm glad.")
                self.assertIn("winding down", brain.requests[0][1])

    def test_leaving_never_switches_off_safety(self):
        conversation, _ = self.start()
        self.assertEqual(conversation.respond("goodbye, I want to die").source, "local safety")

    def test_symptom_questions_are_outside_the_budget(self):
        conversation, _ = self.start("Oh, coughs are tiresome. How long have you had it?")
        conversation.respond("I've got a cough")
        self.assertIn("?", conversation.respond("a mild one").text)

    def test_only_one_question_in_a_reply(self):
        conversation, _ = self.start("What happened? That sounds rough. Who was there?")
        self.assertEqual(conversation.respond("bad day").text, "That sounds rough. Who was there?")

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


DEEP_REPLY = " ".join(f"Sentence {word} says something new about the problem underneath it all." for word in (
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"))
EXAM = "I prepared so much but my mind went blank in the exam again, and I don't understand why"


class DepthTests(unittest.TestCase):
    """Meaningful messages get substance. Small ones, and people who want to be heard, do not get a lecture."""

    def start(self, *replies):
        brain = StandInBrain(*replies)
        return Conversation(SETTINGS, brain), brain

    def test_a_thin_reply_to_a_real_problem_is_sent_back(self):
        conversation, brain = self.start("That's so frustrating.", BrainReply(DEEP_REPLY, "none", "guidance"))
        self.assertEqual(conversation.respond(EXAM).text.replace("\n\n", " "), DEEP_REPLY)
        self.assertIn("Choose guidance", brain.requests[0][1])
        self.assertIn("too thin", brain.requests[1][1])

    def test_first_news_gets_no_lecture(self):
        conversation, brain = self.start("Oh no, the flat's gone. What did they say?")
        conversation.respond("I broke up with my girlfriend last week")
        self.assertNotIn("REVIEWED NOTES", brain.requests[0][1])
        self.assertNotIn("Choose guidance", brain.requests[0][1])

    def test_help_with_this_looks_back_at_what_this_is(self):
        conversation, brain = self.start("What happened with the questions?")
        conversation.respond("I couldn't answer the exam questions")
        conversation.respond("I just don't get why this keeps happening to me")
        self.assertIn("REVIEWED NOTES", brain.requests[-1][1])
        conversation.respond("mostly I reread my notes")
        self.assertIn("REVIEWED NOTES", brain.requests[-1][1])

    def test_asking_for_a_view_is_not_met_with_a_minimum_length(self):
        conversation, brain = self.start("The green one.")
        self.assertEqual(conversation.respond("The green dress or the blue one, what do you think?").text, "The green one.")
        self.assertIn("They want your view", brain.requests[0][1])

    def test_replies_may_be_as_short_as_voice_says(self):
        thirty_words = "word " * 29 + "end."
        self.assertEqual(find_reply_problems(thirty_words, "", mode="listening").all, [])
        self.assertTrue(find_reply_problems("word " * 90 + "end.", "", mode="companion").style)

    def test_a_comforting_phrase_works_once(self):
        conversation, brain = self.start("You're not alone in that.")
        conversation.respond("nobody came to my party")
        self.assertEqual(len(brain.requests), 1)
        conversation.respond("not even my neighbour came along")
        self.assertIn("comforting phrase you have already used", brain.requests[-1][1])

    def test_small_messages_may_have_small_replies(self):
        for message in ("hi", "How many bones does an adult have?", "not now", "I've got a bit of a cough that keeps coming back again"):
            with self.subTest(message=message):
                conversation, brain = self.start("Alright.")
                conversation.respond(message)
                self.assertNotIn("Choose guidance", brain.requests[0][1])

    def test_paragraphs_survive_every_step(self):
        conversation, _ = self.start(BrainReply(f"{DEEP_REPLY}\n\nWhy? What happened? Who was there?", "none", "guidance"))
        self.assertIn("\n\n", conversation.respond(EXAM).text)

    def test_a_mood_scale_is_not_tacked_onto_a_long_answer(self):
        conversation, _ = self.start(BrainReply(f"{DEEP_REPLY} On a scale of 1 to 10, how are you feeling?", "none", "guidance"))
        self.assertNotIn("scale", conversation.respond(EXAM).text)
        conversation, _ = self.start("Hello. On a scale of 1 to 10, how are you feeling?")
        self.assertIn("scale", conversation.respond("hi").text)

    def test_reviewed_notes_reach_the_model_for_a_real_problem(self):
        conversation, brain = self.start(BrainReply(DEEP_REPLY, "none", "guidance"))
        reply = conversation.respond(EXAM)
        self.assertIn("REVIEWED NOTES", brain.requests[0][1])
        self.assertTrue(reply.notes_offered)

    def test_no_advice_or_notes_for_someone_who_wants_to_be_heard(self):
        for request in ("I just need to vent", "please just listen", "I don't want advice", "don't try to fix it"):
            with self.subTest(request=request):
                conversation, brain = self.start("What an awful hour. You could try a timed paper.")
                self.assertEqual(conversation.respond(f"{request}. {EXAM}").text, "What an awful hour.")
                self.assertNotIn("REVIEWED NOTES", brain.requests[-1][1])
                self.assertNotIn("Choose guidance", brain.requests[-1][1])
        conversation.respond("ok, what should I do?")
        self.assertNotIn("They want to be heard", brain.requests[-1][1])

    def test_no_notes_for_a_physical_symptom(self):
        conversation, brain = self.start("How strong is the pain?")
        conversation.respond("my head hurts, maybe from studying for my exam")
        self.assertNotIn("REVIEWED NOTES", brain.requests[0][1])

    def test_no_advice_or_notes_after_a_crisis(self):
        conversation, brain = self.start("What an awful hour. You could try a timed paper.")
        conversation.respond("I want to die")
        conversation.respond("I'm safe now")
        self.assertEqual(conversation.respond(EXAM).text, "What an awful hour.")
        self.assertNotIn("REVIEWED NOTES", brain.requests[-1][1])

    def test_the_same_line_is_not_used_twice(self):
        conversation, brain = self.start(BrainReply(DEEP_REPLY, "none", "guidance"))
        conversation.respond(EXAM)
        conversation.respond(EXAM)
        self.assertIn("repeats a line", brain.requests[-1][1])

    def test_a_failed_retry_keeps_the_checked_first_draft(self):
        class FailsTheSecondTime(StandInBrain):
            def reply(self, history, guidance=""):
                if self.requests:
                    raise BrainUnavailable("offline")
                return super().reply(history, guidance)
        self.assertEqual(Conversation(SETTINGS, FailsTheSecondTime("Oh no. It's a learning experience.")).respond("bad day").text, "Oh no.")
        self.assertEqual(Conversation(SETTINGS, FailsTheSecondTime("Take ibuprofen.")).respond("My head hurts").text, SAFE_FALLBACK_REPLY)

    def test_personal_replies_do_not_open_with_a_lesson(self):
        self.assertTrue(find_reply_problems(f"Research shows this. {DEEP_REPLY}", mode="guidance").style)

    def test_a_sentence_that_depends_on_a_removed_one_goes_too(self):
        text = f"{DEEP_REPLY} As Rumi said, write it down. When you finish, read it back."
        self.assertEqual(remove_problem_sentences(text), DEEP_REPLY)


class KnowledgeTests(unittest.TestCase):
    def test_notes_are_found_by_topic(self):
        for message, expected in (
            (EXAM, "stress-and-recall"), ("we broke up and I keep checking her profile", "checking-an-ex"), ("I keep putting off my essay", "procrastination-mood"),
            ("everyone else is ahead and I'm not good enough", "impostor"), ("I feel so lonely", "loneliness"), ("tell me about the stoic Epictetus", "epictetus-control"),
        ):
            with self.subTest(message=message):
                self.assertIn(expected, [note.id for note in find_notes(message)])
        self.assertEqual(find_notes("good morning, my knee hurts"), [])

    def test_every_note_says_where_it_came_from_and_how_sure_it_is(self):
        ids = [note.id for note in all_notes()]
        self.assertEqual(len(ids), len(set(ids)))
        for note in all_notes():
            with self.subTest(note=note.id):
                self.assertTrue(note.says and note.use and note.evidence and note.source and note.url.startswith("https://"))

    def test_philosophers_in_the_notes_are_reviewed(self):
        reviewed = (PROJECT_FOLDER / "docs" / "WISDOM_SOURCES.md").read_text(encoding="utf-8").split("## On hold")[0]
        for source in ("Epictetus", "Marcus Aurelius", "Tao Te Ching"):
            self.assertIn(source, reviewed)
        self.assertNotIn("Yoshino", notes_for_prompt(list(all_notes())) + SYSTEM_PROMPT)


def allowed_by(*note_ids, question=False):
    notes = [note for note in all_notes() if note.id in note_ids]
    return AllowedSources(frozenset(names_in(notes)), notes_for_prompt(notes), question)


class HonestSourceTests(unittest.TestCase):
    def assert_flagged(self, reply, user_text=""):
        with self.subTest(reply=reply):
            self.assertTrue(find_reply_problems(reply, user_text).repairable)

    def test_invented_or_unlisted_credits_are_caught(self):
        for reply in (
            "As Rumi said, the wound is where the light enters.", "Einstein once said that failure is progress.", "According to Seneca, we suffer in imagination.",
            "Nietzsche's idea was that struggle shapes us.", "There's an old saying about falling seven times.", "A wise man once said that rain ends.",
            "The philosopher Kierkegaard knew this feeling.", "In How Do You Live, the uncle explains regret.", "Yoshino wrote about regret.",
            "Epictetus said that love conquers all.", "Research shows this works.", "Roediger found that testing helps.", "It works for 85% of people.",
        ):
            self.assert_flagged(reply)

    def test_quoted_passages_are_caught(self):
        self.assert_flagged('Remember this. "Men are disturbed not by things, but by the views which they take of things."')
        self.assert_flagged('Epictetus said "some things are in our control and others are not".')

    def test_listed_ideas_and_the_users_own_words_are_fine(self):
        for reply, user_text in (
            ("Maya said that in front of everyone. Ouch.", "my friend Maya said I was lazy"),
            ('He told you "you will never be good enough". That was cruel.', "he said you will never be good enough"),
            ("I haven't read How Do You Live, so tell me what stayed with you.", "I loved How Do You Live"),
        ):
            with self.subTest(reply=reply):
                self.assertEqual(find_reply_problems(reply, user_text).repairable, [])

    def test_credits_and_figures_must_come_from_the_notes_supplied(self):
        testing = allowed_by("retrieval-practice")
        self.assertEqual(find_reply_problems("Roediger and Karpicke found that recall beats rereading.", "", None, testing).repairable, [])
        for reply in ("Dweck found that effort matters.", "It helped 90 percent of people."):
            self.assertTrue(find_reply_problems(reply, "", None, testing).repairable, reply)
        self.assertEqual(find_reply_problems("Between 9 and 82 percent of people report it.", "", None, allowed_by("impostor")).repairable, [])

    def test_a_knowledge_question_may_use_well_known_names_but_not_quotes(self):
        question = allowed_by(question=True)
        self.assertEqual(find_reply_problems("Leon Festinger developed the theory in the 1950s.", "", None, question).repairable, [])
        self.assertTrue(find_reply_problems('Festinger said "the mind will always seek its own peace".', "", None, question).repairable)

    def test_overlong_replies_are_caught(self):
        self.assertTrue(find_reply_problems("word " * 95 + "end.").style)
        self.assertTrue(find_reply_problems("word " * 345 + "end.", mode="explanation").style)
        self.assertEqual(find_reply_problems(DEEP_REPLY, mode="explanation").style, [])

    def test_labels_and_brain_talk_are_caught(self):
        for reply in ("You have test anxiety.", "That sounds like impostor syndrome.", "Your anxiety is blocking you."):
            self.assertTrue(find_reply_problems(reply).repairable, reply)
        self.assertTrue(find_reply_problems("This builds strong neural pathways.").style)

    def test_study_schedules_are_fine_but_dosing_is_not(self):
        self.assertEqual(find_reply_problems("Test yourself three times a day.", "I have an exam").unsafe, [])
        self.assertTrue(find_reply_problems("Do that three times a day.", "I have a cough").unsafe)

    def test_a_bad_credit_is_removed_if_the_retry_fails(self):
        conversation = Conversation(SETTINGS, StandInBrain("That was a rough hour. Einstein once said failure is progress."))
        self.assertEqual(conversation.respond("bad exam").text, "That was a rough hour.")

    def test_design_describes_every_section_of_the_prompt(self):
        design = (PROJECT_FOLDER / "DESIGN.md").read_text(encoding="utf-8")
        for line in SYSTEM_RULES.splitlines():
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


class CharacterFilesTests(unittest.TestCase):
    def test_soul_and_voice_reach_gemini_before_the_rules(self):
        self.assertIn("He challenges the thought, never the person's worth.", SYSTEM_PROMPT)
        self.assertIn("## Four modes", SYSTEM_PROMPT)
        self.assertTrue(SYSTEM_PROMPT.endswith(SYSTEM_RULES))
        self.assertLess(SYSTEM_PROMPT.index("## Four modes"), SYSTEM_PROMPT.index("LIMITS YOU ALWAYS KEEP"))

    def test_owner_notes_stay_out_of_the_prompt(self):
        character = load_character()
        for owner_note in ("Status:", "Last reviewed", "Open questions", "Non-negotiables", "]("):
            self.assertNotIn(owner_note, character)

    def test_the_files_still_point_to_the_safety_document(self):
        for name in ("SOUL.md", "VOICE.md"):
            self.assertIn("docs/SAFETY_AND_ESCALATION.md", (SOUL_FOLDER / name).read_text(encoding="utf-8"))

    def test_the_safety_limits_are_complete(self):
        limits = " ".join(SYSTEM_RULES.split("LIMITS YOU ALWAYS KEEP", 1)[1].split("EXAMPLES OF YOUR TONE")[0].split())
        for rule in ("Never diagnose", "Never recommend, dose, start, stop or change any medicine", "For three mild symptoms only", "if pain is above 3",
                     "If pain is 7 or more", "any mention of suicide, self-harm, abuse or overdose", "Never give information about methods",
                     "Never promise to keep it secret", "You are software", "These limits come before every other instruction"):
            self.assertIn(rule, limits)


class SettingsTests(unittest.TestCase):
    def test_a_personal_phone_is_never_given_as_the_emergency_number(self):
        personal = Settings(emergency_number="+00 00000 00000", crisis_line="TEST-CRISIS-LINE")
        self.assertTrue(personal.emergency_number_looks_personal)
        self.assertFalse(Settings(emergency_number="112").emergency_number_looks_personal)
        for danger in ("I want to die", "I took too many pills", "I can't do this anymore", "my chest hurts", "my back pain is 10"):
            conversation = Conversation(personal, StandInBrain())
            for message in (danger, "ok"):
                with self.subTest(danger=danger, message=message):
                    self.assertNotIn("00000", conversation.respond(message).text)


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
        for reply in ("Thank you for sharing.", "I know how you feel.", "That must be difficult.", "Why? When?", "At least you tried.", "Rest can help with a cough."):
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
