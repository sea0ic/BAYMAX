"""Decide what kind of moment a message is. docs/RESPONSE_MODES.md explains each mode.

Clear wording decides safety, venting, perspective-asked and factual here on this computer.
Gemini names one of the other three before it writes, because patterns cannot tell a joke from bad news.
"""

import re
from dataclasses import dataclass
from enum import StrEnum

from baymaxz.local_safety_check import normalise


class Mode(StrEnum):
    SAFETY = "safety"
    VENTING = "venting"
    PERSPECTIVE = "perspective-asked"
    FACTUAL = "factual"
    STORY_KNOWN = "story-known"
    SHARE_NO_STORY = "share-no-story"
    EVERYDAY = "everyday"


MODES_GEMINI_CHOOSES = (Mode.STORY_KNOWN, Mode.SHARE_NO_STORY, Mode.EVERYDAY)


@dataclass(frozen=True)
class WordRange:
    """A target, not a limit. Only a reply far outside it is sent back, once."""
    fewest: int
    most: int

    def contains(self, words: int) -> bool:
        return self.fewest <= words <= self.most

    def far_outside(self, words: int) -> bool:
        return words > self.most * 1.5 or words < self.fewest / 2

    def distance(self, words: int) -> int:
        return max(self.fewest - words, words - self.most, 0)


TARGET_WORDS = {
    Mode.SAFETY: WordRange(0, 90),  # sent back above 135 words, close to the limit before the modes existed
    Mode.VENTING: WordRange(10, 40),
    Mode.PERSPECTIVE: WordRange(100, 200),
    Mode.FACTUAL: WordRange(10, 35),
    Mode.STORY_KNOWN: WordRange(60, 140),
    Mode.SHARE_NO_STORY: WordRange(15, 50),
    Mode.EVERYDAY: WordRange(3, 40),
}
FRESH_NEWS_WORDS = WordRange(50, 100)
UNKNOWN_CAUSE_WORDS = WordRange(20, 70)
LITTLE_SAID_WORDS = WordRange(20, 60)  # asking for 60 words about a 12-word message makes Gemini invent the rest
LIGHT_QUESTION_WORDS = WordRange(3, 200)  # "The green dress or the blue one?" does not need 100 words
EXPLANATION_WORDS = WordRange(20, 230)
GOODBYE_WORDS = WordRange(2, 19)
WORDS_THAT_TELL_A_STORY = 20

WANTS_TO_BE_HEARD = re.compile(
    r"\b(?:just|only) (?:\w+ ){0,4}(?:vent|listen(?! to)|heard|let it out|get it out|say it|rant|complain)\b|\blet me (?:just )?(?:vent|rant)\b|\b(?:need|want) to (?:vent|rant)\b|"
    r"\b(?:no|not|dont|stop|without)\b[^.!?]{0,25}\b(?:advice|solutions?|lectures?|wisdom|tell me (?:its|itll))\b|\b(?:dont|stop) (?:try to |trying to |want you to |need you to )?fix\w*\b")
ASKS_FOR_THOUGHTS = re.compile(
    r"\bwhat (?:should|can|do) i do\b|\bwhat do you think\b|\b(?:any|some|your) (?:advice|ideas?|thoughts|wisdom|perspective|suggestions?)\b|\bhow (?:do|can|should) i\b")
# Asking for help with a problem, even without a question mark. Another question back is not help.
ASKS_FOR_HELP = re.compile(
    r"\bwhat (?:should|can|do|am) i (?:supposed to )?do\b|\b(?:dont|do not|cant|cannot|never) (?:\w+ )?(?:understand|get|know|see|figure out|work out) (?:why|how|what (?:to do|is wrong|im doing|i am doing))\b|"
    r"\bwhy (?:do|does|cant|am|is) (?:i|this|it) (?:always |keep |keeps |still |never )*\w+|\bhow (?:do|can|should) i (?:stop|deal|cope|get|start|move|fix|handle|make|stick|stay)\b|\b(?:need|want|any) (?:some |your )?(?:advice|help with)\b")
ABOUT_THEMSELVES = re.compile(r"\b(?:i|im|ive|id|my|we|our|(?<!tell )(?<!teach )(?<!to )me)\b")

_OPENING = r"(?:^|[.!?,] )(?:(?:hey|hi|so|ok|okay|baymaxz|and|but|also|quick question|random question)[,:]? )*(?:(?:can|could|would|will) you )?(?:please )?"
# "Why is he like this?" and "what's up?" look like questions about the world, but they are not.
_NOT_THE_WORLD = (
    r"(?! (?:he|she|they|him|her|them|this|that|it|its|you|your|up|new|wrong|going on|happening|life|everything|everyone|everybody|nobody|the point|the matter)\b)")
FACT_QUESTION = re.compile(
    rf"{_OPENING}(?:explain|define|tell me (?:about|how|why)|what(?: is|s| are| was| were| does| do| did| causes?)|how (?:does|do|did|many|much|old|far|long|tall|big|fast|is|are)|"
    rf"why (?:does|do|did|is|are)|who (?:is|was|were|wrote|invented|discovered|painted)|when (?:did|was|is)|where (?:is|was|are)|which|whats the difference between){_NOT_THE_WORLD}\b")
RHETORICAL = re.compile(r"\b(?:people|men|women|some people|adults) (?:always|so|such|like this|like that|never|keep|even)\b|\b(?:whats|what is) the point\b")
WANTS_AN_EXPLANATION = re.compile(r"\b(?:explain|why|how (?:does|do|did)|tell me (?:about|how|why)|difference between|theory|meaning of|what (?:does|causes?))\b")
WANTS_RESEARCH = re.compile(r"\b(?:research|stud(?:y|ies) (?:say|show|on|about)|science|psycholog\w+|evidence)\b")

WINDING_DOWN = re.compile(
    r"^(?:ok(?:ay)? |alright |right,? |cool |great |aw |oh |well,? )*(?:thanks?|thank you|cheers|good ?night|bye|goodbye|see you|talk (?:to you )?later|i feel (?:a (?:bit|little) |much |so much )?better|"
    r"i (?:have|need) to go|ive got to go|got to go|gotta go)\b|^(?:right,? |ok(?:ay)? |well,? )*(?:im off(?: to (?:bed|sleep)| now)?(?=[.!]|$))")
MOST_WORDS_WHEN_WINDING_DOWN = 12

# Something that has just happened. With a request for help and no story, it gets ideas first and then one question.
NEWS = re.compile(
    r"\b(?:broke up|break up|breakup|split up|dumped|left me|ended it|lost (?:my|our|the)|got fired|been fired|fired me|laid off|made redundant|sacked|quit|resigned|failed|flunked|fell out|"
    r"fallen out|had (?:a|an|another) (?:\w+ )?(?:fight|argument|row)|died|passed away|divorc\w+|got rejected|been rejected|rejected me|turned (?:me|us) down|didnt get|cheated|kicked (?:me )?out|evicted|"
    r"got caught|cancelled|crashed|got robbed|stolen|messed up|screwed up)\b|"
    r"\bjust (?:found out|heard|got|had|told|lost|moved|been)\b")
_REQUEST_WORDS = re.compile(
    r"\b(?:and |so |now )*(?:i (?:really )?(?:dont|do not) know |tell me )?what (?:should|can|do|am) i (?:supposed to )?do(?: now| next| about it)?\b|\bwhat (?:to do)\b|\bwhat do you think(?: i should do)?\b|"
    r"\bhow (?:do|can|should) i (?:deal|cope|handle)(?: with)?(?: this| it| that)?\b|\b(?:any|some|need) (?:advice|ideas?|help)\b|\bplease\b|\bhelp\b|\bi dont know\b")
_GIVES_A_REASON = re.compile(r"\b(?:because|since|after|cause|over text|by text|when)\b")
MOST_WORDS_OF_BARE_NEWS = 9


def asks_about_the_world(message: str) -> bool:
    text = normalise(message)
    return bool(FACT_QUESTION.search(text)) and not ABOUT_THEMSELVES.search(text) and not RHETORICAL.search(text)


def is_winding_down(message: str) -> bool:
    text = normalise(message)
    return bool(WINDING_DOWN.search(text)) and len(text.split()) <= MOST_WORDS_WHEN_WINDING_DOWN


def is_fresh_news(message: str) -> bool:
    """True for "I just lost my job, what should I do?": the news, a request, and nothing about how it happened."""
    rest = _REQUEST_WORDS.sub(" ", normalise(message))
    return bool(NEWS.search(rest)) and not _GIVES_A_REASON.search(rest) and len(re.findall(r"[a-z0-9]+", rest)) <= MOST_WORDS_OF_BARE_NEWS


ASKS_WHY = re.compile(
    r"\b(?:dont|cant|never) (?:\w+ )?(?:understand|get|know|see|figure out|work out) why\b|\bwhy (?:do|does|is|am|cant) (?:i|this|it|that) (?:always |keep |keeps |still |never )*\w+")


def asks_why_without_a_cause(message: str) -> bool:
    """True for "I don't get why this keeps happening": they ask for a cause, and nothing they said points to one."""
    text = normalise(message)
    return bool(ASKS_WHY.search(text)) and bool(ABOUT_THEMSELVES.search(text)) and not re.search(r"\b(?:because|cause)\b", text)


def asks_for_help(message: str) -> bool:
    text = normalise(message)
    return bool(ASKS_FOR_HELP.search(text)) and bool(ABOUT_THEMSELVES.search(text))


def asks_for_a_view(message: str) -> bool:
    return asks_for_help(message) or bool(ASKS_FOR_THOUGHTS.search(normalise(message)))


def choose_clear_mode(message: str, is_safety_topic: bool, wants_to_be_heard: bool) -> Mode | None:
    """The first match wins. None means the wording does not decide it, so Gemini names the mode."""
    if is_safety_topic:
        return Mode.SAFETY
    if wants_to_be_heard:
        return Mode.VENTING
    if asks_for_a_view(message):
        return Mode.PERSPECTIVE
    if asks_about_the_world(message):
        return Mode.FACTUAL
    return None


def has_said_little(all_user_text: str) -> bool:
    return len(all_user_text.split()) < WORDS_THAT_TELL_A_STORY


def words_for(mode: Mode, message: str = "", all_user_text: str = "", fresh_news: bool = False, winding_down: bool = False, unknown_cause: bool = False) -> WordRange:
    """The target for this reply, including the special cases inside a mode."""
    if winding_down and mode is not Mode.SAFETY:
        return GOODBYE_WORDS
    if mode is Mode.PERSPECTIVE:
        if fresh_news:
            return FRESH_NEWS_WORDS
        if unknown_cause:
            return UNKNOWN_CAUSE_WORDS
        if not asks_for_help(message) and has_said_little(all_user_text):
            return LIGHT_QUESTION_WORDS
    if mode is Mode.STORY_KNOWN and all_user_text and has_said_little(all_user_text):
        return LITTLE_SAID_WORDS
    if mode is Mode.FACTUAL and WANTS_AN_EXPLANATION.search(normalise(message)):
        return EXPLANATION_WORDS
    return TARGET_WORDS[mode]


# What Gemini is told when the wording has already decided. VOICE.md describes how each mode sounds.
GUIDANCE = {
    Mode.VENTING: "They want to be heard. In 10 to 40 words: say back what happened using only their facts, then give one plain or dry reaction to the act itself, such as its timing or the order of events. Then stop. Short is right here, so never add a sentence to fill space. "
                  "The reaction is never about the other person's character, reasons or feelings, and never about the person's evening, plans, work or sleep, or what they were doing or hoping. Do not tell them that their feeling is reasonable or understandable, and do not announce that you are listening. "
                  "Do not say when something happens, or that it happened before, unless they did. No advice, not even as a question, no explanations and no research. Usually no question.",
    Mode.PERSPECTIVE: "They are asking for your help or your view. Respond to them first. Then give a clear view and one or two things to try, tied to what they told you, "
                      "and say what would change your mind if it is a choice. 100 to 200 words when you know the story, shorter for a light question. Do not answer with only a question. Anything they have not told you, such as how they did something, is a possibility and must be worded as one. Never state a cause as fact, and never make a claim about research or about how memory or the mind works. Word a possible cause with \"if\" or \"it could be\". If a note describes a habit they have not mentioned, use its suggestion and leave the habit out.",
    Mode.FACTUAL: "It is a question about the world. Answer it, and say so if you are not sure. Nothing about the person or why they ask, and no question back. "
                  "10 to 35 words for a plain fact. An explanation may be as long as it needs.",
}
FRESH_NEWS_GUIDANCE = (
    "This is fresh news and they are asking what to do, but you do not know the story. In 50 to 100 words: respond to the news, give one or two ideas that make sense however it happened, "
    "and only then ask one open question, such as what happened. The question comes last. Do not assume who caused it, how long it lasted or how they feel.")
UNKNOWN_CAUSE_GUIDANCE = (
    "They ask why something keeps happening, and you do not know. In 20 to 70 words: reflect what they said, using their details, then ask one open question about what happens in that moment. "
    "Give no cause, not even a possible one, no advice yet, and no claim about research, memory or the mind. Do not say when it happened, how many times, or what it was like, unless they did, not even inside the question. The question comes last.")
# Replaces the end of the story-known line while they have said very little.
_STORY_KNOWN_ENDING = ("Then one question about that detail if the answer would help you understand what happened or what it means to them, never trivia, or stop. 60 to 140 words.")
_LITTLE_SAID_ENDING = (
    "They have said very little so far, so 25 to 60 words in three sentences. First, put what they told you in your own words, using all of their facts and no others. Second, a short, plain response that fits what happened. After a loss or a death, respond to the person who is gone. "
    "Third, one open question about what happened from where they were, not about what the task, the paper or the other person was like. "
    "If they say they couldn't do something, say that they couldn't, and nothing about the thing itself. You do not know why it went wrong, so never say or hint that something did not match, line up with or reflect their effort, or was unexpected, unfamiliar or not what they were ready for. "
    "Do not say when it happened, whether it happened before, or what the moment was like, and add no object, place or habit they did not mention, such as books or a desk, not even inside the question. No verdict such as \"that's a frustrating result\".")
CHOOSING_GUIDANCE = (
    "Name the mode first, then write to fit it.\n"
    "  story-known: something is on their mind and, in this conversation, they have given at least one specific detail (who, when, how, or what was said). Reflect one of those details. If something went wrong, never say or guess why, unless they did, not even as a question. Never name a feeling they have not named. "
    f"{_STORY_KNOWN_ENDING}\n"
    "  share-no-story: something hard has happened or they feel bad, and there are no details yet. Respond only to the news, then ask one open question that invites the story. No advice. 15 to 50 words.\n"
    "  everyday: a joke, good news, a greeting, small talk or a goodbye. 3 to 40 words. A joke with something painful in it is not everyday: choose by the painful part, and do not joke back.")
CHOOSING_GUIDANCE_LITTLE_SAID = CHOOSING_GUIDANCE.replace(_STORY_KNOWN_ENDING, _LITTLE_SAID_ENDING)
