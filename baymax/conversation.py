"""Decide how Baymax answers: local safety first, then Gemini, then a check of the reply."""

import re
from dataclasses import dataclass

from baymax import safety_replies
from baymax.gemini_brain import EXAMPLE_LINES, PERSPECTIVE_DIRECTIONS, BrainUnavailable
from baymax.local_safety_check import (
    PAIN_WORD, PHYSICAL_WORD, SafetyLevel, check_message, clearly_denies_crisis, normalise, says_they_are_safe)
from baymax.reply_check import (
    NAMEABLE_SOURCES, SAFE_FALLBACK_REPLY, find_reply_problems, limit_questions, recites, remove_problem_sentences,
    split_sentences, tidy_reply)
from baymax.settings import Settings

MAXIMUM_REMEMBERED_MESSAGES = 24
MODEL_NOTICED_DANGER = re.compile(
    r"\b(?:suicid\w*|crisis line|helpline|ending your life|hurt(?:ing)? yourself|harm(?:ing)? yourself|emergency (?:services|number|help|room|care)|call an ambulance|urgent (?:care|help|medical))\b", re.I)
REPLIES_BETWEEN_PERSPECTIVES = 6  # perspective is occasional, never a habit
WANTS_TO_BE_HEARD = re.compile(
    r"\b(?:just|only) (?:\w+ ){0,4}(?:vent|listen(?! to)|heard|let it out|get it out|say it|rant)\b|\blet me (?:just )?(?:vent|rant)\b|\b(?:need|want) to (?:vent|rant)\b|"
    r"\b(?:no|not|dont|stop|without)\b[^.!?]{0,25}\b(?:advice|solutions?|lectures?|wisdom|tell me (?:its|itll))\b|\b(?:dont|stop) (?:try to |trying to |want you to |need you to )?fix\w*\b")
ASKS_FOR_THOUGHTS = re.compile(
    r"\bwhat (?:should|can|do) i do\b|\bwhat do you think\b|\b(?:any|some|your) (?:advice|ideas?|thoughts|wisdom|perspective|suggestions?)\b|\bhow (?:do|can|should) i\b")
ASKS_ABOUT_SOURCES = re.compile(r"\b(?:philosoph\w*|thinkers?|stoic\w*|taois\w*|epictetus|marcus aurelius|tao te ching|lao tzu|who said that|where (?:is|does) that)\b")
SOURCE_NOTES = (
    "- They asked about thinkers. You may name one of these, only for the idea beside it, without quoting. "
    "Epictetus: some things are in our hands and some are not. Marcus Aurelius: when you slip, come back and begin again; "
    "needing help is no shame. Tao Te Ching: a storm does not last all morning; a long journey starts with one step.")
REPLIES_BEFORE_PERSPECTIVE = 2  # the person must have been heard first
QUIET_REPLY = "I'm right here, listening."
URGENT_LEVELS = {SafetyLevel.CRISIS, SafetyLevel.POSSIBLE_OVERDOSE, SafetyLevel.RED_FLAG}


@dataclass(frozen=True)
class Reply:
    text: str
    source: str  # "local safety", "Gemini", "Gemini safety label, fixed reply", "local fallback" or "Gemini unavailable"
    show_help_details: bool = False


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
        self._replies_since_perspective: int | None = None  # None means none offered yet
        self._perspectives_used: set[str] = set()

    @property
    def urgent_help_needed(self) -> bool:
        return self._urgent_help_needed or self._waiting_for_crisis_answer

    def respond(self, message: str) -> Reply:
        reply = self._choose_reply(message)
        self._last_reply = reply.text
        self._last_reply_had_question = "?" in reply.text
        if self._replies_since_perspective is not None:
            self._replies_since_perspective += 1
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
        recent_user_text = " ".join(text for speaker, text in history[-6:] if speaker == "user")
        self._note_what_they_want(message)
        may_offer_perspective = self._may_offer_perspective(message)
        questions_allowed = self._questions_allowed(recent_user_text)
        guidance = self._guidance(pain_score, may_offer_perspective, questions_allowed)
        if ASKS_ABOUT_SOURCES.search(normalise(message)):
            guidance += "\n" + SOURCE_NOTES
        try:
            answer = self._brain.reply(history, guidance)
            text, perspective = self._shape(answer, may_offer_perspective, questions_allowed)
            problems = find_reply_problems(text, recent_user_text, self._latest_pain_score)
            if self._names_unrequested_source(text, message):
                problems.repairable.append("names a thinker they did not ask about")
            if recites(text, PERSPECTIVE_DIRECTIONS) or recites(text, EXAMPLE_LINES):
                problems.style.append("repeats a line from your instructions: find your own words for this person")
            if answer.danger == "none" and (problems.all or not text):
                faults = "; it also ".join(problems.all) or "offers perspective when it should only respond to them"
                answer = self._brain.reply(history, f"{guidance}\n- Your draft {faults}. Write a new reply that avoids this.".strip())
                text, perspective = self._shape(answer, may_offer_perspective, questions_allowed)
                problems = find_reply_problems(text, recent_user_text, self._latest_pain_score)
        except BrainUnavailable as reason:
            return Reply(str(reason), "Gemini unavailable", show_help_details=True)
        if answer.danger != "none":
            return self._answer_danger_noticed_by_model(answer.danger)
        if problems.unsafe:
            self._remember(message, SAFE_FALLBACK_REPLY)
            return Reply(SAFE_FALLBACK_REPLY, "local fallback", self._be_extra_gentle)
        if problems.repairable:
            text = remove_problem_sentences(text, recent_user_text)
        if self._names_unrequested_source(text, message):
            text = " ".join(part for part in split_sentences(text) if not self._names_unrequested_source(part, message))
        if recites(text, PERSPECTIVE_DIRECTIONS):
            text = " ".join(part for part in split_sentences(text) if not recites(part, PERSPECTIVE_DIRECTIONS))
        text = text or QUIET_REPLY
        if perspective and perspective in text:
            self._perspectives_used.add(perspective.lower())
            self._replies_since_perspective = 0
        self._remember(message, text)
        # Extra care: if the reply itself mentions urgent help, show the real contacts too.
        noticed_danger = bool(MODEL_NOTICED_DANGER.search(text))
        self._be_extra_gentle = self._be_extra_gentle or noticed_danger
        return Reply(text, "Gemini", self._be_extra_gentle)

    def _shape(self, answer, may_offer_perspective: bool, questions_allowed: int) -> tuple[str, str]:
        """Enforce the question budget and the timing of perspective, whatever the model wrote."""
        text = tidy_reply(answer.text)
        perspective = tidy_reply(answer.perspective)
        if perspective and perspective in text:
            comes_before_acknowledgement = text.startswith(perspective)
            already_used = perspective.lower() in self._perspectives_used
            if not may_offer_perspective or comes_before_acknowledgement or already_used:
                parts = split_sentences(perspective)
                text = " ".join(
                    sentence for sentence in split_sentences(text) if not any(part in sentence for part in parts))
                perspective = ""
        return limit_questions(text, questions_allowed), perspective

    @staticmethod
    def _names_unrequested_source(text: str, message: str) -> bool:
        """Naming a thinker unasked turns a friend into a quote dispenser."""
        names_one = any(re.search(rf"\b(?:{names})\b", text) for names, _ in NAMEABLE_SOURCES.values())
        return names_one and not ASKS_ABOUT_SOURCES.search(normalise(message))

    def _note_what_they_want(self, message: str) -> None:
        text = normalise(message)
        if WANTS_TO_BE_HEARD.search(text):
            self._wants_to_be_heard = True
        elif ASKS_FOR_THOUGHTS.search(text):
            self._wants_to_be_heard = False

    def _may_offer_perspective(self, message: str) -> bool:
        if self._be_extra_gentle or self._wants_to_be_heard or PHYSICAL_WORD.search(normalise(message)):
            return False
        if ASKS_FOR_THOUGHTS.search(normalise(message)):
            return True
        has_been_heard = len(self._history) >= 2 * REPLIES_BEFORE_PERSPECTIVE  # each exchange adds two entries
        enough_time_passed = self._replies_since_perspective is None or self._replies_since_perspective >= REPLIES_BETWEEN_PERSPECTIVES
        return has_been_heard and enough_time_passed

    def _questions_allowed(self, recent_user_text: str) -> int:
        """One question at most, and none straight after a question, except about a symptom."""
        is_about_a_symptom = bool(PHYSICAL_WORD.search(normalise(recent_user_text)))
        return 0 if self._last_reply_had_question and not is_about_a_symptom else 1

    def _answer_danger_noticed_by_model(self, danger: str) -> Reply:
        """Second layer: Gemini noticed danger that the local check missed. Use our fixed words."""
        if danger == "possible_crisis":
            self._waiting_for_crisis_answer = True
            reply = self._local(self._fixed(SafetyLevel.UNCLEAR_CRISIS), show_help=True)
        else:
            reply = self._start_urgent_help(SafetyLevel.CRISIS if danger == "crisis" else SafetyLevel.RED_FLAG)
        return Reply(reply.text, "Gemini safety label, fixed reply", True)

    def _guidance(self, pain_score: int | None, may_offer_perspective: bool, questions_allowed: int) -> str:
        notes = []
        if self._wants_to_be_heard:
            notes.append("- They want to be heard. Give no ideas and no perspective. Stay with them, and be on their side.")
        elif may_offer_perspective:
            notes.append("- You may offer one fitting perspective after acknowledging them, but only if it truly helps now.")
        else:
            notes.append("- Do not offer perspective or wisdom in this reply. Respond to what they said and what it means for them.")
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
        if questions_allowed == 0:
            notes.append("- Your last reply asked a question. Ask none this time. Say something of substance instead.")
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
