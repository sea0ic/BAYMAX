"""Try the invented loneliness scenarios with the real Gemini: python -m tests.scenarios.live_loneliness"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from baymaxz.conversation import Conversation
from baymaxz.settings import load_settings
from baymaxz.situations.loneliness import WORDS, Step
from tests.live_scenarios import PacedBrain


def hold(scenario):
    settings = load_settings()
    conversation = Conversation(settings, PacedBrain(settings))
    lines = [f"=== {scenario['name']}"]
    for turn in scenario["turns"]:
        reply = conversation.respond(turn["say"])
        words, (fewest, most) = len(reply.text.split()), WORDS[Step(turn["step"])]
        passed = reply.situation == "loneliness" and fewest <= words <= most and reply.text.count("?") <= 1
        lines.append(f"You:    {turn['say']}\nBaymaxz: {reply.text}\n        [{'OK' if passed else 'CHECK THIS'}: {turn['step']}, {words} words, "
                     f"{reply.text.count('?')} questions, {reply.source}]" + (f" replaced because Gemini's reply {'; '.join(reply.faults_found)}" if reply.faults_found else ""))
    return "\n".join(lines)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    scenarios = json.loads((Path(__file__).parent / "loneliness.json").read_text(encoding="utf-8"))
    with ThreadPoolExecutor(max_workers=3) as pool:
        print("\n".join(pool.map(hold, scenarios)))
