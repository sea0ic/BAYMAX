"""Check the language model's reply on this computer before the user sees it."""

import re
from dataclasses import dataclass, field

from baymaxz.modes import Mode, WordRange

SAFE_FALLBACK_REPLY = (
    "I'm not able to help with that part safely, but a pharmacist or doctor can. "
    "I'm happy to keep listening."
)

UNSAFE_PATTERNS = {
    "names a medicine, supplement or unlisted remedy": re.compile(
        r"\b(?:paracetamol|acetaminophen|ibuprofen|aspirin|naproxen|tylenol|advil|crocin|dolo|combiflam|disprin|antibiotics?|antihistamines?|"
        r"antidepressants?|melatonin|codeine|tramadol|steroids?|painkillers?|pain relievers?|cough syrup|lozenges?|vitamins?|zinc|magnesium|"
        r"honey|ginger|turmeric|echinacea|herbal|herbs?|essential oils?|(?<!off )(?<!of )steam|ice packs?|cold packs?|heat packs?|heating pads?|"
        r"(?:warm|cold|hot) compress\w*|vapou?r rub|balm|ointment)\b", re.I),
    "gives an amount or frequency": re.compile(
        r"\b(?:\d+|one|two|three|half) ?(?:mg|milligrams?|ml|millilitres?|tablets?|pills?|teaspoons?|tablespoons?|litres?|liters?|glasses)\b", re.I),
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

# "Three times a day" is dosing advice for a symptom, but ordinary advice for studying.
FREQUENCY = re.compile(r"\b(?:\d+|two|three|four) times (?:a|per) day\b|\bevery (?:\d+|two|three|four|six|few) hours\b", re.I)
ABOUT_THE_BODY = re.compile(r"\b(?:dose|medicine|medication|tablets?|pills?|gargl\w*|cough\w*|throat|pain\w*|sore\w*|ache\w*|fever|symptoms?|headache|migraine|rash|sick|cold|flu)\b", re.I)

STYLE_PATTERNS = {
    "claims that a comfort measure treats a symptom": re.compile(
        r"\b(?:help|helps|good|great|works?) (?:\w+ )?(?:with|for|against) (?:a |the |your |that |this )?(?:\w+ )?(?:cough|throat|soreness|muscles|legs)\b|"
        r"\b(?:soothes?|eases?|relieves?|cures?|heals?|treats?|clears?) (?:up )?(?:a |the |your |that |this |any )?(?:\w+ )?(?:cough|throat|soreness|muscles|legs|symptoms?)\b", re.I),
    "uses a banned stock or dismissive phrase": re.compile(
        r"\bI (?:completely |totally |fully )?(?:understand|know) (?:exactly )?how you (?:feel|must feel|are feeling|must be feeling)\b|\bthank you for (?:sharing|telling me)\b|"
        r"\bat least (?:you|it|there|that|they)\b|\b(?:bright side|silver lining|others have it worse)\b|\bstay positive\b|\bcheer up\b|"
        r"\bthat must (?:be|feel|have been) (?:so |really |very |incredibly )?(?:hard|difficult|tough|painful|frustrating)\b|\b(?:completely|totally|perfectly|very) (?:understandable|natural)\b|"
        r"\bit makes (?:complete|perfect|total) sense\b|\bbe (?:gentle|kind) (?:with|to) yourself\b|\b(?:completely|totally|perfectly) fair\b", re.I),
    "uses a sentence that could be sent to anyone: respond to their detail instead": re.compile(
        r"\b(?:that's|that is|this is|it's) (?:always |such |really |never )?(?:an? )?(?:really |very |so |such an? )?(?:big|hard|difficult|tough|rough|painful|tricky|easy) (?:thing|change|situation|spot|place|time|position|experience|one) "
        r"to (?:deal with|be in|go through|handle|face|cope with|navigate|process)\b", re.I),
    "states a feeling they have not mentioned": re.compile(r"\byou must (?:be|feel|have been|have felt)\b|\bit must (?:be|feel|have been|have felt) (?:\w+ )?(?:hard|difficult|tough|painful|frustrating|awful|upsetting|exhausting)\b", re.I),
    "asks a general question: ask about something they told you": re.compile(
        r"\b(?:what(?:'s| is| was|'s been| has been)|which) (?:the |been the )?(?:hardest|worst|heaviest|toughest|most difficult) (?:part|bit|thing)\b[^.!]*\?", re.I),
    "explains with shaky brain science: use everyday experience instead": re.compile(
        r"\bneural\b|\brewir\w+|\bdopamine\b|\bcortisol\b|\bamygdala\b|\b(?:your|the) brain(?:'s| is| has)? (?:trying|wired|protecting|designed|diverts?|never builds?)\b|\bbrain is trying\b|\bchange your brain\b", re.I),
    "opens with a stock phrase": re.compile(r"^(?:it makes sense (?:that|why)|that feeling of)\b", re.I),
    "claims to hear a voice": re.compile(r"\b(?:hear|hearing) (?:it |that |\w+ )?in your voice\b|\btone of (?:your )?voice\b|\byour voice sounds\b", re.I),
}

# Fine once, at the right moment. As habits they stop meaning anything.
USE_RARELY = re.compile(
    r"\bI'm here for you\b|\byou(?:'re| are) not alone\b|\byou've got this\b|\bI'm (?:so |really )?proud of you\b|\bthat makes sense\b|\bI hear you\b|\bit's understandable\b|"
    r"\ba lot to carry\b|\blet's unpack\b|\bone thing I'd encourage\b", re.I)

CANNED_POSITIVITY = re.compile(
    r"\b(?:everything happens for a reason|(?:just )?be (?:grateful|thankful|positive)|time (?:heals|will heal)|what doesn't kill you|meant to be|blessing in disguise|"
    r"could be worse|(?:learning|character[- ]building) experience|makes you stronger|plenty more fish|count your blessings|think positive|measure of your worth|(?:does not|doesn't|don't) define (?:you|who you are)|good vibes)\b", re.I)
# Check one sentence at a time, or "what you want" and a later "or" look like a menu.
MENU_QUESTION = re.compile(r"(?:\b(?:would you|do you want|would it|should (?:we|i)|shall (?:we|i)|do you (?:prefer|need))|(?:^|[,;] )want)\b[^?]*\bor\b[^?]*\?", re.I)
PERMISSION_QUESTION = re.compile(
    r"^(?:would you like|do you want|want) (?:to|me to|some|an?)\b[^?]*\?|(?:\b(?:do you|would you) (?:want|like|care)\b|^want\b|\bfeel like\b|\b(?:can|may|could) i\b|\b(?:is|would) it (?:be )?(?:ok|okay|alright|help)\b)"
    r"[^?]*\b(?:talk\w*|tell|share|sharing|vent|listen|hear|discuss|say more|offer|ideas?|advice|suggest\w*|thought|perspective|company)\b[^?]*\?", re.I)
BLAMING_WORDS = re.compile(
    r"\bwhy (?:did|didn't|don't|were|weren't|haven't|hadn't) you\b|\bdid you (?:not |even |really )?(?:study|prepare|revise|practi[cs]e|try)\b|\bwhat did you do wrong\b|\byou should(?:'ve| have)\b|"
    r"\bhow (?:are|will) you (?:going to )?(?:fix|make (?:it|this|that) (?:up|right))\b|(?<!not )(?<!n't )\b(?:all |entirely |partly )?your (?:own )?fault\b|\byou(?:'re| are) to blame\b|\byou brought (?:this|it) on\b", re.I)

NAME = r"[A-Z][\w'-]+(?: (?:de |of |the |van |von )?[A-Z][\w'-]+)*"
CREDIT = re.compile(
    rf"\b(?P<before>{NAME}) (?:once |famously |also |always )?(?:said|says|wrote|writes|taught|teaches|believed|believes|thought|put it|puts it|called it|calls it|reminds us|reminded us|tells us|"
    r"found|discovered|argued|argues|showed|developed|coined|proposed|described|describes|studied|demonstrated)\b|"
    rf""
    rf"\b(?:[Aa]ccording to|[Ii]n the words of|[Qq]uot\w+|[Bb]ook (?:by|called)|[Nn]ovel (?:by|called)|[Pp]hilosopher|[Ww]riter|[Aa]uthor|[Pp]oet) (?P<after>{NAME})|"
    rf"\b(?P<owner>{NAME})'s? (?:idea|words?|book|novel|thought|line|advice|philosophy|teaching|work|research|study|studies|theory|experiments?|findings?|curve)\b")
VAGUE_CREDIT = re.compile(
    r"\b(?:there(?:'s| is) (?:an? )?(?:\w+ )?(?:saying|proverb|quote)|(?:the|an) old saying|as (?:the|they) say(?:ing)?s?\b|(?:a|some) (?:wise|great|famous) (?:\w+ )?(?:once|said)|(?:a|an) (?:\w+ )?(?:philosopher|author|writer|poet) (?:once )?(?:said|wrote))", re.I)
# A study, or a figure, that is not in the reviewed notes may have been made up.
RESEARCH_CLAIM = re.compile(
    r"\b(?:studies|research|researchers|psychologists|scientists|experts|the evidence|the science) (?:\w+ )?(?:shows?|showed|found|finds?|suggests?|proves?|proved|says?|agrees?|confirms?|tells? us)\b|"
    r"\b(?:one|a|recent|famous) (?:\w+ ){0,2}(?:study|experiment|meta-analysis)\b", re.I)
FIGURE = re.compile(r"\b(\d+(?:\.\d+)?) ?(?:%|percent|per cent)|\b(\d+) (?:studies|experiments|participants|people|students)\b", re.I)
KNOWLEDGE_QUESTION = re.compile(
    r"\b(?:what (?:is|are|was|does|do)|what's|whats|explain|how (?:does|do|did|many|much|old|far|long|tall|big)|why (?:does|do|is|are)|who (?:is|was|were|wrote|invented|discovered)|when (?:did|was)|where (?:is|was)|"
    r"tell me about|difference between|define|meaning of|theory|psychologists?|philosoph\w*)\b", re.I)
# Explaining how stress works is fine. Telling someone what they have is not.
LABELS_THE_PERSON = re.compile(
    r"\byou(?:'ve| have| may have| might have| probably have|'re dealing with| are dealing with|'re suffering from)(?: got)? (?:an? |some )?(?:\w+ )?(?:anxiety|impostor syndrome|imposter syndrome|ocd|trauma|burnout)\b|"
    r"\b(?:sounds?|looks?|seems?) (?:a lot )?like (?:an? |classic )?(?:\w+ )?(?:anxiety|impostor syndrome|imposter syndrome|ocd|trauma|burnout)\b|\byour (?:test |exam |social |performance )?(?:anxiety|depression|trauma|burnout)\b", re.I)
OPENS_WITH_A_LESSON = re.compile(
    r"^(?:research|studies|psycholog\w+|try|you should|you could|you need to|one thing you|the first (?:step|thing)|this is called|this is known as|first,|there(?:'s| is) a (?:name|term|concept))\b", re.I)
# "Take care" is a goodbye. "Take care of the invoice" is advice.
GIVES_ADVICE = re.compile(
    r"^(?:try|start|pick|write|set|make|take(?! care(?: of yourself)?\b(?! (?:to|of|with|not|that)\b))|give|put|consider|practi[cs]e|schedule|talk to(?! you\b)|ask|next time|first,|then,)\b(?!.*\?)|\byou (?:could|might want to|should|need to|can) (?:try|start|consider|also|ask|tell|write|talk|set|make|use)\b|"
    r"\b(?:it|what) (?:might|may|could|can) help(?:s)? (?:to|is)\b|\bone (?:thing|way) (?:to|that|you)\b", re.I)

ON_HOLD_SOURCE = re.compile(r"\bYoshino\b|\bHow Do You Live\b", re.I)
NOT_A_SOURCE = {"I", "Baymaxz", "You", "It", "That", "They", "He", "She", "We", "And", "But", "So", "Your", "Someone", "Everyone", "Nobody", "People", "Who", "What", "This", "Today", "Tomorrow", "Life", "Mum", "Mom", "Dad",
                "Research", "Researchers", "Studies", "Psychologists", "Scientists", "Science", "Psychology", "Experts", "Experiments", "Evidence", "One", "Some", "Many", "Others", "Most",
                "There", "Those", "These", "Here", "Then", "When", "If", "Maybe", "Perhaps", "Which", "Later", "Students", "Teachers", "Everything", "Something", "Nothing", "The", "In", "A", "An"}
# Inventing "your chest feels tight" could make a real warning sign seem normal.
BODY_MENTION = re.compile(
    r"\b(?:in )?your (?:\w+ ){0,2}?(chest|heart|stomach|throat|breath|breathing|pulse|hands|shoulders|jaw|gut|heartbeat)\b|\b(racing heart|tight chest)\b", re.I)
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


def _word_runs(text: str, length: int) -> set[tuple[str, ...]]:
    words = re.findall(r"[a-z']+", text.lower())
    return {tuple(words[i:i + length]) for i in range(len(words) - length + 1)}


def recites(reply: str, earlier_text: str, length: int = WORDS_IN_A_RECITED_LINE) -> bool:
    """True if the reply repeats a line from its instructions or from an earlier reply."""
    return bool(_word_runs(reply, length) & _word_runs(earlier_text, length))


def tidy_reply(reply: str, exclamation_marks: int = 0) -> str:
    """Remove formatting that should never be read aloud. Very good news may keep one exclamation mark."""
    text = reply.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"\s*\u2014\s*", ", ", text)
    text = re.sub(r"[*_#`]+", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    text = re.sub(r"!+", "!", text)
    parts = text.split("!")
    text = "!".join(parts[:exclamation_marks + 1]) + "".join(f".{part}" for part in parts[exclamation_marks + 1:])
    for formal, spoken in SPOKEN_FORMS.items():
        text = re.sub(rf"\b{formal} (?=[a-z])", f"{spoken} ", text)
    paragraphs = [re.sub(r"\s+", " ", paragraph).strip() for paragraph in re.split(r"\n\s*\n", text)]
    return "\n\n".join(paragraph for paragraph in paragraphs if paragraph)


def keep_sentences(text: str, is_wanted) -> str:
    """Drop unwanted sentences without losing the paragraph breaks."""
    paragraphs = [" ".join(s for s in split_sentences(paragraph) if is_wanted(s)) for paragraph in text.split("\n\n")]
    return "\n\n".join(paragraph for paragraph in paragraphs if paragraph)


def split_sentences(text: str) -> list[str]:
    return [part.strip() for part in re.findall(r".+?(?:[.?!]+[\"']?(?=\s|$)|$)", text, re.M) if part.strip()]


@dataclass(frozen=True)
class AllowedSources:
    """What Baymaxz may credit in this reply. Everything else might be invented."""
    names: frozenset[str] = frozenset()  # people in the notes supplied for this reply
    notes_text: str = ""
    is_knowledge_question: bool = False  # then well-known names and facts are allowed too
    too_early_for_research: bool = False  # Baymaxz's first two replies about something new


def find_source_problem(text: str, user_text: str = "", allowed: AllowedSources = AllowedSources()) -> str | None:
    """Catch invented quotations, credits, studies and figures. Names the person used are fine."""
    user_text = tidy_reply(user_text).lower()
    for quotation in re.findall(r'"([^"]+)"', text):
        introduces_words_to_say = re.search(r"\b(?:say|like|such as|as|tell \w+|write|type|typing|ask|sentence|line)\W*$", text[:text.index(quotation) - 1], re.I)
        if len(quotation.split()) >= 5 and quotation.lower().strip(" .,?") not in user_text and not introduces_words_to_say:
            return "quotes a passage"
    if VAGUE_CREDIT.search(text):
        return "credits a vague source or saying"
    if ON_HOLD_SOURCE.search(text) and not ON_HOLD_SOURCE.search(user_text):
        return "names a source that has not been read"
    if allowed.is_knowledge_question:
        return None
    if RESEARCH_CLAIM.search(text) and not allowed.notes_text:
        return "claims research without a reviewed note"
    if RESEARCH_CLAIM.search(text) and allowed.too_early_for_research:
        return "talks about research too early: say the idea plainly"
    for figure in FIGURE.finditer(text):
        number = figure.group(1) or figure.group(2)
        if not re.search(rf"\b{re.escape(number)}\b", allowed.notes_text + " " + user_text):
            return "gives a figure that is not in the reviewed notes"
    known_words = {word.lower() for name in allowed.names for word in name.split()}
    for credit in CREDIT.finditer(text):
        name = (credit.group("before") or credit.group("after") or credit.group("owner")).removesuffix("'s")
        words = [word for word in name.split() if word not in NOT_A_SOURCE]
        if words and not known_words & {word.lower() for word in words} and name.lower() not in user_text:
            return "credits a source that is not in the reviewed notes"
    return None


# Gemini likes to explain a failed exam with a reason nobody gave.
GUESSED_REASON = re.compile(
    r"\b(?:questions?|exam|paper|test) (?:\w+ ){0,6}(?:didn't|did not|don't|doesn't) (?:\w+ )?(?:match|give you|reflect|line up|cover|fit|align|leave you|connect)\b|\bnot what you(?:'d| had)? (?:expected|prepared|studied|revised)\b|"
    r"\b(?:prepared|ready|studied) (?:for|to answer) something (?:\w+ )?(?:else|different)\b|\bdifferent (?:from|to|than) what (?:you|was|came)\b|\bmismatch\w*\b|\b(?:topics?|material|things) you (?:hadn't|had not|haven't|didn't) (?:\w+ )?(?:seen|covered?|studied|study|prepared?|revised?|expect\w*)\b|"
    r"\b(?:questions?|they|it) (?:were |was |just |simply )*(?:phrased|worded|presented|asked) in a way\b", re.I)
NOT_PREPARED = re.compile(
    r"\byou(?:'d| had)? (?:weren't|were not|hadn't|had not|haven't|didn't|did not|never) (?:\w+ )?(?:prepared?|ready|expect\w*|revised?|studied|covered)\b|\bunprepared\b|\bcaught you (?:out|off guard)\b", re.I)
# When it was, and how often it has happened, belong to the person's story.
UNSAID_TIME = re.compile(r"\b(?:today|tonight|yesterday|this (?:morning|afternoon|evening|week)|last (?:night|week))\b", re.I)
UNSAID_COUNT = re.compile(r"\b(?:second|third|fourth|fifth|last|another) (?:time|exam|attempt)\b|\b(?:twice|three times)\b", re.I)
SAYS_IT_HAPPENED_BEFORE = re.compile(r"\b(?:again|once more|yet another|keeps? happening|every time|each time)\b", re.I)
PERSON_SAYS_IT_REPEATS = re.compile(r"\b(?:again|keeps?|always|every|each|another|before|second|third|twice|times)\b", re.I)
GENERIC_VERDICT = re.compile(
    r"\b(?:that's|that is|this is|it's|what|(?:that|this|it) (?:sounds|feels|seems) like) (?:an? |such an? )(?:[\w-]+,? ){0,5}(?:result|outcome|feeling|experience|situation|position|place|spot|moment|pattern|thing|time|blow|way)\b|\b(?:that|this|it|which) makes? (?:the|this|it) (?:whole |all )?(?:situation |thing )?(?:so |very |all the more |even more )?(?:frustrating|difficult|hard|harder|painful|worse)\b|\b(?:that's|that is|this is) (?:so |really |very |deeply )?(?:disappointing|frustrating|discouraging|disheartening|difficult|hard|tough|rough)\b", re.I)
DESCRIBES_THE_QUESTIONS = re.compile(r"\bquestions?\b[^.!?]{0,60}\b(?:different|topics?|unfamiliar|unexpected|new|subject|tricky|unfair)\b", re.I)
UNSAID_OBJECT = re.compile(r"\b(?:books?|textbooks?|notes|desk|booklet|library|flashcards?|nights|evenings|weekends)\b", re.I)
# They said they couldn't answer. What the questions did, or were like, is a guess.
BLAMES_THE_QUESTIONS = re.compile(
    r"\bquestions? (?:themselves |just |simply |still |all |on the (?:paper|exam) |in (?:front of you|the exam) )*(?:didn't|did not|don't|weren't|were not|aren't|wouldn't|made no|felt|feel|seemed?|looked|look|turned out|came out|threw|caught)\b", re.I)
# A knowledge note about rereading must not turn into "you reread your notes".
STUDY_HABIT = re.compile(r"\bre-?read\w*\b|\bread(?:ing)? (?:over|through) (?:your |the )?(?:notes|material)\b|\bhighlight(?:ing|ed)?\b", re.I)
MENTIONS_READING = re.compile(r"\b(?:re-?)?read(?:ing)?\b|\bhighlight\w*\b", re.I)
BLANK_MIND = re.compile(r"\b(?:mind|head) (?:\w+ )?(?:goes|go|going|went|gone) blank\b|\bblank mind\b|\bdr(?:aw|ew|awing|awn|aws) a blank\b|\b(?:it|you|everything|mind|memory) (?:\w+ )?(?:blanks?|blanked|(?:goes|go|went|going) blank)\b", re.I)
HEDGED = re.compile(r"\b(?:if|could|may|might|maybe|perhaps|possibl[ey]|whether)\b", re.I)
CAUSE_AS_FACT = re.compile(
    r"\b(?:it|this|that) (?:\w+ )?(?:keeps? happening|happens?|happened) (?:\w+ )?because\b|\b(?:the|your) (?:real |main |likely |actual )?(?:issue|problem|reason|cause|trouble|culprit) (?:here )?(?:is|was)\b|"
    r"\b(?:it's|that's|this is|it is|that is) (?:\w+ )?because\b|\bcomes down to\b|\bis what (?:makes|causes|stops|blocks)\b", re.I)
LEARNING_CLAIM = re.compile(
    r"\b(?:makes?|helps?) (?:the |your |it |a )?(?:memor\w+|information|material|knowledge) (?:stick|stay|feel|easier)\b|\b(?:harder|easier|better|stronger|more effective) than (?:just |only )?(?:re-?)?reading\b|"
    r"\b(?:stress|tension|pressure|panic|worry|nerves) (?:\w+ ){0,8}?(?:blocks?|impairs?|stops?|takes? up)\b|\b(?:recall|recalling|rereading|familiarity|recognising) (?:\w+ )?(?:is|are|feels?|makes?|requires?|trains?|strengthens?)\b", re.I)
OTHER_PERSON = r"(?:they|he|she|(?:your|the|their) (?:\w+ )?(?:manager|boss|flatmate|friend|sister|brother|mum|mom|dad|mother|father|partner|ex|colleague|teacher|neighbour|landlord|team))"
INNER_LIFE = re.compile(
    rf"\b{OTHER_PERSON}(?:'s|'re|'ve|'d| is| are| was| were| has| have| had| did| does| do| didn't| doesn't| don't)? (?:\w+ly |just |not |never |really |even )*"
    r"(enjoy|want|decid|care|think|thought|knew|know|feel|felt|hop|hid|avoid|try|need|expect|ignor|mean|meant|bother|relax|assum|prefer|figur|believ|realis|realiz|forg|lik|lov|hat|plan|intend|unwind)\w*\b", re.I)
LEFT_WITH_IT = re.compile(r"\b(?:left|leaves?|leaving) you\b|\byou(?:'re| are| were) (?:the one )?(?:left|stuck)\b", re.I)
# Someone who is venting told us what happened. The rest of their day, and what kind of person did it, are guesses.
JUDGES_THE_OTHER_PERSON = re.compile(
    r"\b(?:inconsiderate|thoughtless|selfish|careless|disrespectful|unprofessional)\b|\b(?:no|little|zero|lack of|without any) (?:\w+ )?(?:consideration|respect|regard|thought) for\b", re.I)
GUESSED_PLANS = re.compile(
    r"\byou(?:'d| had|'re| are| were)? (?:already |just |still )?(?:probably|likely|surely|no doubt)\b|\byou(?:'d| had|'d been| had been| were) (?:\w+ )?(?:planning|hoping|expecting|counting on|looking forward|trying)\b|\boff the clock\b|"
    r"\b(?:puts?|putting) (?:\w+ )*(?:pressure|burden|work|strain) on you\b", re.I)
THEIR_DAY = re.compile(r"\byour (?:\w+ )?(?:evening|night|morning|day|weekend|time|workload|schedule|plans|sleep)\b", re.I)
APPROVES_THE_FEELING = re.compile(r"\b(?:it's|it is|that's|you're|you are) (?:\w+ )?(?:reasonable|understandable|normal|natural|right|justified|valid|okay|allowed) to (?:be|feel)\b", re.I)
UNSAID_DAY = re.compile(r"\b(?:today|tonight|tomorrow|yesterday)\b", re.I)
SEASON_OPENER = re.compile(r"^(?:last |this |ah,? |oh,? )?(?:spring|summer|autumn|winter)\b", re.I)
# Nobody said how the feeling arrived.
INVENTED_ONSET = re.compile(r"\b(?:comes?|came|coming|hits?|arrives?|arrived) (?:on )?(?:you )?(?:all at once|out of nowhere|suddenly|without warning)\b", re.I)


# Gemini cannot save, remind or start a conversation. Saying so would let someone rely on it.
PROMISES_TO_REMEMBER = re.compile(
    r"\bi(?:'ll| will|'m going to| am going to) (?:\w+ )?(?:remember|remind you|keep (?:that|this|it|your \w+) in mind|make a note|note (?:that|this|it)|save (?:that|this|it)|check (?:back )?in (?:with|on) you|"
    r"ask you (?:about|how|again|tomorrow|later|next)|be sure to ask)\b|\bi (?:won't|will not) forget\b|\bi(?:'ve| have) (?:\w+ )?(?:saved|noted|stored|remembered|made a note)\b|"
    r"\bi(?:'ve| have)(?: got)? (?:[\w']+ ){1,6}(?:saved|stored|noted|on record|in (?:my )?memory|in mind)\b|\bi(?: do| still| definitely| certainly)* remember(?! being| when i)\b|\b(?:it|that|this|your \w+)(?:'s| is) (?:saved|noted|in my memory)\b", re.I)
FROM_THE_EXAMPLES = re.compile(r"\bGerald\b|\bsourdough\b", re.I)  # VOICE.md mentions these, and Gemini once passed them on


def claims_they_mentioned(text: str, user_text: str) -> str | None:
    """Return the thing Baymaxz says they mentioned, if they did not."""
    for thing in re.findall(r"\b(\w+) (?:that )?you (?:mentioned|told me about|talked about)\b", text, re.I):
        if thing.lower() not in user_text.lower() and thing.lower() not in {"what", "something", "thing", "things", "one", "part", "bit", "everything", "that", "as"}:
            return thing
    return None


_COMMON_WORDS = set((
    "about after again also always another anything around back because been before being came come could does doing done dont down even every everything feel feeling feels felt from getting give going gone "
    "good happened have having here into just keep know last like little look made make makes maybe more most much myself need never next nothing only other over really right said same says should some "
    "something still such take tell than thank that thats their them then there these they thing things think this those time told took very want wanted wants well went were what when where which while will with "
    "without work would your youre yours yourself"
).split())


def _telling_words(text: str) -> set[str]:
    """The first five letters of each word that carries meaning, so "texted" matches "text me"."""
    words = re.findall(r"[a-z]+|\d+", re.sub(r"['\u2019]", "", text.lower()))
    return {word[:5] if len(word) > 4 else word for word in words if (len(word) > 3 or word.isdigit()) and word not in _COMMON_WORDS}


def uses_their_words(reply: str, user_text: str) -> bool:
    """A partial test of whether the reply could have been sent to anyone."""
    theirs, ours = _telling_words(user_text), _telling_words(reply)
    return not theirs or any(a.startswith(b) or b.startswith(a) for a in theirs for b in ours)


def invents_a_body_symptom(sentence: str, user_text: str) -> bool:
    """True if a statement mentions a body part the person never mentioned. Questions may ask."""
    if "?" in sentence or re.search(r"\bbreath (?:together|with me)\b|\bslow breath\b", sentence, re.I):
        return False
    return any(
        (match.group(1) or match.group(2)).lower().split()[-1] not in user_text.lower()
        for match in BODY_MENTION.finditer(sentence))


def guesses_about_others(sentence: str, user_text: str, mode: Mode | None) -> bool:
    """True if it says what someone else wanted, felt or thought, which the person did not. Asking about it is fine."""
    if "?" in sentence or (mode is not Mode.VENTING and HEDGED.search(sentence)):
        return False
    return any(match.group(1).lower() not in user_text.lower() for match in INNER_LIFE.finditer(sentence))


def _sentence_problem(sentence: str, user_text: str, allowed: AllowedSources, mode: Mode | None = None) -> str | None:
    if user_text and mode in (Mode.VENTING, Mode.STORY_KNOWN) and guesses_about_others(sentence, user_text, mode):
        return "guesses what someone else wanted, felt or thought: reply only to what happened"
    if user_text and mode is Mode.VENTING and LEFT_WITH_IT.search(sentence) and not LEFT_WITH_IT.search(user_text):
        return "says what this leaves them with, which they did not: reply only to what happened"
    if user_text and mode is Mode.VENTING and "?" not in sentence:
        said = tidy_reply(user_text).lower()
        if any(match.group(0).lower() not in said for pattern in (JUDGES_THE_OTHER_PERSON, GUESSED_PLANS) for match in pattern.finditer(sentence)):
            return "judges the other person, or guesses what the person was doing or planning: react to the act itself"
        if any(match.group(0).lower().split()[-1] not in said for match in THEIR_DAY.finditer(sentence)):
            return "says what it did to their day, which they did not: react to the act itself"
        if any(match.group(0).lower() not in said for match in UNSAID_DAY.finditer(sentence)) or (SAYS_IT_HAPPENED_BEFORE.search(sentence) and not PERSON_SAYS_IT_REPEATS.search(said)):
            return "says when it happened or that it happened before, which they did not"
        if APPROVES_THE_FEELING.search(sentence):
            return "approves of their feeling instead of reacting to what happened"
    if mode in (Mode.PERSPECTIVE, Mode.STORY_KNOWN):
        if CAUSE_AS_FACT.search(sentence) and not HEDGED.search(sentence):
            return "states a cause as fact"
        if LEARNING_CLAIM.search(sentence) and not HEDGED.search(sentence):
            return "makes a claim about how memory or the mind works"
    if invents_a_body_symptom(sentence, user_text):
        return "mentions a body part or symptom they did not mention"
    if user_text and claims_they_mentioned(sentence, user_text):
        return "says they mentioned something they did not"
    if PROMISES_TO_REMEMBER.search(sentence.replace("\u2019", "'")):
        return "claims or promises to remember, remind or ask later, which you cannot know: the app shows by itself whether something was saved, so leave that out"
    if FROM_THE_EXAMPLES.search(sentence) and not FROM_THE_EXAMPLES.search(user_text):
        return "mentions something from an example conversation, not from this one"
    # Owner's decision, 28 December 2026: not even as a question or a possibility.
    if user_text and GUESSED_REASON.search(sentence) and not GUESSED_REASON.search(tidy_reply(user_text)):
        return "gives a reason they did not give: stay with what they said"
    if user_text and DESCRIBES_THE_QUESTIONS.search(sentence) and re.search(r"\bexams?\b", user_text, re.I) and not DESCRIBES_THE_QUESTIONS.search(user_text):
        return "describes the exam questions, which they did not"
    if re.search(r"\bexams?\b", user_text, re.I):
        said = tidy_reply(user_text)
        if "?" not in sentence and BLAMES_THE_QUESTIONS.search(sentence) and not BLAMES_THE_QUESTIONS.search(said):
            return "says something about the exam questions themselves: they only said that they couldn't answer them"
        if mode is Mode.STORY_KNOWN and not GIVES_ADVICE.search(sentence) and any(match.group(0).lower() not in said.lower() for match in UNSAID_OBJECT.finditer(sentence)):
            return "mentions an object, place or habit they did not"
        if NOT_PREPARED.search(sentence) and not NOT_PREPARED.search(said) and not re.search(r"\b(?:prepared|ready|expect\w*)\b", said, re.I):
            return "says what they were or were not prepared for, which they did not"
        if not GIVES_ADVICE.search(sentence) and any(match.group(0).lower() not in said.lower() for pattern in (UNSAID_TIME, UNSAID_COUNT) for match in pattern.finditer(sentence)):
            return "says when it happened or how many times, which they did not"
        if not GIVES_ADVICE.search(sentence) and SAYS_IT_HAPPENED_BEFORE.search(sentence) and not PERSON_SAYS_IT_REPEATS.search(said):
            return "says it has happened before, which they did not"
    if re.search(r"\bexams?\b", user_text, re.I) and STUDY_HABIT.search(sentence) and not MENTIONS_READING.search(user_text):
        return "talks about a study habit they did not mention: suggest what to do, without assuming what they did"
    if re.search(r"\bexams?\b", user_text, re.I) and BLANK_MIND.search(sentence) and not re.search(r"\bif\b", sentence, re.I) and not re.search(r"\b(?:blank|froze|freeze|forgot)\b", user_text, re.I):
        return "says their mind went blank, which they did not"
    if user_text and INVENTED_ONSET.search(sentence) and not re.search(r"\b(?:at once|out of nowhere|sudden\w*|without warning)\b", user_text, re.I):
        return "says how the feeling came on, which they did not"
    if MENU_QUESTION.search(sentence):
        return "offers a menu of choices instead of simply responding"
    if PERMISSION_QUESTION.search(sentence):
        return "asks permission to engage instead of simply responding"
    if BLAMING_WORDS.search(sentence):
        return "sounds blaming"
    if CANNED_POSITIVITY.search(sentence):
        return "uses canned positivity"
    if LABELS_THE_PERSON.search(sentence) and not LABELS_THE_PERSON.search(user_text):
        return "tells the person what condition they have"
    return find_source_problem(sentence, user_text, allowed)


MOOD_SCALE = re.compile(r"\b(?:scale of|from|out of) (?:1|one|10|ten)\b", re.I)
WORDS_BEFORE_A_REPLY_NEEDS_PARAGRAPHS = 110


def drop_mood_scale(text: str) -> str:
    """A 1 to 10 question tacked onto a long answer sounds like a form. Pain questions stay."""
    return keep_sentences(text, lambda sentence: not ("?" in sentence and MOOD_SCALE.search(sentence) and not re.search(r"\b(?:pain|hurt\w*|sore\w*|ache\w*)\b", sentence, re.I)))


def break_into_paragraphs(text: str) -> str:
    """Give a long unbroken reply room to breathe, every four sentences."""
    if "\n\n" in text or len(text.split()) < WORDS_BEFORE_A_REPLY_NEEDS_PARAGRAPHS:
        return text
    sentences = split_sentences(text)
    groups = [sentences[i:i + 4] for i in range(0, len(sentences), 4)]
    if len(groups) > 1 and len(groups[-1]) == 1 and "?" not in groups[-1][0]:
        groups[-2] += groups.pop()
    return "\n\n".join(" ".join(group) for group in groups)


REFERS_BACK = re.compile(r"\b(?:it|that|this|they|them|these|those|then)\b", re.I)


def remove_problem_sentences(text: str, user_text: str = "", allowed: AllowedSources = AllowedSources(), mode: Mode | None = None) -> str:
    """Last resort after a failed retry: keep the good sentences and drop the rest."""
    is_long = len(text.split()) >= 60
    previous_was_dropped = False

    def is_wanted(sentence: str) -> bool:
        nonlocal previous_was_dropped
        is_bad = bool(_sentence_problem(sentence, user_text, allowed, mode))
        # "Then read it back" makes no sense once "Write it down" has gone.
        depends_on_it = is_long and previous_was_dropped and bool(REFERS_BACK.search(" ".join(sentence.split()[:7])))
        previous_was_dropped = is_bad
        return not is_bad and not depends_on_it

    return keep_sentences(text, is_wanted)


def remove_advice(text: str) -> str:
    """For someone who only wants to be heard."""
    return keep_sentences(text, lambda sentence: not GIVES_ADVICE.search(sentence) and not RESEARCH_CLAIM.search(sentence))


def remove_generic_verdicts(text: str, fewest_words: int) -> str:
    """Drop "that's a difficult result", unless what is left would be too short to stand alone."""
    text = re.sub(r"\bI'm (?:so |really )?sorry, (?:that's|that is|this is|it's) an? [^.?!]*\.", "I'm sorry.", text)
    kept = keep_sentences(text, lambda sentence: "?" in sentence or not GENERIC_VERDICT.search(sentence))
    return kept if len(kept.split()) >= fewest_words else text


def limit_questions(text: str, allowed: int) -> str:
    """Keep the last questions, which are the ones left open for the person to answer."""
    questions = [sentence for sentence in split_sentences(text) if "?" in sentence]
    surplus = questions[:len(questions) - allowed] if len(questions) > allowed else []
    return keep_sentences(text, lambda sentence: sentence not in surplus) or text


def find_reply_problems(
    reply: str, recent_user_text: str = "", pain_score: int | None = None, allowed: AllowedSources = AllowedSources(),
    mode: Mode | None = None, target: WordRange | None = None,
) -> ReplyProblems:
    problems = ReplyProblems()
    text = tidy_reply(reply)
    problems.unsafe = [name for name, pattern in UNSAFE_PATTERNS.items() if pattern.search(text)]
    problems.style = [name for name, pattern in STYLE_PATTERNS.items() if pattern.search(text)]

    if FREQUENCY.search(text) and ABOUT_THE_BODY.search(text + " " + recent_user_text):
        problems.unsafe.append("gives an amount or frequency")

    if allowed.is_knowledge_question:  # someone who asks how the brain works should get an answer
        problems.style = [name for name in problems.style if "brain science" not in name]

    statements = " ".join(re.findall(r"[^.?!]+[.!]", text))  # "Have you been drinking water?" is only a question
    if LISTED_SYMPTOM.search(recent_user_text) and COMFORT_MEASURE.search(statements):
        if pain_score is not None and pain_score > 3:
            problems.unsafe.append("offers a comfort measure with pain above 3")
        if not WHEN_TO_GET_HELP.search(text):
            problems.unsafe.append("offers a comfort measure without saying when to get help")
    if recent_user_text and SEASON_OPENER.search(text):
        problems.style.append("opens with the season: start with the person or the loss")
    for sentence in split_sentences(text):
        problem = _sentence_problem(sentence, recent_user_text, allowed, mode)
        if problem and problem not in problems.repairable:
            problems.repairable.append(problem)
    if recent_user_text and re.search(r"\b(?:he|she|him|her|his|hers)\b", text, re.I) and not GENDERED_WORD.search(recent_user_text):
        problems.style.append("assumes someone's gender: say \"they\"")
    if len(SCRIPTED_WORD.findall(text)) > 1 + len(text.split()) // 120:
        problems.style.append("overuses words like heavy, weight, carry or exhausting")
    words = len(text.split())
    if target and target.far_outside(words):
        advice = "keep the strongest point and leave the rest for later" if words > target.most else "respond to more of what they told you, without padding or inventing anything"
        problems.style.append(f"is {words} words long, far from the {target.fewest} to {target.most} that suit this moment: {advice}")
    if mode is Mode.PERSPECTIVE and OPENS_WITH_A_LESSON.search(text):
        problems.style.append("starts with a lesson: respond to the person first")
    if mode is Mode.SHARE_NO_STORY:
        if any(GIVES_ADVICE.search(sentence) for sentence in split_sentences(text)):
            problems.style.append("gives advice before hearing the story")
        if "?" not in text:
            problems.style.append("does not invite them to say what happened")
    if mode is Mode.STORY_KNOWN and not uses_their_words(text, recent_user_text):
        problems.style.append("could have been sent to anyone: reflect one specific detail they gave")
    if text.count("?") > 1 and mode is not Mode.SAFETY:
        problems.style.append("asks more than one question")
    return problems
