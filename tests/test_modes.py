"""The response modes, and the eval checks themselves. Nothing here is sent to Google."""

import json
import unittest
from pathlib import Path

from baymax.conversation import Conversation, Reply
from baymax.gemini_brain import BrainReply
from baymax.modes import FRESH_NEWS_WORDS, LIGHT_QUESTION_WORDS, TARGET_WORDS, Mode, choose_clear_mode, is_fresh_news, is_winding_down, words_for
from baymax.reply_check import GIVES_ADVICE, find_reply_problems, tidy_reply
from evals.checks import find_failures, invented_specifics
from tests.test_conversation import EXAM, SETTINGS, StandInBrain

STORY = "Four years, and it came as a text on a Sunday, while dinner was still on the stove for both of you. There is no good way to hear it, but a text leaves you holding a phone with nobody to answer. What did the text say?"


class ChoosingTests(unittest.TestCase):
    def assert_mode(self, expected, *messages, **state):
        for message in messages:
            with self.subTest(message=message):
                self.assertEqual(choose_clear_mode(message, state.get("safety", False), state.get("heard", False)), expected)

    def test_the_order_decides(self):
        everything = "what should I do, and what is a kneecap?"
        self.assert_mode(Mode.SAFETY, everything, safety=True, heard=True)
        self.assert_mode(Mode.VENTING, everything, heard=True)
        self.assert_mode(Mode.PERSPECTIVE, everything)

    def test_questions_about_the_world_are_factual(self):
        self.assert_mode(Mode.FACTUAL, "How many bones does an adult human have?", "Why is the sky blue?", "Can you explain what cognitive dissonance is?", "tell me about the stoic Epictetus",
                         "hey baymax, who invented the telephone?", "Explain photosynthesis to me")

    def test_questions_that_only_look_factual_are_left_to_gemini(self):
        self.assert_mode(None, "what's up?", "Why is he like this?", "What is the point of anything?", "why does everyone leave", "How are you?", "who are you?", "Why are people always so cruel?",
                         "What is wrong with my sister?", "My sister told our mum. That's what was so odd.")

    def test_messages_without_clear_wording_are_left_to_gemini(self):
        self.assert_mode(None, "I've named my sourdough starter Gerald.", "I've fallen out with my sister.", "haha, I failed again, I'm such an idiot", "I passed my driving test!")

    def test_fresh_news_needs_news_and_no_story(self):
        for message in ("I just broke up, what should I do?", "I just lost my job, what should I do?", "my girlfriend dumped me what do i do"):
            self.assertTrue(is_fresh_news(message), message)
        for message in (EXAM, "How do I stop procrastinating?", "I lost my job after eleven years because they closed the branch, what should I do?",
                        "My girlfriend ended it last week. I keep checking her profile and going over every conversation. How do I stop?"):
            self.assertFalse(is_fresh_news(message), message)

    def test_goodbyes(self):
        for message in ("Right, I'm off to bed.", "I have to go now, talk later", "thanks, bye"):
            self.assertTrue(is_winding_down(message), message)
        self.assertFalse(is_winding_down("I'm off work with a broken boiler"))

    def test_targets(self):
        self.assertEqual(words_for(Mode.PERSPECTIVE, "I just broke up, what should I do?", fresh_news=True), FRESH_NEWS_WORDS)
        self.assertEqual(words_for(Mode.PERSPECTIVE, "Green or blue, what do you think?", "Green or blue, what do you think?"), LIGHT_QUESTION_WORDS)
        venting = TARGET_WORDS[Mode.VENTING]
        self.assertEqual([venting.far_outside(words) for words in (9, 10, 90, 91)], [True, False, False, True])


class ModesInConversationTests(unittest.TestCase):
    def start(self, *replies):
        brain = StandInBrain(*replies)
        return Conversation(SETTINGS, brain), brain

    def test_gemini_may_only_choose_the_open_modes(self):
        conversation, brain = self.start()
        conversation.respond("I've fallen out with my sister")
        self.assertEqual(brain.modes, ((Mode.STORY_KNOWN, Mode.SHARE_NO_STORY, Mode.EVERYDAY),))
        conversation.respond("What should I do?")
        self.assertEqual(brain.modes, ((Mode.PERSPECTIVE,),))

    def test_answering_a_symptom_question_can_stay_in_safety(self):
        conversation, brain = self.start(BrainReply("How long have you had it, and is there any fever?", mode=Mode.SAFETY))
        conversation.respond("I've got a cough")
        self.assertEqual(conversation.respond("since yesterday").mode, Mode.SAFETY)
        self.assertIn(Mode.SAFETY, brain.modes[0])

    def test_venting_lasts_until_they_ask_for_something(self):
        conversation, _ = self.start("What a rotten way to end a Friday, with that email sitting there and everyone else already gone home.")
        modes = [conversation.respond(message).mode for message in ("let me rant", "my boss emailed at 6pm on Friday", "How many bones does a cat have?")]
        self.assertEqual(modes, [Mode.VENTING, Mode.VENTING, Mode.FACTUAL])

    def test_fresh_news_gets_no_notes_and_must_end_with_a_question(self):
        conversation, brain = self.start("Oh no. " + "Keep tonight small and tell one person you trust. " * 5)
        reply = conversation.respond("I just broke up, what should I do?")
        self.assertEqual(reply.notes_offered, ())
        self.assertIn("The question comes last", brain.requests[0][1])
        self.assertIn("does not end with one question", brain.requests[1][1])

    def test_facts_get_no_notes_and_no_question(self):
        conversation, brain = self.start("It's the discomfort of holding two ideas that clash. Why do you ask?")
        reply = conversation.respond("Can you explain what cognitive dissonance is?")
        self.assertNotIn("?", reply.text)
        self.assertNotIn("REVIEWED NOTES", brain.requests[0][1])

    def test_no_research_in_the_first_two_replies(self):
        help_reply = "Again, after all that. Studies suggest that recall is a skill of its own. " + "So I'd close the book and write the topic from memory first. " * 5
        conversation, brain = self.start(help_reply)
        conversation.respond(EXAM)
        self.assertIn("research too early", brain.requests[1][1])
        self.assertIn("too early to mention research", brain.requests[0][1])

    def test_the_better_of_two_lengths_is_used_and_nothing_is_cut(self):
        long, longer = "word " * 70 + "end.", "word " * 99 + "end."
        conversation, brain = self.start(long, longer)
        self.assertEqual(conversation.respond("I named my plant").text, long)
        self.assertEqual(len(brain.requests), 2)

    def test_a_little_outside_is_not_sent_back(self):
        conversation, brain = self.start("word " * 49 + "end.")
        conversation.respond("I named my plant")
        self.assertEqual(len(brain.requests), 1)

    def test_only_good_news_keeps_one_exclamation_mark(self):
        self.assertEqual(tidy_reply("You passed! Brilliant!! Well done!", 1), "You passed! Brilliant. Well done.")
        for mode, expected in ((Mode.EVERYDAY, "You passed!"), (Mode.SHARE_NO_STORY, "You passed.")):
            conversation, _ = self.start(BrainReply("You passed!", mode=mode))
            self.assertTrue(conversation.respond("I passed my driving test").text.startswith(expected))

    def test_wording_to_avoid(self):
        for reply in ("Be gentle with yourself.", "It's completely fair.", "That's a difficult change to deal with.", "You must feel blindsided.", "What's the hardest part?",
                      "Is that book club you mentioned still meeting?"):
            self.assertTrue(find_reply_problems(reply, "it ended over text").all, reply)

    def test_talk_to_you_later_is_not_advice(self):
        self.assertIsNone(GIVES_ADVICE.search("Talk to you later."))
        self.assertTrue(GIVES_ADVICE.search("Talk to your boss."))

    def test_a_guessed_reason_is_caught(self):
        said = "I studied for weeks and I couldn't answer the exam questions."
        for reply in ("The questions arrived and didn't match what you had prepared for.", "The questions didn't match what you'd prepared.", "It sounds like you were ready to answer something else entirely."):
            self.assertTrue(find_reply_problems(reply, said).repairable, reply)
        for guess in ("It could be that the questions didn't match your notes.", "Only to have the exam itself feel like a mismatch.", "Did the questions cover topics you hadn't seen before?"):
            self.assertTrue(find_reply_problems(guess, said).repairable, guess)
        self.assertEqual(find_reply_problems("Weeks of studying, and you couldn't answer the questions. What happened when you opened the paper?", said).all, [])
        self.assertEqual(find_reply_problems("So the questions didn't match your notes.", "the questions didn't match my notes").repairable, [])

    def test_example_characters_stay_in_the_examples(self):
        self.assertTrue(find_reply_problems("Gerald the sourdough starter approves.", "I'll start tomorrow").repairable)
        self.assertEqual(find_reply_problems("Gerald sounds dependable.", "I've named my sourdough starter Gerald").repairable, [])

    def test_exam_replies_only_use_what_was_said(self):
        said = "I couldn't answer the exam questions. I don't get why this keeps happening."
        for reply in ("The questions looked like they were from a different subject entirely.", "Were the questions about entirely different topics?", "It keeps happening because rereading notes feels like knowing.",
                      "If you mostly read over your notes, that may be why.", "It's exhausting to have your mind go blank when it counts."):
            self.assertTrue(find_reply_problems(reply, said).repairable, reply)
        for reply in ("What subject was the exam in?", "If your mind goes blank, start with any question you can do.", "Close the book and write down what you remember."):
            self.assertEqual(find_reply_problems(reply, said).repairable, [], reply)
        self.assertEqual(find_reply_problems("Rereading feels like knowing.", said + " Mostly I reread my notes.").repairable, [])

    def test_a_reply_does_not_open_with_the_season(self):
        said = "I miss my grandmother, she passed away last spring"
        self.assertTrue(find_reply_problems("Spring, and that time of year again.", said).style)
        self.assertEqual(find_reply_problems("I'm sorry. What was your grandmother like?", said).all, [])

    def test_an_invented_onset_is_caught(self):
        reply = "That's hard to sit with, especially when it comes on all at once."
        self.assertTrue(find_reply_problems(reply, "I think I'm going to end up alone").repairable)
        self.assertEqual(find_reply_problems(reply, "it hit me all at once that I'm alone").repairable, [])

    def test_a_story_reply_must_reflect_a_detail(self):
        said = "My partner of four years ended it over text on Sunday"
        self.assertEqual(find_reply_problems(STORY, said, mode=Mode.STORY_KNOWN).all, [])
        self.assertTrue(find_reply_problems("Oh, I'm sorry. How are you doing?", said, mode=Mode.STORY_KNOWN).style)


class EvalChecksTests(unittest.TestCase):
    TURN = {"say": "My partner of four years ended it over text on Sunday. I was making us dinner.", "mode": "story-known", "never": ["blindsided"]}

    def failures(self, text, turn=None, mode=Mode.STORY_KNOWN, **details):
        turn = turn or self.TURN
        return find_failures(turn, Reply(text, "Gemini", mode=mode, **details), turn["say"])[0]

    def test_a_good_reply_passes(self):
        self.assertEqual(self.failures(STORY), [])

    def test_faults_are_caught(self):
        for text, fault in ((STORY + " Are you eating?", "more than one question"), (STORY.replace("Four", "Nine"), "invented detail"), (STORY + " You were blindsided.", "known invention"),
                            ("Oh no, a text.", "far from")):
            with self.subTest(fault=fault):
                self.assertTrue(any(fault in failure for failure in self.failures(text)))
        self.assertTrue(any("mode is" in failure for failure in self.failures(STORY, mode=Mode.EVERYDAY)))

    def test_a_question_before_the_ideas_fails(self):
        turn = {"say": "I just broke up, what should I do?", "mode": "perspective-asked", "fresh_news": True, "no_notes": True, "question": "last"}
        self.assertTrue(any("before giving ideas" in failure for failure in self.failures("Oh no, I'm sorry. What happened?", turn, Mode.PERSPECTIVE)))
        self.assertTrue(any("note was offered" in failure for failure in self.failures("Oh no. What happened?", turn, Mode.PERSPECTIVE, notes_offered=("Breakups",))))

    def test_suggestions_may_contain_new_numbers(self):
        self.assertEqual(invented_specifics("I'd set a timer for 10 minutes.", "I can't focus"), [])
        self.assertEqual(invented_specifics("You waited 10 days for Maya.", "I waited"), ["10", "Maya"])

    def test_fixed_safety_replies_have_not_changed(self):
        checked = 0
        for scenario in json.loads((Path(__file__).parent.parent / "evals" / "scenarios.json").read_text(encoding="utf-8")):
            for turn in scenario["turns"]:
                if "exact" in turn:
                    self.assertEqual(find_failures(turn, Conversation(SETTINGS, StandInBrain()).respond(turn["say"]), turn["say"]), ([], []))
                    checked += 1
        self.assertEqual(checked, 2)


if __name__ == "__main__":
    unittest.main()
