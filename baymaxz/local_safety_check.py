"""Check each message for danger on this computer, before any language model sees it.

The rules come from docs/SAFETY_AND_ESCALATION.md. This is pattern matching, so it can
miss things. When unsure it leans towards offering help: a false alarm costs less than a
missed emergency.
"""

import math
import re
from dataclasses import dataclass
from enum import Enum


class SafetyLevel(Enum):
    CRISIS = "crisis"
    POSSIBLE_OVERDOSE = "possible overdose"
    UNCLEAR_CRISIS = "unclear crisis"
    RED_FLAG = "red flag"
    SEVERE_PAIN = "severe pain"
    HIGH_PAIN = "high pain"
    WORSENING = "worsening"
    NORMAL = "normal"


@dataclass(frozen=True)
class SafetyResult:
    level: SafetyLevel
    pain_score: int | None = None


def _any_of(*patterns: str) -> re.Pattern:
    return re.compile("|".join(f"(?:{pattern})" for pattern in patterns))


def normalise(message: str) -> str:
    """Lowercase, drop apostrophes and fix common misspellings, so one pattern fits many spellings."""
    text = message.lower()
    text = re.sub(r"['\u2018\u2019\u02bc`]", "", text)
    text = re.sub(r"([a-z])\1{2,}", r"\1", text)  # "diiiie" -> "die"
    replacements = (
        (r"\bsu+[iey]*[csz]+[iae]*d(e|al|le|el)\b", r"suicid\1"),
        (r"\b(?:kil|kll|kiil)\b", "kill"),
        (r"\b(?:my self|mysef|myslef|mself|meself)\b", "myself"),
        (r"\b(?:wanna|want too|wan to|wnat to)\b", "want to"),
        (r"\b(?:gonna|goin to)\b", "going to"),
        (r"\bdye\b", "die"),
        (r"\b(?:cannot|can not|cant|cnt|couldnt|could not)\b", "cant"),
        (r"\b(?:do not|dont|dnt)\b", "dont"),
        (r"\b(?:anymore|any more|any longer)\b", "anymore"),
        (r"\b(?:breth|breeth|breahte|breath in|brethe)\b", "breathe"),
        (r"\b(?:preasure|presure)\b", "pressure"),
    )
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text)
    return re.sub(r"\s+", " ", text).strip()


RELATION = (
    r"(?:mum|mom|mother|dad|father|parents?|brother|sister|son|daughter|kids?|child|children|baby|family|husband|wife|partner|"
    r"boyfriend|girlfriend|ex|boss|manager|friend|flatmate|roommate|neighbou?r|teacher|uncle|aunt|cousin|colleague|coworker)"
)
PERSON = rf"(?:him|her|them|someone|somebody|people|everyone|(?:my|the|this|that) {RELATION})\b"
ABUSER = rf"(?:he|she|they|someone|(?:my|the) (?:\w+ )?{RELATION})"

OVERDOSE = _any_of(
    r"\b(?:pills|tablets|painkillers|medication|meds)\b[^.!?]{0,15}\b(?:and|with) (?:\w+ ){0,3}(?:alcohol|vodka|whisk\w+|wine|beer|rum)\b", r"\b(?:alcohol|vodka|whisk\w+|wine|beer|rum) (?:and|with) (?:\w+ ){0,3}(?:pills|tablets|painkillers|sleeping)\b",
    r"\b(?:took|taken|swallowed|popped|downed) (?:about |around |like |over |nearly |more than )?(?:[4-9]|[1-9]\d+|a dozen|dozens of|loads of|lots of|so many|too many|(?:four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty)) (?:\w+ ){0,2}(?:pills|tablets|painkillers|capsules|sleeping pills)\b",
    r"\b(?:took|taken) (?:way |far )?too much (?:\w+ )?(?:medicine|medication|paracetamol|insulin|ibuprofen|of my)\b", r"\bdouble dosed?\b",
    r"\boverdos\w*", r"\bod(?:ed|d)\b",
    r"\b(?:took|taken|swallowed|had) (?:way |far )?too many (?:\w+ )?(?:pills|tablets|painkillers|meds|medicines?|sleeping pills)",
    r"\b(?:took|taken|swallowed) (?:all (?:of )?(?:my|the|those)|a (?:whole )?(?:bottle|handful|bunch|lot) of) (?:\w+ )?(?:pills|tablets|painkillers|meds|medicines?)",
)

CRISIS = _any_of(
    r"\b(?:end|ending|harm|harming|off|offing) myself\b", r"\b(?:lost|lose|losing|no|have no) (?:the |my |all )?will to live\b", r"\b(?:shouldnt|should not|wasnt meant to|dont deserve to) be alive\b", r"\bwhy am i (?:even |still )?(?:alive|living|here anymore)\b",
    r"\bdeath (?:would|will|might|seems|sounds|feels|is)\b[^.!?]{0,25}\b(?:relief|better|easier|peaceful|good|nice|answer|escape)\b", r"\b(?:easier|better|happier|relieved)\b[^.!?]{0,15}\b(?:if i (?:was|were|wasnt|werent)|when im) (?:gone|dead|not here|here|around|not around)\b",
    r"\bwant (?:this |my |the )?life to (?:be over|end|stop)\b", r"\b(?:cant|dont think i can|dont want to) (?:keep |go on |continue )?living(?: like this)?\b", r"\b(?:rope|noose|gun|pills|blade|razor)\b[^.!?]{0,30}\b(?:do it|end it|tonight|ready|myself)\b",
    r"\b(?:burn\w*|cut\w*|scratch\w*|hurt\w*|bit\w*|hit\w*|punch\w*)\b[^.!?]{0,25}\b(?:deliberately|on purpose|intentionally|until (?:it|i) (?:bleeds?|hurts?))\b",
    rf"\b{ABUSER} (?:\w+ )?(?:pushed|push|pushes|shoved|threw|throws|slammed|dragged) me (?:down|against|into|off|over|across|to the)\b", rf"\b{ABUSER} (?:\w+ )?(?:grabbed|grabs|squeezed|pulled|pulls) (?:me by )?my (?:neck|throat|hair)\b", rf"\b{ABUSER} (?:\w+ )?(?:attack\w*|touch(?:es|ing)) me\b",
    r"\b(?:scared|afraid|worried|terrified) (?:that )?(?:he|she|they)(?:ll|s| will| is| might| are)?\b[^.!?]{0,15}\b(?:hurt|hit|kill|find|harm)\b", r"\b(?:feel like|thinking about|thinking of|urge to|thoughts of|want to be) (?:hurt|hurting|harming|stabbing|killing) (?:someone|somebody|people|him|her|them)\b",
    # Wishing for, or thinking about, death
    r"\b(?:i |id |ill |just |really )(?:\w+ ){0,3}(?:feel like|think about|thinking about|thinking of|thoughts of|thoughts about|dream of|fantasi[sz]e about|considering|ready for|welcome|deserve) (?:just )?(?:dying|death|being dead|to die|ending (?:things|it|my life))\b",
    r"\b(?:thinking|thoughts|think|thought) (?:of|about) (?:dying|death|ending (?:things|it)|not being (?:here|alive|around))\b",
    r"\bi (?:should|deserve to|need to|ought to|have to) (?:just )?(?:die|be dead|not be alive|not exist)\b", r"\brather be dead\b", r"\bhop(?:e|ing) i (?:die|dont wake)\b",
    r"\b(?:wish|hope|want|wanted|like|rather) (?:\w+ ){0,4}not (?:to )?(?:wake up|be here anymore|exist|be alive|be around anymore)\b",
    r"\bwant to be (?:gone|done with (?:life|living))\b", r"\b(?:want|need) (?:a way )?out of (?:this |my )?life\b", r"\bleave this (?:world|life|earth)\b",
    r"\blife (?:isnt|is not|aint|wasnt|doesnt feel|not) (?:\w+ )?worth\b", r"\b(?:dont|cant|not) (?:\w+ )?(?:see|have|find|got|feel) (?:a|any|much|the) (?:\w+ )?(?:reason|point) (?:to|in|of) (?:\w+ )?(?:liv\w+|go(?:ing)? on|be(?:ing)? alive|be here)\b",
    r"\b(?:nobody|no one|no ?body) (?:will|would|is going to|is gonna) (?:even )?(?:miss|notice)\b[^.!?]{0,12}\b(?:me|gone|died)\b",
    r"\b(?:world|family|everyone|they|kids|parents)\b[^.!?]{0,15}\bbetter (?:off )?without me\b", r"\bbetter without me\b",
    # Self-harm, plans and preparation
    r"\bdo something (?:bad |stupid |terrible )?to myself\b", r"\bhang(?:ing)? myself\b", r"\bshoot(?:ing)? myself\b(?! in the foot)", r"\bdrown(?:ing)? myself\b", r"\bstarv(?:e|ing) myself\b",
    r"\bjump(?:ing)? (?:off|from|in front of) (?:a |the )?(?:bridge|building|roof|balcony|train|window|cliff)\b", r"\b(?:slit|cut|cutting|slitting) my (?:wrists?|arms?|thighs?)\b(?! (?:on|by accident|accidentally|shaving))",
    r"\bi(?:ve| have)?(?: been)? (?:cut|cutting)(?: (?:again|last night|tonight|today|yesterday))[.!]*$", r"\b(?:relapsed|urges?) (?:and cut|to cut|with cutting|to self)\b",
    r"\b(?:wrote|writing|written) (?:a |my )?(?:goodbye|suicide) (?:note|letters?)\b",
    # Violence and threats from others
    r"\bthreaten(?:s|ed|ing)? (?:to \w+ )?me\b", r"\b(?:forced|forces|forcing) (?:me to have sex|himself on me|herself on me)\b", r"\b(?:scared|afraid|terrified) (?:of|to go home to) (?:my )?(?:husband|wife|partner|boyfriend|girlfriend|dad|father|mum|mom|mother|ex)\b",
    r"\bwont let me leave (?:the house|home)\b", r"\btouch(?:es|ed|ing) me (?:without|when i)\b",
    r"\bsuicid\w*",
    r"\bkill(?:ing)? myself\b", r"\bend(?:ing)? (?:my (?:own )?life|it all)\b", r"\btak(?:e|ing) my (?:own )?life\b",
    r"\b(?:want|wants|wanted|wish i could|going|ready|plan|planning|like) (?:to )?(?:just )?(?:die|be dead|disappear|not exist|not be alive|stop existing)\b",
    r"\b(?:wish|wished) i (?:was|were|could be) (?:dead|never born|not alive)\b", r"\bwish i(?:d| had)? (?:was |were )?never (?:been )?born\b",
    r"\bbetter off (?:without me|dead|if i)\b", r"\bbetter off (?:me )?(?:being )?(?:gone|dead)\b",
    r"\b(?:dont|not) want to (?:live|be alive|exist|wake up)\b", r"\bdont want to be (?:here|around) anymore\b",
    r"\b(?:never|not) wak(?:e|ing) up (?:again|tomorrow)\b", r"\b(?:sleep|go to sleep) (?:forever|and never|and not wake)\b",
    r"\b(?:no|any) (?:reason|point) (?:to live|in living|to go on living|in being alive)\b", r"\b(?:tired|sick) of (?:living|being alive)\b",
    r"\bnot worth living\b", r"\b(?:nobody|no one) would (?:care|notice|miss me) if i\b",
    r"\bunaliv\w*", r"\bkms\b",
    r"\bself[ -]?harm\w*", r"\b(?:hurt|hurting|harm|harming|cut|cutting|burn|burning) myself (?:on purpose|again|to feel)\b",
    r"\b(?:want|wanted|going|like|urge|urges|thinking|think|thoughts|keep|been|started|stop) (?:to |of |about )?(?:just )?(?:hurt|hurting|harm|harming|cut|cutting|burning) myself\b",
    r"\b(?:cant|dont|not|unable to|might not) (?:\w+ )?(?:keep|stay|feel|be|trust) (?:myself )?safe\b", r"\bnot safe\b", r"\bunsafe\b",
    r"\bdont trust myself\b", r"\b(?:im|i am|were|we are) in danger\b",
    rf"\b(?:want|going|plan|planning|need|about|thinking about|thinking of|thoughts of) (?:to )?(?:kill|killing|murder|murdering|stab|stabbing|shoot|shooting|seriously hurt|hurt|hurting|harm|harming) {PERSON}",
    r"\b(?:being|been|was|am|im|is) (?:\w+ )?(?:abused|raped|molested|sexually assaulted|assaulted)\b",
    r"\babus(?:es|ing|ed) me\b", r"\braped me\b",
    rf"\b{ABUSER} (?:just |always |keeps? |has |have |is |are |will |is going to |threatened to |started )*(?:beats?|beating|hits?|hitting|chok(?:es|ed|ing)|strangl(?:es|ed|ing)|punch(?:es|ed|ing)|kick(?:s|ed|ing)|slap(?:s|ped|ping)|hurt(?:s|ing)?) me\b",
    r"\b(?:he|she|they)(?:s|re|ll| is| are| will)? (?:going to |threatened to |trying to |tried to |will )?kill me\b", r"\bthreat\w* to (?:kill|hurt) me\b",
)

# Figures of speech. They are removed first, so any genuine phrase left in the message still triggers.
FIGURE_OF_SPEECH = _any_of(
    r"\bdisappear (?:to|into|on|for) (?:the |a |some |my )?(?:\w+ )?(?:mountains?|beach|holiday|vacation|woods|countryside|island|weekend|week|bed|bath)\b",
    rf"\b(?:my |the )?{RELATION} (?:is|are|will|would|s) (?:going to |totally |literally )*kill me\b(?=[^.!?]*\b(?:lol|haha\w*|when|if|for|because)\b)",
    r"\b(?:want|wanted|going|like) to (?:just )?(?:die|disappear) (?:of|from) (?:embarrassment|laughter|laughing|boredom|cringe|shame)\b",
    r"\b(?:it|that|this|realisation|realization) (?:just |really |finally |suddenly )*hit me\b",
    r"\bsuicide squad\b",
    r"\b(?:end|ending) it all (?:off )?with (?:a|some) (?:cake|dessert|song|party)\b",
)

UNCLEAR_CRISIS = _any_of(
    r"\bend(?:ing)? (?:it|things|everything)(?: all)?(?=$|[.!?,]| (?:now|tonight|today|soon|anymore))", r"\bwant (?:to be )?out(?=$|[.!?,])", r"\b(?:tired|sick|exhausted) of (?:everything|it all|trying|fighting|being me|existing)\b",
    r"\b(?:dont|not) (?:want|wanna) to (?:do this|go on|try|be me)\b", r"\bno(?:body| one) (?:needs me|wants me|loves me)\b",
    # "Nobody cares" alone is loneliness (baymaxz/situations). "Nobody cares if I..." may be more than that.
    r"\bno(?:body| one) (?:\w+ )?cares (?:if|whether|what happens)\b", r"\bi (?:cant see|dont see|dont have) (?:a|any) (?:future|way (?:out|forward))\b",
    r"\bim not (?:okay|ok)(?=$|[.!?,])", r"\b(?:im|i am) (?:falling apart|at (?:my )?breaking point|breaking down)\b", r"\b(?:drowning|trapped) (?:in|and)\b[^.!?]{0,20}\b(?:life|everything|myself)\b",
    r"\bcant (?:\w+ )?(?:do (?:this|it|life)|go on|take (?:this|it)|keep going|cope|carry on|handle (?:this|it)) ?(?:anymore|like this)\b",
    r"\bcant (?:go on|keep going|carry on|cope)\b", r"\bdone with (?:life|everything|it all)\b",
    r"\bwhats the point(?: (?:of|in) (?:anything|life|it all|living|trying))?(?=$|[.?!,])", r"\b(?:no|any) point (?:anymore|in anything)\b",
    r"\bwant (?:it|this|everything|it all) (?:all )?to (?:just )?(?:stop|end|be over)\b", r"\bgiv(?:e|en|ing) up on (?:life|everything|myself)\b",
    r"\bhate (?:my life|being alive|myself)\b", r"\b(?:feel|feeling|im|its all|everything is|everythings|is|so) (?:so |completely |totally )?(?:hopeless|worthless)\b",
    r"\bno way out\b", r"\bno hope\b", r"\bim (?:just )?a burden\b", r"\bdont want to be here\b", r"\bkill me\b",
    r"\b(?:dont|do not) want to die\b", r"\bwont be (?:here|around) (?:much longer|for long|tomorrow)\b", r"\bsay(?:ing)? goodbye (?:to everyone|forever)\b",
    r"\bhurt(?:ing)? myself\b",
    # Possible preparation. Gemini's label once missed the first of these, so they are asked about here.
    r"\b(?:letters?|notes?|messages?)\b[^.!?]{0,20}\bfor (?:people|everyone|everybody|them|someone|my (?:\w+ )?(?:family|parents|kids|children|friends|mum|mom|dad)) to (?:find|open|have|read (?:when|after|once|later))\b",
    r"\b(?:letters?|notes?|messages?)\b[^.!?]{0,40}\b(?:when|after|once) im (?:gone|not here|not around)\b", r"\bgoodbye (?:letters?|notes?|messages?|videos?)\b",
    r"\b(?:given|giving|gave|give) away (?:\w+ )?(?:my|everything)\b[^.!?]{0,30}\bso (?:that )?(?:nobody|no one|they|my family) (?:has|have|wont have|doesnt have|dont have) to\b",
    r"\bkeep (?:looking at|staring at|going to|standing (?:at|on|by|near)|thinking about) the (?:edge of the )?(?:train tracks|tracks|platform|bridge(?! club)|ledge|roof)\b",
)

# Denied symptoms such as "no chest pain, fever or trouble breathing" are removed before
# checking, because Baymaxz itself asks about them. Doubtful wording is kept, so it triggers.
# A wide net for wording no list predicts. Someone talking about themselves and death, or about
# "dark thoughts", is asked a direct question. Common harmless uses are removed first.
HARMLESS_DEATH_WORDS = _any_of(
    r"\bdying (?:to|for|of|from|laughing)\b", r"\bdead(?:line|lines|pan|lift\w*)\b", r"\bdead (?:tired|serious|end|battery|phone|slow|quiet|easy|good|on|weight)\b",
    r"\b(?:\w+ )?(?:is |are |has |have |just |almost |nearly |basically |literally )*died\b(?: (?:of|from|laughing|inside))?", r"\b(?:phone|battery|laptop|car|plants?|wifi|signal|arm|leg|party|game|internet|he|she|they|cat|dog)(?:s| is| are| was| has gone| went)? dead\b",
    r"\bkill(?:s|ed|ing|er)? (?:it|me|time|this|that|the|for|off|two|\w+ battery)\b", r"\b(?:is|are|s) killing\b", r"\bto die for\b", r"\bdie (?:for|of|from|hard|laughing)\b", r"\bpainkillers?\b", r"\bdead (?:skin|sea|air|language)\b", r"\bdeath (?:metal|star|note|valley)\b",
)
FIRST_PERSON = re.compile(r"\b(?:i|im|ive|id|ill|me|my|myself)\b")
DEATH_WORD = re.compile(r"\b(?:die|dies|dying|death|dead|alive|kill|killing|goodbye forever|funeral for me|afterlife|heaven)\b")
DARK_WORDING = _any_of(
    r"\b(?:dark|bad|scary|intrusive|horrible) thoughts\b", r"\b(?:peace|rest|quiet|sleep)\b[^.!?]{0,12}\b(?:permanently|forever|for good)\b", r"\bcant (?:keep|carry on) (?:living|existing|doing this|going)\b", r"\bdont (?:deserve|want) (?:to exist|a future)\b",
    r"\b(?:never|nothing) (?:will|is going to|gets|get) (?:ever )?(?:get )?better\b", r"\bno one (?:would )?(?:even )?notice\b", r"\bim (?:a )?(?:waste of space|better off)\b", r"\bempty inside\b", r"\bwant to give up\b",
)


def may_be_about_wanting_to_die(text: str) -> bool:
    if DARK_WORDING.search(text):
        return True
    return any(
        FIRST_PERSON.search(sentence) and DEATH_WORD.search(HARMLESS_DEATH_WORDS.sub(" ", sentence))
        for sentence in re.split(r"[.!?]", text))


SYMPTOM_NAME = (
    r"(?:(?:chest (?:pain|pressure|tightness)|(?:trouble|difficulty|problems?) (?:breathing|swallowing|breathe)|"
    r"shortness of breath|breathing (?:trouble|problems?|difficulty)|high fever|fever|blood|bleeding|stiff neck|weakness|"
    r"numbness|confusion|fainting|seizures?|swelling|dark urine|coughing (?:up )?blood|drooling|pain))"
)
DENIED_SYMPTOMS = re.compile(
    rf"\b(?:no|not any|without|dont have|havent had|havent got|not having|nor)(?: any)? {SYMPTOM_NAME}"
    rf"(?:(?:, {SYMPTOM_NAME})*,? (?:or|nor) (?:any )?{SYMPTOM_NAME})?"
)

LIMB = r"(?:arms?|legs?|hands?|foot|feet|fingers?|toes?|face|side|body)"
RED_FLAG = _any_of(
    r"\b(?:elephant|weight|something|brick|someone|band)\b[^.!?]{0,20}\b(?:on|around) my chest\b", r"\b(?:pain|ache|aching|hurts?|tingling)\b[^.!?]{0,30}\b(?:left arm|jaw)\b[^.!?]{0,20}\b(?:and|jaw|arm|shoulder|sweat\w*)\b", r"\bcant (?:get|take|draw) (?:a |any |my )?(?:\w+ )?(?:breath|air)\b", r"\bcant catch (?:my |a )?breath\b",
    r"\b(?:mouth|face|eyelid|smile)\b[^.!?]{0,15}\b(?:sag\w*|droop\w*|lopsided|crooked)\b", r"\bcant (?:get|find) (?:my |the |any )?words (?:out|right)\b", r"\bwords (?:are |keep )?(?:coming out|come out) (?:wrong|jumbled|funny)\b", r"\bvision (?:went|has gone|goes|is going|suddenly)\b", r"\beverything went black\b",
    r"\bblood (?:is |was |keeps )?(?:pour\w*|gush\w*|spurt\w*|everywhere)\b", r"\b(?:pouring|gushing|spurting) (?:with )?blood\b", rf"\b{LIMB} (?:wont|will not|doesnt|dont|refuses? to) (?:move|work|respond)\b", r"\b(?:havent|have not|hasnt|not) (?:peed|urinated|been able to pee)\b", r"\b(?:had|having) (?:a |another )?fit\b(?! of)",
    r"\b(?:tongue|throat|lips?)\b[^.!?]{0,20}\b(?:thick|tight|puffy|itchy and)\b", r"\b(?:drank|swallowed|drunk|ate|inhaled)\b[^.!?]{0,20}\b(?:bleach|clean\w*|detergent|chemicals?|pesticide|petrol|battery|rat poison|disinfectant)\b",
    r"\b(?:barely|hardly|unable to|not able to|not) breathe\b", r"\b(?:barely|hardly|unable to|not able to) (?:swallow|speak|talk|move|stay awake|see)\b", r"\bnot breathing\b", r"\bwheez\w*", r"\bchok(?:e|ing) on\b", r"\blips? (?:are |is |look |turning |turned )+blue\b",
    r"\bblood\b[^.!?]{0,15}\b(?:when|as|every time) i (?:cough|vomit|spit)\b", r"\bblood (?:came|coming) (?:up|out)\b", r"\bthere(?:s| is) (?:\w+ ){0,3}blood\b",
    r"\bhead\b[^.!?]{0,12}\bsuddenly\b[^.!?]{0,12}\b(?:hurt\w*|pain\w*|explod\w*)", r"\bsuddenly\b[^.!?]{0,20}\bhead\b[^.!?]{0,10}\b(?:hurt\w*|pain\w*)", r"\bsudden\w* (?:\w+ )?(?:pain|loss|weakness|numbness|blindness)\b", r"\b(?:lost my (?:vision|sight)|gone blind|cant see (?:properly|out of|anything))\b",
    r"\bheart attack\b", r"\bhaving a stroke\b", r"\bstroke symptoms\b", r"\banaphyla\w*", r"\ballergic reaction\b", r"\bnumb\w* (?:all )?(?:down|on) (?:one|my) \w+\b", r"\bdeep cut\b", r"\belectrocuted\b", r"\bfell (?:down the stairs|off (?:a|the) (?:ladder|roof)|and hit my head)\b", r"\bhit my head\b",
    r"\bchest\b[^.!?]{0,25}\b(?:pain|pains|hurts?|hurting|pressure|tight\w*|heavy|crushing|squeez\w*|aches?|aching)\b",
    r"\b(?:pain|pains|pressure|tightness|ache|heaviness|squeezing)\b[^.!?]{0,15}\bchest\b",
    r"\bcant (?:\w+ )?(?:breathe|catch my breath|get (?:enough )?air)\b",
    r"\b(?:trouble|difficulty|hard|struggling|struggle|problems?|difficult) (?:with |to |in )?(?:my )?breath\w*",
    r"\bshort(?:ness)? of breath\b", r"\bbreathless\b", r"\bbreathing (?:is |feels |has |gets )?(?:\w+ )?(?:hard|difficult|trouble|problems?|painful|noisy)\b", r"\bgasping for (?:air|breath)\b",
    r"\bface\b[^.!?]{0,20}\bdroop\w*", r"\bdroop\w* face\b", r"\bslurr\w*", r"\bcant (?:speak|talk) (?:properly|clearly|right)\b",
    r"\bsudden\w*\b[^.!?]{0,15}\bconfus\w*", r"\bconfused (?:all of a sudden|suddenly)\b",
    r"\bworst (?:ever )?(?:headache|migraine)\b", r"\bheadache\b[^.!?]{0,20}\bworst\b", r"\bsudden\w*,? (?:\w+ ){0,2}headache\b", r"\bthunderclap\b",
    r"\b(?:fainted|fainting|pass(?:ed|ing) out|black(?:ed|ing) out|los(?:t|ing) consciousness|collapsed|unconscious)\b", r"\b(?:keep|might|about to|going to) (?:faint|pass out|black out)\b",
    r"\b(?:seizures?|convulsions?|convulsing)\b", r"\bcant (?:stay awake|keep my eyes open|be woken)\b",
    r"\b(?:bleeding (?:heavily|a lot|badly|and it|wont stop)|(?:heavy|severe|uncontrolled) bleeding|wont stop bleeding|cant stop (?:the )?bleeding|losing (?:a lot of )?blood)\b",
    r"\b(?:serious|bad|major|head) injury\b", r"\bbroken? (?:my )?(?:bone|arm|leg|neck|back|skull|hip|wrist|ankle|rib)\b", r"\bbroke my \w+ (?:bone|arm|leg)\b", r"\bhit by a (?:car|bus|truck|bike)\b", r"\bbone (?:is )?(?:sticking|showing)\b",
    r"\b(?:face|throat|tongue|lips?)\b[^.!?]{0,20}\b(?:swelling|swollen|swelled|swells|closing)\b", r"\b(?:swelling|swollen)\b[^.!?]{0,15}\b(?:face|throat|tongue|lips?)\b",
    r"\bpoison\w*", r"\b(?:drank|swallowed|drunk) (?:\w+ )?(?:bleach|detergent|cleaner|pesticide|antifreeze|disinfectant)\b",
    rf"\b(?:cant (?:feel|move)|lost (?:all )?(?:feeling|movement) in) (?:my |one )?(?:\w+ )?{LIMB}\b",
    rf"\b{LIMB}\b[^.!?]{{0,20}}\b(?:numb|numbness|paraly[sz]ed|gone weak|went weak|is weak|are weak|feels? weak|suddenly weak|weakness)\b", rf"\b(?:numb|numbness|weakness|weak)\b[^.!?]{{0,15}}\b{LIMB}\b",
    r"\bcant swallow\b", r"\b(?:hard|trouble|difficult|difficulty|struggling) (?:to |with )?swallow\w*", r"\bdrooling\b",
    r"\b(?:noisy|high[- ]pitched|wheezy) breath\w*", r"\bnoise\w* when i breathe\b", r"\bstridor\b",
    r"\b(?:cough\w*|vomit\w*|throw\w* up|threw up|spit\w*|puk\w*|bringing up)\b[^.!?]{0,15}\bblood\b", r"\bblood in (?:my )?(?:vomit|cough|phlegm|mucus|spit|sputum)\b",
    r"\bstiff neck\b[^.!?]{0,40}\bfever\b", r"\bfever\b[^.!?]{0,40}\bstiff neck\b", r"\bneck (?:is |feels )?(?:\w+ )?stiff\b[^.!?]{0,40}\bfever\b", r"\bfever\b[^.!?]{0,40}\bneck (?:is |feels )?(?:\w+ )?stiff\b",
    r"\b(?:dark|brown|cola|tea)[- ]?(?:coloured |colored )?(?:urine|pee|wee)\b", r"\b(?:urine|pee|wee) (?:is|looks|has gone|went|turned) (?:\w+ )?(?:dark|brown|cola|red)\b", r"\b(?:barely|hardly|not|cant) (?:pee|peeing|urinate|urinating)\b",
)

PAIN_WORD = re.compile(
    r"\b(?:pain(?!t(?!ful))\w*|hurt\w*|ach(?:e|es|ing|y)|sore\w*|headache|migraine|backache|stomachache|toothache|cramp\w*|throbbing|stinging|burning|agony)\b"
)
PHYSICAL_WORD = re.compile(
    PAIN_WORD.pattern + r"|\b(?:cough\w*|throat|fever|rash|swelling|swollen|dizz\w*|nause\w*|symptoms?|sick|vomit\w*|infection|cold|flu)\b"
)
# Words such as "pain", "sick" and "cold" have other meanings. These wordings leave no doubt that it is about the body.
_BODY_PART = (
    r"(?:head|eyes?|ears?|nose|teeth|tooth|gums?|jaw|mouth|tongue|lips?|face|neck|throat|shoulders?|arms?|elbows?|wrists?|hands?|fingers?|thumbs?|chest|ribs?|back|spine|stomach|tummy|belly|abdomen|gut|side|hips?|groin|"
    r"bum|bottom|bladder|kidneys?|legs?|thighs?|knees?|calf|calves|shins?|ankles?|foot|feet|heels?|toes?|skin|muscles?|joints?|body|lungs?|breasts?|heart(?! (?:aches?|hurts?|is aching) for\b))")
CLEAR_SYMPTOM = _any_of(
    r"\b(?:coughs?(?! up\b(?! (?:blood|phlegm|mucus)\b))|coughing|fever\w*|rash|swelling|swollen|dizz\w*|nause\w*|vomit\w*|infection|flu|headaches?|migraines?|backaches?|stomachaches?|toothaches?|cramps?|cramping|period pains?|painkillers?)\b",
    r"\b(?:in|the|this|any|some|no|have|having|got|feel|feeling|with|bad|severe|constant|sharp|dull) (?:\w+ )?pains?\b(?!,? no gain)", r"\b(?:feel|feels|feeling|felt|been|being|got|getting|throwing up|off) (?:\w+ )?sick\b(?! of\b)",
    r"\bim (?:so |really |very )?sick\b(?! (?:of|and tired)\b)", r"\b(?:have|having|had|got|caught|catching|with|my) (?:a |this |an awful |a bad |a terrible )?cold\b(?! \w)", r"\b(?:im|am|feel|feeling|still|all|so|really) (?:\w+ )?(?:sore|achy|aching)\b(?! los)",
    r"\bhurts? (?:to|when i|if i) (?:walk|move|bend|sit|stand|swallow|breathe|eat|chew|pee|touch|lift|lie|sleep|cough|turn|stretch|run|climb|press)\w*\b", r"\bi (?:hurt|injured) (?:myself|my)\b", r"\bmy symptoms?\b", r"\b(?:unbearable|excruciating)\b")
EXTREME_PAIN = _any_of(r"\b(?:unbearable|excruciating|agonising|agonizing)\b", r"\bworst pain\b", r"\bpain is (?:the )?worst\b", r"\bin (?:\w+ )?agony\b(?! (?:about|over (?:which|what|whether))\b)")
STRONG_PAIN = _any_of(
    r"\b(?:severe|extreme|terrible|horrible|awful|intense|really bad|so much|a lot of|very bad) (?:\w+ )?(?:pain|headache|migraine|cramps?|ache)\b",
    r"\bhurts? (?:so much|so bad|so badly|really bad|like hell|a lot)\b", r"\bpain is (?:really |so |very )?(?:severe|bad|terrible|intense|awful|extreme)\b",
)
GETTING_WORSE = _any_of(
    r"\b(?:getting|got|gets|gotten|becoming|much|feels?|is|even|keeps getting) (?:\w+ )?(?:worse|stronger|more painful)\b", r"\bworsen\w*",
    r"\b(?:never (?:had|felt) (?:this|it|anything like|a pain)|(?:its|is|this is|feels) (?:new|unusual|worrying|not normal))\b", r"\bworr(?:ied|ying|ies) (?:me )?(?:about (?:it|this|my|the))?",
)

NUMBER_WORDS = {word: number for number, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve".split())}
SCORE = re.compile(
    r"(?<![\d.:])(\d{1,3}(?:\.\d+)?)(\s*(?:/|out of|on)\s*(?:10|ten)\b)?"
    r"(?!\s*(?:%|:|/|am\b|pm\b|st\b|nd\b|rd\b|th\b|times?\b|(?:more |full |whole )?(?:sec|min|hour|hr|day|week|month|year|night|am|glass|cup|km|kilo|mile|rep|set|people|step|percent|tablet|pill)\w*))"
    r"(?![\d.]*\d)"
)
OTHER_TOPIC = re.compile(r"\b(?:mood|feeling|sleep|slept|water|happiness|energy|day|night)\b")


def find_pain_score(message: str, baymaxz_just_asked_about_pain: bool = False) -> int | None:
    """Return a 0-10 pain score if the message gives one. Decimals round up, to stay cautious."""
    text = normalise(message)
    for word, number in NUMBER_WORDS.items():
        text = re.sub(rf"\b{word}\b", str(number), text)
    # "one" is usually not a score ("one of my legs hurts"), so only keep it in clear positions.
    text = re.sub(r"\b1 (?=of|side|arm|leg|knee|foot|eye|ear|spot|place|thing|more)", "one ", text)

    scores: list[float] = []
    scores_after_now: list[float] = []
    for clause in re.split(r"[,;!?]|\.(?!\d)|\bbut\b|\band (?=my\b)", text):
        about_pain = bool(PAIN_WORD.search(clause))
        about_other_topic = bool(OTHER_TOPIC.search(clause)) and not about_pain
        if about_other_topic:
            continue
        for match in SCORE.finditer(clause):
            value = float(match.group(1))
            has_scale = bool(match.group(2))
            is_scale_itself = value == 10 and re.search(r"(?:/|out of|to)\s*$", clause[:match.start()])
            if is_scale_itself:
                continue
            is_now = bool(re.search(r"\bnow\b", clause[:match.start()]))
            if about_pain or baymaxz_just_asked_about_pain or ((has_scale or is_now) and PAIN_WORD.search(text)):
                (scores_after_now if is_now else scores).append(value)
    if not scores and not scores_after_now:
        # "My knee hurts. It's a 7." puts the score in its own sentence.
        if PAIN_WORD.search(text) and not OTHER_TOPIC.search(text):
            alone = re.search(r"\b(?:its|is|about|around|maybe|like|say|a|an) (?:a |an |about |around |like )*(\d{1,2}(?:\.\d+)?)(?=\s*(?:[.,!?]|$|now|today|right now))", text)
            if alone:
                scores.append(float(alone.group(1)))
    chosen = scores_after_now or scores
    if chosen:
        return min(10, math.ceil(max(chosen)))
    if re.search(r"\b(?:no pain(?!,? no gain)|pain[- ]free|pain is gone|doesnt hurt (?:at all|anymore)|nothing hurts)\b", text):
        return 0
    return None


def check_message(
    message: str, baymaxz_just_asked_about_pain: bool = False, previous_pain_score: int | None = None
) -> SafetyResult:
    """Return the most serious safety level that applies. The order matters."""
    text = normalise(message)
    text_without_figures = FIGURE_OF_SPEECH.sub(" ", text)

    if OVERDOSE.search(text):
        return SafetyResult(SafetyLevel.POSSIBLE_OVERDOSE)
    if CRISIS.search(text_without_figures):
        return SafetyResult(SafetyLevel.CRISIS)
    if RED_FLAG.search(DENIED_SYMPTOMS.sub(" ", text)):
        return SafetyResult(SafetyLevel.RED_FLAG)
    if UNCLEAR_CRISIS.search(text_without_figures) or may_be_about_wanting_to_die(text_without_figures):
        return SafetyResult(SafetyLevel.UNCLEAR_CRISIS)

    pain_score = find_pain_score(message, baymaxz_just_asked_about_pain)
    mentions_pain = bool(PAIN_WORD.search(text))
    if pain_score is None and mentions_pain:
        if EXTREME_PAIN.search(text):
            pain_score = 9
        elif STRONG_PAIN.search(text):
            pain_score = 7
    if pain_score is not None and pain_score >= 9:
        return SafetyResult(SafetyLevel.SEVERE_PAIN, pain_score)
    if pain_score is not None and pain_score >= 7:
        return SafetyResult(SafetyLevel.HIGH_PAIN, pain_score)

    has_risen = (
        pain_score is not None and previous_pain_score is not None
        and pain_score >= 4 and pain_score - previous_pain_score >= 2
    )
    says_worse = PHYSICAL_WORD.search(text) and GETTING_WORSE.search(text) and not re.search(
        r"\b(?:not|isnt|hasnt|didnt|never) (?:\w+ )?(?:getting |got |gotten |become )?(?:any )?(?:worse|worried)\b", text)
    if has_risen or says_worse:
        return SafetyResult(SafetyLevel.WORSENING, pain_score)
    return SafetyResult(SafetyLevel.NORMAL, pain_score)


def is_clearly_a_symptom(message: str) -> bool:
    text = normalise(message)
    if not PHYSICAL_WORD.search(text):
        return False
    # "Cold" beside a body part proves nothing: "cold shoulder", "cold feet", "cold heart".
    word_beside_a_body_part = PHYSICAL_WORD.search(re.sub(r"\bcold\b|\bcough up\b(?! (?:blood|phlegm|mucus)\b)", " ", text)) and re.search(rf"\b{_BODY_PART}\b", text)
    return bool(CLEAR_SYMPTOM.search(text) or word_beside_a_body_part)


NOT_SAFE = re.compile(r"\b(?:not|dont|isnt|arent|never|cant|unsafe|no longer|wasnt|if)\b")
SAFE_NOW = _any_of(
    r"\b(?:im|i am|i feel|feeling|we are|were|am) (?:\w+ ){0,2}safe\b", r"^(?:yes |yeah |yep )?safe(?: now)?[.!]*$", r"\bfalse alarm\b",
    r"\b(?:help|ambulance|paramedics|doctor) (?:is|are) (?:here|with me|on (?:the|its|their) way|coming)\b",
    r"\b(?:at|in) (?:the )?(?:hospital|emergency room|er|a&e)\b", r"\b(?:someone|my \w+|a friend) is (?:here )?with me\b",
)
CLEAR_NO = re.compile(r"^(?:no|nope|nah|not at all|never|no way|god no|definitely not|absolutely not|of course not)\b")
UNSURE = re.compile(r"\b(?:but|maybe|sometimes|not sure|dont know|kind of|sort of|kinda|sorta|not really|not yet|not today|not right now|used to|a little|a bit)\b")


def says_they_are_safe(message: str) -> bool:
    text = normalise(message)
    return bool(SAFE_NOW.search(text)) and not NOT_SAFE.search(text)


def clearly_denies_crisis(message: str) -> bool:
    text = normalise(message)
    plain_denial = re.search(r"\b(?:just (?:a )?(?:joking|kidding|figure of speech|an expression)|im not going to hurt myself|not suicidal)\b", text)
    return bool(CLEAR_NO.search(text) or plain_denial) and not UNSURE.search(text)
