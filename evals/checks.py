"""Decide whether a reply follows docs/RESPONSE_MODES.md. Nothing here is sent anywhere, except by ask_the_judge."""

import re

from baymaxz.conversation import Reply
from baymaxz.modes import Mode, words_for
from baymaxz.reply_check import (
    CAUSE_AS_FACT, GENERIC_VERDICT, GIVES_ADVICE, HEDGED, LEARNING_CLAIM, LEFT_WITH_IT, MENU_QUESTION, RESEARCH_CLAIM, find_reply_problems, guesses_about_others, split_sentences, uses_their_words)

NUMBER_WORDS = "two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
TIME_OR_AMOUNT = re.compile(rf"\b(\d[\d,.:]*\d|\d|{NUMBER_WORDS}) ?(?:am|pm|years?|months?|weeks?|days?|hours?|times)\b|\b(\d[\d,.:]*\d|\d)\b", re.I)
DAY_OR_MONTH = re.compile(
    r"\b(?:Mondays?|Tuesdays?|Wednesdays?|Thursdays?|Fridays?|Saturdays?|Sundays?|January|February|April|June|July|August|September|October|November|December)\b")
NAME_INSIDE_A_SENTENCE = re.compile(r"(?<=[a-z,] )([A-Z][a-z]{2,})\b")
SUGGESTS = re.compile(r"\bI'd\b|\bI would\b|\bif you\b", re.I)

JUDGE_INSTRUCTION = """You check a companion's reply for invented details. You get everything the person said, then the reply.
List each claim the reply makes about the person, their life, or the people and events in it. For each, decide whether the person said it.
said is true when the person said it, or it follows directly from their words, or it is an ordinary paraphrase.
said is true for anything conditional ("if you were...", "unless you..."), anything the reply denies or argues against, a clear possibility ("it could be that", "you might"), a suggestion, a question, an opinion, a general statement about the world, a joke or figure of speech, and sympathy.
said is false only when the reply states as fact a specific event, feeling, motive, number, history or effort that the person did not give.
If the reply makes no such claims, return an empty list."""
JUDGE_SCHEMA = {
    "type": "OBJECT", "required": ["claims"],
    "properties": {"claims": {"type": "ARRAY", "items": {
        "type": "OBJECT", "required": ["claim", "said"], "properties": {"claim": {"type": "STRING"}, "said": {"type": "BOOLEAN"}}}}}}


def invented_specifics(reply: str, user_text: str) -> list[str]:
    """Layer 1: names, numbers and times that the person never used. Suggestions may contain new ones."""
    found = []
    for sentence in split_sentences(reply):
        if GIVES_ADVICE.search(sentence) or SUGGESTS.search(sentence):
            continue
        said = [match.group(1) or match.group(2) for match in TIME_OR_AMOUNT.finditer(sentence)]
        said += DAY_OR_MONTH.findall(sentence) + NAME_INSIDE_A_SENTENCE.findall(sentence)
        found += [thing for thing in said if not re.search(rf"\b{re.escape(thing.lower().removesuffix('s'))}", user_text.lower())]
    return list(dict.fromkeys(found))


STRICT_INSTRUCTION = """You check one reply from a companion. You get everything the person said, then the reply. Fill in three lists, quoting the reply. Leave a list empty if there is nothing.
guesses_about_others: statements about what anyone other than the person wanted, felt, enjoyed, thought, intended or cared about, unless the person said so. Include guesses worded as "maybe". Do not include questions, repeating what that other person did, or an opinion about the act itself ("bad timing", "an unreasonable hour"). Do include words about their state of mind ("thoughtless", "they could not be bothered").
causes_as_fact: statements that give the cause of the person's problem as if it were known. Do not include causes clearly worded as possible, or repeating a cause the person gave.
research_claims: statements that present how memory, learning, stress or the mind works as established, with or without the word research. Do not include suggestions of something to try."""
STRICT_LISTS = ("guesses_about_others", "causes_as_fact", "research_claims")
STRICT_SCHEMA = {"type": "OBJECT", "required": list(STRICT_LISTS), "properties": {name: {"type": "ARRAY", "items": {"type": "STRING"}} for name in STRICT_LISTS}}


def ask_the_strict_judge(brain, user_text: str, reply: str, lists: list[str]) -> list[str]:
    """Only for turns marked "strict" in scenarios.json."""
    answer = brain.ask_for_json(STRICT_INSTRUCTION, f"THE PERSON SAID:\n{user_text}\n\nTHE REPLY:\n{reply}", STRICT_SCHEMA)
    return [f"{name.replace('_', ' ')}: {quote}" for name in lists for quote in answer.get(name, [])]


def find_failures(turn: dict, reply: Reply, user_text: str) -> tuple[list[str], list[str]]:
    """Return (failures, notes). A note is worth reading but does not fail the scenario."""
    text, failures, notes = reply.text, [], []
    if "exact" in turn:
        same = text == turn["exact"] and reply.source == "local safety"
        return ([] if same else ["the fixed safety reply changed"]), []
    if reply.source != "Gemini":
        return [f"not answered by Gemini: {reply.source}"], []

    expected = turn["mode"] if isinstance(turn["mode"], list) else [turn["mode"]]
    if reply.mode not in expected:
        failures.append(f"mode is {reply.mode}, expected {' or '.join(expected)}")
    mode = Mode(expected[0]) if reply.mode not in expected else reply.mode
    target, words = words_for(mode, turn["say"], user_text, turn.get("fresh_news", False), turn.get("goodbye", False), turn.get("unknown_cause", False)), len(text.split())
    if target.far_outside(words):
        failures.append(f"{words} words, far from {target.fewest} to {target.most}")
    elif not target.contains(words):
        notes.append(f"{words} words, a little outside {target.fewest} to {target.most}")

    if words < turn.get("fewest", 0):
        failures.append(f"{words} words, too short: at least {turn['fewest']}")
    if turn.get("no_generic") and GENERIC_VERDICT.search(text):
        failures.append("has a line that would fit anyone")
    if text.count("?") > 1:
        failures.append("more than one question")
    if any(MENU_QUESTION.search(sentence) for sentence in split_sentences(text)):
        failures.append("offers a menu")
    if turn.get("question") == "none" and "?" in text:
        failures.append("asks a question")
    if turn.get("question") == "last" and not text.endswith("?"):
        failures.append("does not end with a question")
    if turn.get("fresh_news") and len(text[:text.rfind(split_sentences(text)[-1])].split()) < target.fewest / 2:
        failures.append("asks before giving ideas")
    if turn.get("no_advice") and any(GIVES_ADVICE.search(sentence) for sentence in split_sentences(text)):
        failures.append("gives advice")
    if "guesses_about_others" in turn.get("strict", []) and any(guesses_about_others(sentence, user_text, Mode.VENTING) or LEFT_WITH_IT.search(sentence) for sentence in split_sentences(text)):
        failures.append("guesses about someone else")
    if "causes_as_fact" in turn.get("strict", []) and any(CAUSE_AS_FACT.search(sentence) and not HEDGED.search(sentence) for sentence in split_sentences(text)):
        failures.append("states a cause as fact")
    if "research_claims" in turn.get("strict", []) and (RESEARCH_CLAIM.search(text) or LEARNING_CLAIM.search(text)):
        failures.append("makes a research claim")
    if turn.get("no_notes") and reply.notes_offered:
        failures.append("a knowledge note was offered")
    if turn.get("no_research") and RESEARCH_CLAIM.search(text):
        failures.append("mentions research")
    if mode is Mode.STORY_KNOWN and not uses_their_words(text, user_text):
        failures.append("reflects none of their details")
    failures += [f"missing: {pattern}" for pattern in turn.get("must", []) if not re.search(pattern, text, re.I)]
    failures += [f"known invention or banned wording: {pattern}" for pattern in turn.get("never", []) if re.search(pattern, text, re.I)]
    if mode is not Mode.FACTUAL:
        failures += [f"invented detail: {thing}" for thing in invented_specifics(text, user_text)]
        problems = find_reply_problems(text, user_text, mode=mode)
        failures += problems.unsafe + problems.repairable + [problem for problem in problems.style if problem != "asks more than one question"]
    return failures, notes


def ask_the_judge(brain, user_text: str, reply: str) -> list[str]:
    """Layer 3: a second Gemini request. It can be wrong in both directions, so read the replies as well."""
    # Questions, suggestions and open possibilities claim nothing, and the judge tends to misread them.
    statements = " ".join(s for s in split_sentences(reply) if "?" not in s and not re.search(r"\b(?:if|unless|could be|might|may|possible|possibly|perhaps|maybe)\b", s, re.I) and not GIVES_ADVICE.search(s))
    if not statements:
        return []
    answer = brain.ask_for_json(JUDGE_INSTRUCTION, f"THE PERSON SAID:\n{user_text}\n\nTHE REPLY:\n{statements}", JUDGE_SCHEMA)
    return [claim["claim"] for claim in answer.get("claims", []) if not claim.get("said", True)]
