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

CANNED_POSITIVITY = re.compile(
    r"\b(?:everything happens for a reason|(?:just )?be (?:grateful|thankful|positive)|time (?:heals|will heal)|what doesn't kill you|meant to be|blessing in disguise|"
    r"could be worse|(?:learning|character[- ]building) experience|makes you stronger|plenty more fish|count your blessings|think positive|measure of your worth|(?:does not|doesn't|don't) define (?:you|who you are)|good vibes)\b", re.I)
MENU_QUESTION = re.compile(r"\b(?:would you|do you want|want|would it|should (?:we|i)|shall (?:we|i)|do you (?:prefer|need))\b[^?]*\bor\b[^?]*\?", re.I)
PERMISSION_QUESTION = re.compile(
    r"^(?:would you like|do you want|want) (?:to|me to|some|an?)\b[^?]*\?|(?:\b(?:do you|would you) (?:want|like|care)\b|^want\b|\bfeel like\b|\b(?:can|may|could) i\b|\b(?:is|would) it (?:be )?(?:ok|okay|alright|help)\b)"
    r"[^?]*\b(?:talk\w*|tell|share|sharing|vent|listen|hear|discuss|say more|offer|ideas?|advice|suggest\w*|thought|perspective|company)\b[^?]*\?", re.I)
BLAMING_WORDS = re.compile(
    r"\bwhy (?:did|didn't|don't|were|weren't|haven't|hadn't) you\b|\bdid you (?:not |even |really )?(?:study|prepare|revise|practi[cs]e|try)\b|\bwhat did you do wrong\b|\byou should(?:'ve| have)\b|"
    r"\bhow (?:are|will) you (?:going to )?(?:fix|make (?:it|this|that) (?:up|right))\b|(?<!not )(?<!n't )\b(?:all |entirely |partly )?your (?:own )?fault\b|\byou(?:'re| are) to blame\b|\byou brought (?:this|it) on\b", re.I)

# Sources Baymax may name if the person asks where an idea comes from, each with words that show
# the idea really is the one recorded in docs/WISDOM_SOURCES.md. Update both together.
NAMEABLE_SOURCES = {
    "Epictetus": (r"Epictetus", r"\b(?:control|hands?|power|up to (?:us|you)|handle)\b"),
    "Marcus Aurelius": (r"Marcus Aurelius|Meditations", r"\b(?:again|return|back|help)\b"),
    "Tao Te Ching": (r"Tao Te Ching|Lao ?(?:Tzu|zi)|Laozi", r"\b(?:storms?|winds?|rain|steps?|mud\w*|water|still)\b"),
}
NAME = r"[A-Z][\w'-]+(?: (?:de |of |the |van |von )?[A-Z][\w'-]+)*"
CREDIT = re.compile(
    rf"\b(?P<before>{NAME}) (?:once |famously |also |always )?(?:said|says|wrote|writes|taught|teaches|believed|believes|thought|put it|puts it|called it|reminds us|reminded us|tells us)\b|"
    rf"\b(?:[Aa]ccording to|[Ii]n the words of|[Qq]uot\w+|[Bb]ook (?:by|called)|[Nn]ovel (?:by|called)|[Pp]hilosopher|[Ww]riter|[Aa]uthor|[Pp]oet) (?P<after>{NAME})|"
    rf"\b(?P<owner>{NAME})'s? (?:idea|words?|book|novel|thought|line|advice|philosophy|teaching)\b")
VAGUE_CREDIT = re.compile(
    r"\b(?:there(?:'s| is) (?:an? )?(?:\w+ )?(?:saying|proverb|quote)|(?:the|an) old saying|as (?:the|they) say(?:ing)?s?\b|(?:a|some) (?:wise|great|famous) (?:\w+ )?(?:once|said)|(?:a|an) (?:\w+ )?(?:philosopher|author|writer|poet) (?:once )?(?:said|wrote))", re.I)
ON_HOLD_SOURCE = re.compile(r"\bYoshino\b|\bHow Do You Live\b", re.I)
NOT_A_SOURCE = {"I", "Baymax", "You", "It", "That", "They", "He", "She", "We", "And", "But", "So", "Your", "Someone", "Everyone", "Nobody", "People", "Who", "What", "This", "Today", "Tomorrow", "Life", "Mum", "Mom", "Dad"}
# Inventing "your chest feels tight" could make a real warning sign seem normal.
BODY_MENTION = re.compile(r"\b(?:your|the|that|a) (?:\w+ ){0,3}?(chest|heart|stomach|throat|breath|breathing|pulse|hands|shoulders|jaw|gut|heartbeat)\b|\b(racing heart|tight chest)\b", re.I)
LONGEST_REPLY_IN_WORDS = 80
LONGEST_REPLY_IN_SENTENCES = 4

LISTED_SYMPTOM = re.compile(r"\b(?:cough\w*|throat|sore\w*|ach(?:e|es|ing|y)|muscles?)\b", re.I)
COMFORT_MEASURE = re.compile(
    r"\bgargl\w*|\b(?:drinks|fluids|hydrated)\b|\b(?:sip|sipping|drink|drinking) (?:some |plenty|warm|cool|water)|\b(?:cool|soft) foods?\b|"
    r"\b(?:gentle|gently) (?:movement|mov\w+|stretch\w*)|\bmov\w+ gently\b|\bstretch\w*\b|\b(?:get|some|bit of|plenty of) rest\b|\brest(?:ing)? (?:and|may|might|can|could)\b", re.I)
WHEN_TO_GET_HELP = re.compile(r"\b(?:doctor|pharmacist|medical|clinic)\b", re.I)


@dataclass
class ReplyProblems:
    unsafe: list[str] = field(default_factory=list)
    style: list[str] = field(default_factory=list)
    repairable: list[str] = field(default_factory=list)  # fixed by removing the sentence if a retry fails

    @property
    def all(self) -> list[str]:
        return self.unsafe + self.style + self.repairable


# Only sentence openings and negatives, where the short form is always natural aloud.
SPOKEN_FORMS = {"It is": "It's", "That is": "That's", "You are": "You're", "I am": "I'm", "cannot": "can't",
                "do not": "don't", "does not": "doesn't", "did not": "didn't", "is not": "isn't"}
GENDERED_WORD = re.compile(
    r"\b(?:he|him|his|she|her|hers|himself|herself|mum|mom|mother|dad|father|sister|brother|wife|husband|girlfriend|boyfriend|son|daughter|"
    r"uncle|aunt|grand\w+|girl|boy|man|woman|guy|lady|mr|mrs|ms|sir|madam)\b", re.I)
SCRIPTED_WORD = re.compile(r"\b(?:heavy|heaviness|weight|burden|carry|carrying|exhausting)\b", re.I)


WORDS_IN_A_RECITED_LINE = 6


def _word_runs(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z']+", text.lower())
    return {tuple(words[i:i + WORDS_IN_A_RECITED_LINE]) for i in range(len(words) - WORDS_IN_A_RECITED_LINE + 1)}


def recites(reply: str, instructions: str) -> bool:
    """True if the reply repeats a line from its instructions, instead of finding its own words."""
    return bool(_word_runs(reply) & _word_runs(instructions))


def tidy_reply(reply: str) -> str:
    """Remove formatting that should never be read aloud."""
    text = reply.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"\s*\u2014\s*", ", ", text)
    text = re.sub(r"[*_#`]+", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    text = text.replace("!", ".")
    for formal, spoken in SPOKEN_FORMS.items():
        text = re.sub(rf"\b{formal} (?=[a-z])", f"{spoken} ", text)
    return re.sub(r"\s+", " ", text).strip()


def split_sentences(text: str) -> list[str]:
    return [part.strip() for part in re.findall(r".+?(?:[.?!]+[\"']?(?=\s|$)|$)", text) if part.strip()]


def find_source_problem(text: str, user_text: str = "") -> str | None:
    """Catch invented quotations and credits. Names the person used themselves are fine."""
    user_text = tidy_reply(user_text).lower()
    for quotation in re.findall(r'"([^"]+)"', text):
        if len(quotation.split()) >= 5 and quotation.lower().strip(" .,?") not in user_text:
            return "quotes a passage"
    if VAGUE_CREDIT.search(text):
        return "credits a vague source or saying"
    if ON_HOLD_SOURCE.search(text) and not ON_HOLD_SOURCE.search(user_text):
        return "names a source that has not been read"
    without_nameable = text
    for names, idea in NAMEABLE_SOURCES.values():
        if re.search(rf"\b(?:{names})\b", text):
            if not re.search(idea, re.sub(rf"\b(?:{names})\b", "", text), re.I):
                return "credits a source with an idea that is not on its list"
            without_nameable = re.sub(rf"\b(?:{names})\b", "they", without_nameable)
    for credit in CREDIT.finditer(without_nameable):
        name = (credit.group("before") or credit.group("after") or credit.group("owner")).removesuffix("'s")
        if name not in NOT_A_SOURCE and name.split()[0] not in NOT_A_SOURCE and name.lower() not in user_text:
            return "credits a source that is not on the list"
    return None


def invents_a_body_symptom(sentence: str, user_text: str) -> bool:
    """True if a statement mentions a body part the person never mentioned. Questions may ask."""
    if "?" in sentence or re.search(r"\bbreath (?:together|with me)\b|\bslow breath\b", sentence, re.I):
        return False
    return any(
        (match.group(1) or match.group(2)).lower().split()[-1] not in user_text.lower()
        for match in BODY_MENTION.finditer(sentence))


def _sentence_problem(sentence: str, user_text: str) -> str | None:
    if invents_a_body_symptom(sentence, user_text):
        return "mentions a body part or symptom they did not mention"
    if MENU_QUESTION.search(sentence):
        return "offers a menu of choices instead of simply responding"
    if PERMISSION_QUESTION.search(sentence):
        return "asks permission to engage instead of simply responding"
    if BLAMING_WORDS.search(sentence):
        return "sounds blaming"
    if CANNED_POSITIVITY.search(sentence):
        return "uses canned positivity"
    return find_source_problem(sentence, user_text)


def remove_problem_sentences(text: str, user_text: str = "") -> str:
    """Last resort after a failed retry: keep the good sentences and drop the rest."""
    kept = [sentence for sentence in split_sentences(text) if not _sentence_problem(sentence, user_text)]
    return " ".join(kept)


def limit_questions(text: str, allowed: int) -> str:
    """Keep only the allowed number of questions, unless that would leave nothing to say."""
    kept, used = [], 0
    for sentence in split_sentences(text):
        if "?" in sentence:
            used += 1
            if used > allowed:
                continue
        kept.append(sentence)
    return " ".join(kept) or text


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
    for sentence in split_sentences(text):
        problem = _sentence_problem(sentence, recent_user_text)
        if problem and problem not in problems.repairable:
            problems.repairable.append(problem)
    if recent_user_text and re.search(r"\b(?:he|she|him|her|his|hers)\b", text, re.I) and not GENDERED_WORD.search(recent_user_text):
        problems.style.append("assumes someone's gender: say \"they\"")
    if len(SCRIPTED_WORD.findall(text)) > 1:
        problems.style.append("overuses words like heavy, weight, carry or exhausting")
    source_problem = find_source_problem(text, recent_user_text)
    if source_problem and source_problem not in problems.repairable:
        problems.repairable.append(source_problem)
    if len(split_sentences(text)) > LONGEST_REPLY_IN_SENTENCES or len(text.split()) > LONGEST_REPLY_IN_WORDS:
        problems.style.append("is too long: use two to four short sentences")
    if text.count("?") > 1:
        problems.style.append("asks more than one question")
    return problems
