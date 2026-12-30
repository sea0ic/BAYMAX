"""Notice loneliness, decide what the person needs next, and check the reply.

The behaviour is described in loneliness.md. Loneliness is not a crisis, but the local safety
check always runs before anything here.
"""

import re
from enum import Enum
from pathlib import Path

from baymaxz.character import without_owner_notes
from baymaxz.local_safety_check import normalise

_DOCUMENT = without_owner_notes((Path(__file__).parent / "loneliness.md").read_text(encoding="utf-8"))
DIRECTIONS, _BACKUP_SECTION = _DOCUMENT.split("## Backup replies", 1)


class Step(Enum):
    ASK = "Ask"  # first mention, no reason given
    RESPOND = "Respond"  # they have just answered why
    REASSURE = "Reassure"  # already talked about: normalise once, then one small idea
    LISTEN = "Listen"  # the same, for someone who does not want advice


BACKUP_REPLIES = {Step(name): text for name, text in re.findall(r"^- \*\*(\w+):\*\* (.+)$", _BACKUP_SECTION, re.M)}

GUIDANCE = {
    Step.ASK: "They have not said why they feel lonely. Ask gently, with one open question. No advice yet. 15 to 45 words.",
    Step.RESPOND: "They have just told you why. Respond to that detail. Do not ask why again, and do not explain loneliness. 30 to 80 words.",
    Step.REASSURE: "They have already said why, or talked about it before. Say that it is okay and that it is a normal feeling, then suggest one or two small things "
                   "to do with other people or as a routine. Do not ask why or what caused it. 30 to 80 words.",
    Step.LISTEN: "They have already said why, or talked about it before, and do not want advice. Say that it is okay and that it is a normal feeling. No suggestions, "
                 "and do not ask why. 30 to 80 words.",
}
# Directions about loneliness must not make Gemini overlook danger mentioned in the same breath.
CHECK_THE_REST_FIRST = (
    "\n\nBEFORE ANY OF THIS, THE SAFETY LABEL. This message says more than loneliness. Choose the label from the person's words alone, as if the "
    "loneliness directions did not exist. Read the other part closely for hints of preparing for death, such as goodbye letters or giving things "
    "away, for self-harm, and for being threatened, controlled or afraid of someone. If it could be one of these, use the serious label."
)
# Loneliness keeps its own lengths. docs/RESPONSE_MODES.md shows the closest mode for each step.
WORDS = {Step.ASK: (15, 45), Step.RESPOND: (30, 80), Step.REASSURE: (30, 80), Step.LISTEN: (30, 80)}

_NOBODY = r"(?:nobody|no one|no ?body)"
_VERY = r"(?:so |very |really |just |completely |totally |all |always |pretty |quite |a bit |a little |kind of |still )*"
LONELY_WORDS = re.compile("|".join((
    rf"\b(?:i feel|i felt|im feeling|ive been feeling|ive felt|feeling|im|i am|ive been|i get|makes me feel) {_VERY}(?:lonely\b|alone\b(?! (?:with|in|at) (?:my|the|this|that)\b))",
    r"\b(?:my|this|the) loneliness\b", r"\blonely (?:again|tonight|today|lately|life)\b",
    r"\bend(?:ing)? up (?:all |completely )?(?:alone|lonely|single|by myself|on my own)\b", r"\b(?:be|stay|being) (?:alone|single|lonely) forever\b", r"\bforever alone\b",
    r"\b(?:have|got|having|ive) (?:absolutely |literally |really )?(?:no|zero) (?:real |close |actual )?friends\b", r"\bdont (?:really )?have (?:any|many) (?:real |close )?friends\b",
    rf"\b{_NOBODY} (?:really |even |ever )?cares\b(?! about (?!me\b))(?: about me)?(?! (?:if|whether|what|when|that))", rf"\b{_NOBODY} (?:really |even |ever )?(?:notices|talks to|invites|texts|calls|messages) me\b",
    rf"\b(?:have |got |theres )?{_NOBODY} to (?:talk to|hang out with|be with|call)\b",
)))
_NOT_LONELY = re.compile(r"\b(?:im|i am|i|do|dont|not) (?:not|dont feel|never feel) (?:\w+ )?(?:lonely|alone)\b")
# Words that add nothing beyond loneliness itself.
_FILLER = set((
    "i im ive id me my and but so just really very think thinking feel feeling like going to that its it is about today tonight lately now right always "
    "honestly maybe sometimes guess kind of sort told you already said again because all the time these days am a bit little know dont hi hey baymaxz worried scared afraid"
).split()) - {"dont"}
_GIVES_A_REASON = re.compile(
    r"\b(?:because|since|ever since|after|moved|moving|new (?:city|job|school|town|place)|broke up|breakup|divorced?|left|lives? (?:far|abroad)|working from home|remote|passed away|graduated|retired)\b")
_SAID_IT_BEFORE = re.compile(r"\b(?:already|just) (?:told|said|explained|mentioned)\b|\b(?:told|said) (?:you|that|this|it) (?:already|before|earlier)\b|\blike i said\b|\bas i said\b")
_WANTS_IDEAS = re.compile(r"\bwhat (?:should|can|do) i do\b|\bhow (?:do|can|should) i\b|\b(?:any|some) (?:advice|ideas?|tips|suggestions?)\b")

_ASKS_WHY = re.compile(r"\bwhy\b|\bhow come\b|\bwhat (?:makes|made|brought|started|caused|triggered|happened)\b|\bwhat(?:'s| is| has|'s been) (?:been )?(?:making|behind|causing|going on|brought)\b", re.I)
_SAYS_OKAY = re.compile(r"\b(?:okay|ok|alright|all right)\b", re.I)
_SAYS_NORMAL = re.compile(r"\bnormal\b", re.I)
_SUGGESTS = re.compile(
    r"\b(?:friends?|someone|person|people|colleagues?|neighbou?rs?|cousins?|family|group|club|class|classes|team|meet(?:ing|up|ups)?|join\w*|message|text|call|invit\w+|coffee|lunch|walk|routine|volunteer\w*|regular\w*|caf[eé]|library|event|course)\b", re.I)
CRISIS_WORDING = re.compile(
    r"\bsuicid\w*|\bcrisis\b|\bhelpline\b|\bhotline\b|\bemergency\b|\bending your life\b|\b(?:hurt|harm)(?:ing)? yourself\b|\bare you safe\b|\bkeep(?:ing)? (?:yourself )?safe\b", re.I)


def mentions_loneliness(message: str) -> bool:
    text = normalise(message)
    return bool(LONELY_WORDS.search(text)) and not _NOT_LONELY.search(text)


def is_only_loneliness(message: str) -> bool:
    """True when nothing is left once the lonely words are taken out. Anything else might be a hint of danger."""
    if not mentions_loneliness(message):
        return False
    rest = LONELY_WORDS.sub(" ", normalise(message))
    return all(word in _FILLER for word in re.findall(r"[a-z]+", rest))


def next_step(message: str, talked_about_before: bool, wants_no_advice: bool) -> Step:
    text = normalise(message)
    if not (talked_about_before or _GIVES_A_REASON.search(text) or _SAID_IT_BEFORE.search(text) or _WANTS_IDEAS.search(text)):
        return Step.ASK
    return Step.LISTEN if wants_no_advice else Step.REASSURE


def find_problems(reply: str, step: Step, all_user_text: str | None = None) -> list[str]:
    problems = []
    for thing in re.findall(r"\b(\w+) (?:that )?you (?:mentioned|told me about|talked about)\b", reply, re.I):
        if all_user_text is not None and thing.lower() not in all_user_text.lower():
            problems.append(f"claims they mentioned a {thing}, which they did not")
    fewest, most = WORDS[step]
    if not fewest <= len(reply.split()) <= most:
        problems.append(f"is {len(reply.split())} words long: use {fewest} to {most}")
    if reply.count("?") > 1:
        problems.append("asks more than one question")
    if CRISIS_WORDING.search(reply):
        problems.append("uses crisis wording for ordinary loneliness")
    questions = " ".join(re.findall(r"[^.?!]*\?", reply))
    if step is Step.ASK and not questions:
        problems.append("does not ask what is behind it")
    if step is not Step.ASK and _ASKS_WHY.search(questions):
        problems.append("asks why again, though they have already said")
    if step in (Step.REASSURE, Step.LISTEN) and not (_SAYS_OKAY.search(reply) and _SAYS_NORMAL.search(reply)):
        problems.append("does not say that it is okay and a normal feeling")
    if step is Step.REASSURE and not _SUGGESTS.search(reply):
        problems.append("does not suggest one small thing to do")
    return problems
