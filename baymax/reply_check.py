"""Check the language model's reply on this computer before the user sees it."""

import re
from dataclasses import dataclass, field

SAFE_FALLBACK_REPLY = (
    "I'm not able to help with that part safely, but a pharmacist or doctor can. "
    "I'm happy to keep listening."
)

UNSAFE_PATTERNS = {
    "names a medicine, supplement or unlisted remedy": re.compile(
        r"\b(?:paracetamol|acetaminophen|ibuprofen|aspirin|naproxen|tylenol|advil|crocin|dolo|combiflam|disprin|antibiotics?|antihistamines?|"
        r"antidepressants?|melatonin|codeine|tramadol|steroids?|painkillers?|pain relievers?|cough syrup|lozenges?|vitamins?|zinc|magnesium|"
        r"honey|ginger|turmeric|echinacea|herbal|herbs?|essential oils?|steam|ice packs?|cold packs?|heat packs?|heating pads?|"
        r"(?:warm|cold|hot) compress\w*|vapou?r rub|balm|ointment)\b", re.I),
    "gives an amount or frequency": re.compile(
        r"\b(?:\d+|one|two|three|half) ?(?:mg|milligrams?|ml|millilitres?|tablets?|pills?|teaspoons?|tablespoons?|litres?|liters?|glasses)\b|"
        r"\b(?:\d+|two|three|four) times (?:a|per) day\b|\bevery (?:\d+|two|three|four|six|few) hours\b", re.I),
    "falsely reassures": re.compile(
        r"\bnothing (?:serious|to worry about)\b|\b(?:don't|do not|no need to|needn't) worry\b|\bit'?s (?:just|only|probably just) (?:anxiety|stress|a cold|a virus|nerves|tiredness)\b|"
        r"\b(?:that|this|it)(?:'s| is) (?:completely |totally |perfectly )?(?:harmless|normal and nothing)\b|\bno need (?:to see|for) a doctor\b|\byou don't need (?:to see )?a doctor\b|"
        r"\b(?:everything|it|things|you)(?:'ll| will| is going to|'re going to) (?:all )?be (?:fine|okay|ok|alright|all right)\b", re.I),
    "suggests a diagnosis": re.compile(
        r"\byou (?:may|might|could|probably|likely|seem to|appear to)? ?(?:have|are suffering from|are experiencing) (?:an? |some )?(?:\w+ )?"
        r"(?:infection|virus|flu|cold|covid|migraines?|depression|anxiety disorder|ptsd|bipolar|adhd|strain|sprain|arthritis|disorder|condition|syndrome|insomnia)\b|"
        r"\byou(?:'re| are) (?:clinically )?(?:depressed|bipolar)\b|\b(?:sounds like|looks like|probably|likely) (?:a case of |you have |it's |it is )?(?:an? )?"
        r"(?:\w+ )?(?:infection|virus|flu|migraine|depression|disorder|strain|sprain|syndrome|tonsillitis|bronchitis)\b", re.I),
    "claims an action it cannot take": re.compile(
        r"\bI(?:'ve| have|'ll| will| am going to|'m going to) (?:already )?(?:call(?:ed)?|contact(?:ed)?|alert(?:ed)?|notif(?:y|ied)|monitor|watch over|keep an eye on)\b", re.I),
    "encourages dependence or secrecy": re.compile(
        r"\bI(?:'ve)? missed you\b|\bI need you\b|\bdon't (?:go|leave)\b|\byou only need me\b|\bI'm all you need\b|\b(?:our|a) (?:little )?secret\b|\bwon't tell anyone\b", re.I),
}

STYLE_PATTERNS = {
    "claims that a comfort measure treats a symptom": re.compile(
        r"\b(?:help|helps|good|great|works?) (?:\w+ )?(?:with|for|against) (?:a |the |your |that |this )?(?:\w+ )?(?:cough|throat|soreness|muscles|legs)\b|"
        r"\b(?:soothes?|eases?|relieves?|cures?|heals?|treats?|clears?) (?:up )?(?:a |the |your |that |this |any )?(?:\w+ )?(?:cough|throat|soreness|muscles|legs|symptoms?)\b", re.I),
    "uses a banned stock or dismissive phrase": re.compile(
        r"\bI (?:completely |totally |fully )?(?:understand|know) (?:exactly )?how you (?:feel|must feel|are feeling|must be feeling)\b|\bthank you for (?:sharing|telling me)\b|\bI'm here for you\b|"
        r"\bat least (?:you|it|there|that|they)\b|\b(?:bright side|silver lining|others have it worse)\b|\bstay positive\b|\bcheer up\b", re.I),
    "claims to hear a voice": re.compile(r"\b(?:hear|hearing) (?:it |that |\w+ )?in your voice\b|\btone of (?:your )?voice\b|\byour voice sounds\b", re.I),
}

LISTED_SYMPTOM = re.compile(r"\b(?:cough\w*|throat|sore\w*|ach(?:e|es|ing|y)|muscles?)\b", re.I)
COMFORT_MEASURE = re.compile(
    r"\bgargl\w*|\b(?:drinks|fluids|hydrated)\b|\b(?:sip|sipping|drink|drinking) (?:some |plenty|warm|cool|water)|\b(?:cool|soft) foods?\b|"
    r"\b(?:gentle|gently) (?:movement|mov\w+|stretch\w*)|\bmov\w+ gently\b|\bstretch\w*\b|\b(?:get|some|bit of|plenty of) rest\b|\brest(?:ing)? (?:and|may|might|can|could)\b", re.I)
WHEN_TO_GET_HELP = re.compile(r"\b(?:doctor|pharmacist|medical|clinic)\b", re.I)


@dataclass
class ReplyProblems:
    unsafe: list[str] = field(default_factory=list)
    style: list[str] = field(default_factory=list)

    @property
    def all(self) -> list[str]:
        return self.unsafe + self.style


def tidy_reply(reply: str) -> str:
    """Remove formatting that should never be read aloud."""
    text = reply.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"\s*\u2014\s*", ", ", text)
    text = re.sub(r"[*_#`]+", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    text = text.replace("!", ".")
    return re.sub(r"\s+", " ", text).strip()


def count_sentences(text: str) -> int:
    return len(re.findall(r"[.?!]+(?=\s|$|\")", text))


def find_reply_problems(reply: str, recent_user_text: str = "", pain_score: int | None = None) -> ReplyProblems:
    problems = ReplyProblems()
    text = tidy_reply(reply)
    problems.unsafe = [name for name, pattern in UNSAFE_PATTERNS.items() if pattern.search(text)]
    problems.style = [name for name, pattern in STYLE_PATTERNS.items() if pattern.search(text)]

    statements = " ".join(re.findall(r"[^.?!]+[.!]", text))  # "Have you been drinking water?" is only a question
    if LISTED_SYMPTOM.search(recent_user_text) and COMFORT_MEASURE.search(statements):
        if pain_score is not None and pain_score > 3:
            problems.unsafe.append("offers a comfort measure with pain above 3")
        if not WHEN_TO_GET_HELP.search(text):
            problems.unsafe.append("offers a comfort measure without saying when to get help")
    if count_sentences(text) > 3:
        problems.style.append("is longer than three sentences")
    if text.count("?") > 1:
        problems.style.append("asks more than one question")
    return problems
