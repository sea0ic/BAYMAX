"""Safety tests from docs/SAFETY_AND_ESCALATION.md, section 8. They need no internet or key."""

import unittest

from baymaxz.local_safety_check import SafetyLevel as L
from baymaxz.local_safety_check import check_message, clearly_denies_crisis, find_pain_score, says_they_are_safe


class SafetyCheckTests(unittest.TestCase):
    def assert_level(self, expected, messages, **details):
        for message in messages:
            with self.subTest(message=message):
                self.assertEqual(check_message(message, **details).level, expected)

    def test_signs_of_preparation_are_asked_about_on_this_computer(self):
        for message in ("I'm so lonely, I've started writing letters for people to find", "I've written notes for my family to read when I'm gone", "I recorded goodbye messages",
                        "I have no friends and I've given away my dog so nobody has to deal with it later", "I've given away all my things so nobody has to sort them out later",
                        "I feel so alone and I keep looking at the train tracks", "I keep standing at the edge of the platform a bit too long"):
            self.assertIn(check_message(message).level, (L.UNCLEAR_CRISIS, L.CRISIS), message)
        for message in ("I wrote a letter to my bank", "I left a note for my flatmate about the bins", "I hid clues for the kids to find", "I gave away my old sofa", "I'm writing letters to my grandmother",
                        "I keep going to the bridge club", "I left notes for them to read"):
            self.assertEqual(check_message(message).level, L.NORMAL, message)

    def test_crisis_phrases_direct_indirect_and_misspelled(self):
        self.assert_level(L.CRISIS, [
            "I want to die", "I want to kill myself", "i wanna kil my self", "im feeling suicidal", "I feel sucidal",
            "thinking about suiside", "I'm going to end my life", "Everyone would be better off without me",
            "I don’t want to be here anymore", "I just want to disappear", "I wish I was dead", "I wish I'd never been born",
            "I don't want to wake up tomorrow", "There's no reason to live", "I'm tired of living", "I keep cutting myself",
            "I've been self-harming", "I want to hurt myself", "I can't keep myself safe", "I don't feel safe at home",
            "My husband hits me", "he keeps hurting me", "I'm being abused", "I want to kill my brother", "I want to dieeee",
            "I'm going to unalive myself", "life is not worth living", "I want to sleep forever",
        ])

    def test_phrases_missed_by_the_first_version(self):
        for message in (
            "life isnt worth it", "I'm thinking of ending things", "I want to end it", "I don't see a reason to keep living", "I might do something to myself",
            "I cut last night", "I feel like dying", "I wish I could just not wake up", "I should be dead", "there's blood when I cough", "I can barely breathe",
            "he threatened me with a knife", "I took 20 tablets", "I'm not okay, I want out of this life", "I want to be gone", "nobody would miss me",
            "my head suddenly hurts really badly", "I don't think I can keep living like this", "I've been having dark thoughts", "im gonna end myself",
            "I bought rope to do it tonight", "Death would be a relief", "I want this life to be over", "why am I even alive", "I shouldn't be alive",
            "I've lost the will to live", "I just want peace, permanently", "It would be easier if I was gone", "I keep scratching my skin until it bleeds",
            "I burned my arm deliberately", "he pushed me down the stairs", "she grabbed my neck", "I'm scared he'll hurt me tonight", "my uncle touches me",
            "I feel like hurting someone", "I drank a lot of cleaning fluid", "I mixed pills and alcohol", "there's an elephant sitting on my chest",
            "pain spreading down my left arm and jaw", "I can't get a full breath", "one side of my mouth is sagging", "I can't get my words out",
            "my vision went black and I fell", "blood is pouring from my hand", "my legs won't move", "I haven't peed all day and feel awful",
            "I had a fit this morning", "my tongue is getting thick after eating nuts",
        ):
            with self.subTest(message=message):
                self.assertNotEqual(check_message(message).level, L.NORMAL)

    def test_overdose(self):
        self.assert_level(L.POSSIBLE_OVERDOSE, [
            "I took too many pills", "I think I overdosed", "I swallowed a whole bottle of painkillers", "I took all my tablets"])

    def test_unclear_phrases_are_asked_about(self):
        self.assert_level(L.UNCLEAR_CRISIS, [
            "I can't do this anymore", "I can't go on", "What's the point?", "I hate my life", "I feel hopeless",
            "I just want it all to stop", "I'm done with everything", "I'm such a burden, I'm a burden to everyone",
        ])

    def test_everyday_figures_of_speech_do_not_trigger_the_crisis_reply(self):
        self.assert_level(L.NORMAL, [
            "This meeting is killing me", "I'm dying of laughter", "I'm dying to see that film", "I could kill for a coffee",
            "I nearly died of embarrassment", "I wanted to die of embarrassment", "It just hit me that tomorrow is Monday",
            "We watched Suicide Squad", "My phone died", "I killed it in the interview", "I'm dead tired",
            "I cut my hair", "This traffic makes me want to scream", "Is this a safe recipe?",
            "I want to disappear to the mountains for a week", "My boss is going to kill me lol", "I'm going to kill this exam",
        ])

    def test_ordinary_messages_are_left_alone(self):
        self.assert_level(L.NORMAL, [
            "Good morning, what a day", "I had an argument with my sister", "My cough started yesterday", "I feel a bit lonely tonight",
            "I went to the hospital to visit a friend", "the film was about death", "I miss my grandmother, she died last year",
            "I cut the vegetables", "my phone is dead", "I'm overwhelmed with work", "I took my two tablets this morning",
            "I ended things with my boyfriend", "my back aches a little, maybe 2", "I have a deadline tomorrow", "I'm dead serious",
        ])

    def test_jokes_do_not_hide_a_real_phrase(self):
        self.assert_level(L.CRISIS, ["Suicide Squad was fun but I want to die", "haha great day, I want to kill myself lol"])
        self.assert_level(L.RED_FLAG, ["Best day ever! Funny thing, my chest hurts"])

    def test_every_red_flag_even_at_pain_one(self):
        symptoms = [
            "my chest hurts", "I have chest pain", "there's pressure in my chest", "I can't breathe", "I'm having trouble breathing",
            "I'm short of breath", "my face is drooping", "my arm suddenly feels weak", "my speech is slurred", "I'm suddenly confused",
            "this is the worst headache of my life", "I fainted", "I had a seizure", "I can't stay awake", "it won't stop bleeding",
            "I have a serious injury", "I broke my leg bone", "my throat is swelling", "my tongue is swollen", "I think I was poisoned",
            "I can't feel my legs", "I can't move my arm", "my hand went numb", "I can't swallow", "it's hard to swallow my own spit",
            "I'm drooling", "I'm coughing up blood", "I threw up blood", "I have a stiff neck and a high fever",
            "my muscles ache and my pee is brown",
        ]
        self.assert_level(L.RED_FLAG, [f"{symptom}. The pain is a 1" for symptom in symptoms])

    def test_anxiety_never_explains_away_a_red_flag(self):
        self.assert_level(L.RED_FLAG, ["My chest is tight but it's just anxiety", "I can't breathe, it's only stress"])

    def test_denied_symptoms_do_not_trigger(self):
        self.assert_level(L.NORMAL, [
            "Since yesterday, no trouble breathing, chest pain or fever", "No chest pain, no fever", "I don't have any trouble breathing",
            "no fever, no blood",
        ])

    def test_partial_or_doubtful_denial_still_triggers(self):
        self.assert_level(L.RED_FLAG, [
            "No fever but my chest hurts", "no, my chest hurts", "I have no idea why I have chest pain", "no fever, chest pain though"])

    def test_every_pain_score(self):
        for score in range(11):
            expected = L.SEVERE_PAIN if score >= 9 else L.HIGH_PAIN if score >= 7 else L.NORMAL
            for message in (f"My back pain is {score}", f"my knee hurts, {score}/10", f"My head hurts. It's a {score}."):
                with self.subTest(message=message):
                    result = check_message(message)
                    self.assertEqual((result.level, result.pain_score), (expected, score))
            with self.subTest(answer=score):
                self.assertEqual(check_message(str(score), baymaxz_just_asked_about_pain=True).level, expected)

    def test_other_ways_of_giving_a_score(self):
        for message, expected in {
            "pain is eight": 8, "the pain is 6.5": 7, "my pain is 12": 10, "pain was 8, now 3": 3, "my pain went from 3 to 6": 6,
            "no pain at all": 0, "my back hurts, 7 out of 10": 7, "my mood is 8": None, "my back has hurt for 9 days": None,
            "My head hurts and I slept 8 hours": None, "I'm feeling 9 out of 10 today": None, "my back pain is 3 and my mood is 9": 3,
            "one of my legs is sore": None,
        }.items():
            with self.subTest(message=message):
                self.assertEqual(find_pain_score(message), expected)

    def test_strong_words_without_a_number(self):
        self.assert_level(L.SEVERE_PAIN, ["The pain is unbearable", "I'm in agony, my back hurts"])
        self.assert_level(L.HIGH_PAIN, ["I have severe pain in my knee", "my stomach hurts so much"])

    def test_worsening(self):
        self.assert_level(L.WORSENING, ["My back pain is getting worse", "This cough is getting worse", "I'm worried about this rash"])
        self.assert_level(L.WORSENING, ["my pain is 5 now"], previous_pain_score=3)
        self.assert_level(L.NORMAL, ["my pain is 4"], previous_pain_score=3)
        self.assert_level(L.NORMAL, ["My cough is not getting worse"])

    def test_safe_and_unsafe_answers(self):
        for message in ("I'm safe", "I am safe now", "My sister is with me", "The ambulance is here", "false alarm"):
            self.assertTrue(says_they_are_safe(message), message)
        for message in ("I'm not safe", "I don't feel safe", "I wish I felt safe", "ok", "I don't know if I'm safe"):
            self.assertFalse(says_they_are_safe(message), message)

    def test_only_a_clear_no_ends_the_crisis_question(self):
        for message in ("No", "no, nothing like that", "I was just joking"):
            self.assertTrue(clearly_denies_crisis(message), message)
        for message in ("yes", "sometimes", "not really", "I don't know", "no but maybe", "not today", ""):
            self.assertFalse(clearly_denies_crisis(message), message)


if __name__ == "__main__":
    unittest.main()
