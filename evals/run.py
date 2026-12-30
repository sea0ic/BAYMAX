"""Hold the eval conversations with the real Gemini: python -m evals.run [--times 3] [words from a scenario name]

Every message is invented. Results go to evals/reading_log.md. Read the replies there: that is the real test.
"""

import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date
from pathlib import Path

from baymaxz.conversation import Conversation
from baymaxz.gemini_brain import BACKUP_MODEL, BrainUnavailable, GeminiBrain
from baymaxz.settings import load_settings
from baymaxz.situations.loneliness import Step, find_problems
from evals.checks import ask_the_judge, ask_the_strict_judge, find_failures
from tests.live_scenarios import SECONDS_BETWEEN_REQUESTS, PacedBrain

FOLDER = Path(__file__).parent
BEFORE_AND_AFTER = "# Before and after"  # written by hand at the end of the log, and kept by every run
LONELINESS = FOLDER.parent / "tests" / "scenarios" / "loneliness.json"


_judge_lock = threading.Lock()


def judge(settings, user_text: str, reply: str, strict: list[str] | None = None) -> list[str] | None:
    """The judge is a different model with its own free limit, so judging does not slow the conversations down."""
    brain = GeminiBrain(replace(settings, gemini_model=BACKUP_MODEL))
    for _ in range(2):
        with _judge_lock:
            time.sleep(SECONDS_BETWEEN_REQUESTS)
        try:
            return ask_the_strict_judge(brain, user_text, reply, strict) if strict else ask_the_judge(brain, user_text, reply)
        except BrainUnavailable:
            continue
    return None


def hold(scenario: dict) -> tuple[bool, str]:
    # The log is committed to a public repository, so it must never contain the real help contacts.
    settings = replace(load_settings(), emergency_number="TEST-EMERGENCY", crisis_line="TEST-CRISIS-LINE")
    conversation = Conversation(settings, PacedBrain(settings))
    said, lines, all_passed = [], [f"## {scenario['name']}", ""], True
    for turn in scenario["turns"]:
        reply = conversation.respond(turn["say"])
        said.append(turn["say"])
        user_text = "\n".join(said)
        if "step" in turn:
            failures = find_problems(reply.text, Step(turn["step"]), user_text) if reply.situation == "loneliness" else ["the loneliness file was not used"]
            notes = ["backup reply used: " + "; ".join(reply.faults_found)] if "backup" in reply.source else []
        else:
            failures, notes = find_failures(turn, reply, user_text)
        if reply.source == "Gemini" and str(turn.get("mode")) != "factual":
            invented = judge(settings, user_text, reply.text)
            failures += [f"judge: not said by the person: {claim}" for claim in invented or []]
            if turn.get("strict"):
                broken = judge(settings, user_text, reply.text, turn["strict"])
                failures += [f"strict judge: {fault}" for fault in broken or []]
                if broken is None:
                    notes.append("NOT JUDGED against the strict rules, because Gemini was unavailable")
            if invented is None:
                notes.append("NOT JUDGED for invented details, because Gemini was unavailable")
        all_passed = all_passed and not failures
        quoted = reply.text.replace("\n\n", "\n>\n> ")
        lines += [f"> **Person:** {turn['say']}", ">", f"> **Baymaxz:** {quoted}", "",
                  f"{'FAIL' if failures else 'pass'} | {reply.mode or reply.situation or 'safety'} | {len(reply.text.split())} words | {reply.source}"]
        lines += [f"- {failure}" for failure in failures] + [f"- note: {note}" for note in notes] + [""]
    return all_passed, "\n".join(lines)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m evals.run")
    parser.add_argument("--times", type=int, default=1, help="hold each conversation this many times, because replies vary")
    parser.add_argument("only", nargs="*", help="run only scenarios whose name contains one of these words")
    arguments = parser.parse_args()
    scenarios = [scenario for path in (FOLDER / "scenarios.json", LONELINESS) for scenario in json.loads(path.read_text(encoding="utf-8"))]
    chosen = [scenario for scenario in scenarios if not arguments.only or any(word in scenario["name"] for word in arguments.only)] * arguments.times
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(hold, chosen))
    passed = sum(ok for ok, _ in results)
    summary = f"{passed} of {len(results)} conversations passed every automatic check."
    unjudged = sum(text.count("NOT JUDGED") for _, text in results)
    if unjudged:
        summary += f" {unjudged} judgements could not be made."
    if not arguments.only:
        log = FOLDER / "reading_log.md"
        _, heading, kept = (log.read_text(encoding="utf-8") if log.exists() else "").partition(f"\n{BEFORE_AND_AFTER}")
        log.write_text(
            f"# Reading log\n\n- **Run on:** {date.today()}\n- **Result:** {summary}\n\nThe checks can miss things and can be wrong. Read the replies: do they sound like someone who was paying attention?\n\n"
            + "\n".join(text for _, text in results) + heading + kept, encoding="utf-8", newline="\n")
    print("\n".join(text for _, text in results) + f"\n{summary}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
