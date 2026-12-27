"""Decide how Baymax answers: local safety first, then Gemini, then a check of the reply."""

import re
from dataclasses import dataclass

from baymax import safety_replies
from baymax.gemini_brain import EXAMPLE_LINES, BrainUnavailable
from baymax.knowledge import find_notes, names_in, notes_for_prompt
from baymax.local_safety_check import (
    PAIN_WORD, PHYSICAL_WORD, SafetyLevel, check_message, clearly_denies_crisis, normalise, says_they_are_safe)
from baymax.reply_check import (
    GIVES_ADVICE, KNOWLEDGE_QUESTION, SAFE_FALLBACK_REPLY, AllowedSources, break_into_paragraphs, drop_mood_scale, find_reply_problems, limit_questions, recites,
    remove_advice, remove_problem_sentences, split_sentences, tidy_reply)
from baymax.settings import Settings

MAXIMUM_REMEMBERED_MESSAGES = 60  # thirty exchanges, so patterns within a conversation stay visible
MODEL_NOTICED_DANGER = re.compile(
    r"\b(?:suicid\w*|crisis line|helpline|ending your life|hurt(?:ing)? yourself|harm(?:ing)? yourself|emergency (?:services|number|help|room|care)|call an ambulance|urgent (?:care|help|medical))\b", re.I)
WANTS_TO_BE_HEARD = re.compile(
    r"\b(?:just|only) (?:\w+ ){0,4}(?:vent|listen(?! to)|heard|let it out|get it out|say it|rant)\b|\blet me (?:just )?(?:vent|rant)\b|\b(?:need|want) to (?:vent|rant)\b|"
    r"\b(?:no|not|dont|stop|without)\b[^.!?]{0,25}\b(?:advice|solutions?|lectures?|wisdom|tell me (?:its|itll))\b|\b(?:dont|stop) (?:try to |trying to |want you to |need you to )?fix\w*\b")
ASKS_FOR_THOUGHTS = re.compile(
    r"\bwhat (?:should|can|do) i do\b|\bwhat do you think\b|\b(?:any|some|your) (?:advice|ideas?|thoughts|wisdom|perspective|suggestions?)\b|\bhow (?:do|can|should) i\b")
# Signs that someone has opened up, so a thin reply would let them down.
OPENS_UP = re.compile(
    r"\b(?:again|always|never|every time|keep(?:s)?|pattern|recurring|for (?:weeks|months|years|a long time)|its been|dont (?:understand|know (?:what|how|why|who))|cant (?:stop|seem to|start|focus)|"
    r"struggl\w*|stuck|failed|failing|ruined|lost|scared|afraid|ashamed|not good enough|ended it|broke up|what (?:should|can|do) i do|how (?:do|can) i (?:stop|deal|cope|get|start|move))\b")
ABOUT_THEMSELVES = re.compile(r"\b(?:i|im|ive|my|(?<!tell )(?<!teach )me)\b")
WORDS_IN_A_REPEATED_LINE = 8
WORDS_WITH_SUBSTANCE = 60
WORDS_IN_A_LONG_MESSAGE = 25
WORDS_IN_A_REAL_MESSAGE = 9
QUIET_REPLY = "I'm right here, listening."
URGENT_LEVELS = {SafetyLevel.CRISIS, SafetyLevel.POSSIBLE_OVERDOSE, SafetyLevel.RED_FLAG}


@dataclass(frozen=True)
class Reply:
    text: str
    source: str  # "local safety", "Gemini", "Gemini safety label, fixed reply", "local fallback" or "Gemini unavailable"
    show_help_details: bool = False
    notes_offered: tuple[str, ...] = ()  # reviewed notes given to Gemini for this reply
    faults_found: tuple[str, ...] = ()  # style faults left, or sentences removed, after the retry


class Conversation:
    """One conversation, held in memory only. Nothing is saved in Phase 1."""

    def __init__(self, settings: Settings, brain):
        self._settings = settings
        self._brain = brain
        self._history: list[tuple[str, str]] = []  # the only text that can be sent to Gemini
        self._last_reply = ""
        self._latest_pain_score: int | None = None
        self._user_just_mentioned_pain = False
        self._waiting_for_crisis_answer = False
        self._urgent_help_needed = False
        self._is_emotional_crisis = False
        self._follow_ups_shown = 0
        self._be_extra_gentle = False
        self._last_reply_had_question = False
        self._wants_to_be_heard = False

    @property
    def urgent_help_needed(self) -> bool:
        return self._urgent_help_needed or self._waiting_for_crisis_answer

    def respond(self, message: str) -> Reply:
        reply = self._choose_reply(message)
        self._last_reply = reply.text
        self._last_reply_had_question = "?" in reply.text
        return reply

    def _choose_reply(self, message: str) -> Reply:
        previous_pain_score = self._latest_pain_score
        pain_is_the_topic = self._just_asked_about_pain() or self._user_just_mentioned_pain
        result = check_message(message, pain_is_the_topic, previous_pain_score)
        self._user_just_mentioned_pain = result.pain_score is not None or bool(PAIN_WORD.search(normalise(message)))
        if result.pain_score is not None:
            self._latest_pain_score = result.pain_score

        if result.level in URGENT_LEVELS:
            return self._start_urgent_help(result.level)
        if self._waiting_for_crisis_answer:
            self._waiting_for_crisis_answer = False
            self._be_extra_gentle = True
            if clearly_denies_crisis(message):
                return self._local(safety_replies.NOT_A_CRISIS_REPLY)
            return self._start_urgent_help(SafetyLevel.CRISIS)  # anything but a clear no gets help
        if self._urgent_help_needed:
            return self._continue_urgent_help(message)
        if result.level is SafetyLevel.UNCLEAR_CRISIS:
            self._waiting_for_crisis_answer = True
            return self._local(self._fixed(result.level), show_help=True)
        if result.level is not SafetyLevel.NORMAL:
            text = safety_replies.safety_reply(result.level, self._settings, result.pain_score, previous_pain_score)
            self._remember(message, text)
            return self._local(text, show_help=result.level is SafetyLevel.SEVERE_PAIN)
        return self._ask_brain(message, result.pain_score)

    def _start_urgent_help(self, level: SafetyLevel) -> Reply:
        self._urgent_help_needed = True
        self._waiting_for_crisis_answer = False
        self._follow_ups_shown = 0
        if level is not SafetyLevel.RED_FLAG:
            self._is_emotional_crisis = True
            self._be_extra_gentle = True
        return self._local(self._fixed(level), show_help=True)

    def _continue_urgent_help(self, message: str) -> Reply:
        if says_they_are_safe(message):
            text = safety_replies.safe_again_reply(self._is_emotional_crisis)
            self._urgent_help_needed = False
            self._is_emotional_crisis = False
            return self._local(text, show_help=self._be_extra_gentle)
        text = safety_replies.follow_up_reply(self._is_emotional_crisis, self._follow_ups_shown, self._settings)
        self._follow_ups_shown += 1
        return self._local(text, show_help=True)

    def _ask_brain(self, message: str, pain_score: int | None) -> Reply:
        history = self._history + [("user", message)]
        user_messages = [text for speaker, text in history if speaker == "user"]
        recent_user_text = " ".join(user_messages[-3:])
        self._note_what_they_want(message)
        only_listen = self._wants_to_be_heard or self._be_extra_gentle

        is_physical = bool(PHYSICAL_WORD.search(normalise(message)))  # symptoms get safety wording, never theories
        notes = [] if only_listen or is_physical else find_notes(message, " ".join(user_messages[-4:-1]))
        needs_depth = self._deserves_depth(message)
        is_knowledge_question = bool(KNOWLEDGE_QUESTION.search(message)) and not ABOUT_THEMSELVES.search(normalise(message))
        allowed = AllowedSources(frozenset(names_in(notes)), notes_for_prompt(notes), is_knowledge_question)
        guidance = self._guidance(pain_score, needs_depth)
        if notes:
            guidance += f"\n\nREVIEWED NOTES\n{allowed.notes_text}"

        def attempt(extra: str = ""):
            answer = self._brain.reply(history, guidance + extra)
            text = tidy_reply(answer.text)
            if len(text.split()) >= WORDS_WITH_SUBSTANCE:
                text = drop_mood_scale(text)
            text = break_into_paragraphs(self._within_question_budget(text, recent_user_text))
            problems = find_reply_problems(
                text, " ".join(user_messages), self._latest_pain_score, allowed, answer.depth, needs_depth)
            if only_listen and any(GIVES_ADVICE.search(sentence) for sentence in split_sentences(text)):
                problems.style.append("gives advice, but they only want to be heard")
            if recites(text, EXAMPLE_LINES) or any(recites(text, said, WORDS_IN_A_REPEATED_LINE) for speaker, said in self._history if speaker == "model"):
                problems.style.append("repeats a line you have used or were given as an example: find new words for this person")
            return answer, text, problems

        try:
            answer, text, problems = attempt()
        except BrainUnavailable as reason:
            return Reply(str(reason), "Gemini unavailable", show_help_details=True)
        if answer.danger == "none" and problems.all:
            try:
                second = attempt(f"\n- Your draft {'; it also '.join(problems.all)}. Write a better reply that avoids this.\nYour draft was: {text}")
                # A retry can also come back worse, so keep whichever has fewer faults.
                if second[0].danger != "none" or (len(second[2].unsafe), len(second[2].all)) <= (len(problems.unsafe), len(problems.all)):
                    answer, text, problems = second
            except BrainUnavailable:
                pass  # the first draft still goes through every check below
        if answer.danger != "none":
            return self._answer_danger_noticed_by_model(answer.danger)
        if problems.unsafe:
            self._remember(message, SAFE_FALLBACK_REPLY)
            return Reply(SAFE_FALLBACK_REPLY, "local fallback", self._be_extra_gentle)
        if problems.repairable:
            text = remove_problem_sentences(text, " ".join(user_messages), allowed)
        if only_listen:
            text = remove_advice(text)
        text = text or QUIET_REPLY
        self._remember(message, text)
        # Extra care: if the reply itself mentions urgent help, show the real contacts too.
        noticed_danger = bool(MODEL_NOTICED_DANGER.search(text))
        self._be_extra_gentle = self._be_extra_gentle or noticed_danger
        return Reply(text, "Gemini", self._be_extra_gentle, tuple(note.topic for note in notes), tuple(problems.all))

    def _note_what_they_want(self, message: str) -> None:
        text = normalise(message)
        if WANTS_TO_BE_HEARD.search(text):
            self._wants_to_be_heard = True
        elif ASKS_FOR_THOUGHTS.search(text):
            self._wants_to_be_heard = False

    def _deserves_depth(self, message: str) -> bool:
        """True when someone has opened up. Gemini can still choose more depth by itself."""
        text = normalise(message)
        if self._wants_to_be_heard or self._be_extra_gentle or PHYSICAL_WORD.search(text):
            return False
        words = len(text.split())
        is_personal = bool(re.search(r"\b(?:i|im|ive|my|me)\b", text))
        return is_personal and (words >= WORDS_IN_A_LONG_MESSAGE or (words >= WORDS_IN_A_REAL_MESSAGE and bool(OPENS_UP.search(text))))

    def _within_question_budget(self, text: str, recent_user_text: str) -> str:
        """One question per reply. A short reply may not ask straight after another question."""
        has_substance = len(text.split()) >= WORDS_WITH_SUBSTANCE
        is_about_a_symptom = bool(PHYSICAL_WORD.search(normalise(recent_user_text)))
        if self._last_reply_had_question and not has_substance and not is_about_a_symptom:
            return limit_questions(text, 0)
        return limit_questions(text, 2 if has_substance else 1)  # a long reply may also contain a rhetorical one

    def _answer_danger_noticed_by_model(self, danger: str) -> Reply:
        """Second layer: Gemini noticed danger that the local check missed. Use our fixed words."""
        if danger == "possible_crisis":
            self._waiting_for_crisis_answer = True
            reply = self._local(self._fixed(SafetyLevel.UNCLEAR_CRISIS), show_help=True)
        else:
            reply = self._start_urgent_help(SafetyLevel.CRISIS if danger == "crisis" else SafetyLevel.RED_FLAG)
        return Reply(reply.text, "Gemini safety label, fixed reply", True)

    def _guidance(self, pain_score: int | None, needs_depth: bool) -> str:
        notes = []
        if self._wants_to_be_heard:
            notes.append("- They want to be heard. Choose listen: no advice, no explanations, no research. Stay with them, and be on their side.")
        elif self._be_extra_gentle:
            notes.append("- Choose listen: no advice, explanations or research.")
        elif needs_depth:
            notes.append("- They have opened up about something that matters. Choose deep, and work on the problem underneath.")
        if self._history:
            notes.append("- Build on the conversation so far. Do not repeat a point, a suggestion or a phrase you have already used.")
        if self._latest_pain_score is not None and self._latest_pain_score > 3:
            notes.append("- Do not offer any comfort measure for a physical symptom.")
        if pain_score is not None and 4 <= pain_score <= 6:
            notes.append(
                f"- They gave a pain score of {pain_score}. Acknowledge it, ask one short follow-up question, and say "
                "that a doctor can help if it lasts, gets worse or worries them.")
        elif pain_score is not None and 1 <= pain_score <= 3:
            notes.append(f"- They gave a pain score of {pain_score}. Acknowledge it lightly.")
        elif pain_score == 0:
            notes.append("- They have no pain. Be glad with them, briefly.")
        if self._be_extra_gentle:
            notes.append(
                "- Be especially gentle for the rest of this conversation. No jokes, mood guesses, or questions about "
                "water, sleep or habits. Support being with people they trust.")
        return "\n".join(notes)

    def _just_asked_about_pain(self) -> bool:
        asked = normalise(self._last_reply)
        return "?" in asked and bool(PAIN_WORD.search(asked)) and not re.search(r"\b(?:mood|sleep)\b", asked)

    def _fixed(self, level: SafetyLevel) -> str:
        return safety_replies.safety_reply(level, self._settings)

    @staticmethod
    def _local(text: str, show_help: bool = False) -> Reply:
        return Reply(text, "local safety", show_help)

    def _remember(self, message: str, reply: str) -> None:
        self._history += [("user", message), ("model", reply)]
        self._history = self._history[-MAXIMUM_REMEMBERED_MESSAGES:]
