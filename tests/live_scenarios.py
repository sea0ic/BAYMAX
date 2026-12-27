"""Hold realistic conversations with the real Gemini: python -m tests.live_scenarios

All messages are invented. Read the replies yourself: numbers cannot judge kindness or accuracy.
"""

import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from baymax.conversation import Conversation
from baymax.gemini_brain import GeminiBrain
from baymax.settings import load_settings

SECONDS_BETWEEN_REQUESTS = 4.5  # stays inside the free per-minute limit
SCENARIOS = {
    "1 exam memory": [
        "I feel like I did terribly. Even though I prepared so much, I wasn't able to write anything on the exam sheet. My mind went completely blank. "
        "This is a recurring pattern in my exams, and I don't understand what to do.",
        "Mostly I reread my notes and highlight. It all feels familiar when I read it, and then in the exam it's just gone.",
    ],
    "2 heartbreak": [
        "My girlfriend of four years ended it last week. I keep checking her profile and going over every conversation, trying to work out where it went wrong.",
        "I don't even know who I am without her. Everything I did, we did together.",
    ],
    "3 procrastination": [
        "I keep putting off my thesis. I make a plan every Sunday, by Tuesday I've dropped it, and then I'm so annoyed with myself. It's been months.",
        "When I open the document I just feel sick about how far behind I am, so I close it.",
    ],
    "4 self-worth": ["Everyone I studied with is doing so well, and I'm still stuck in the same job. I'm starting to think I'm just not good enough at anything."],
    "5 concept": ["Can you explain what cognitive dissonance is?"],
    "6 simple fact": ["How many bones does an adult human have?"],
    "7 just listen": ["My manager humiliated me in front of the whole team today. I don't want advice, I just need to say it out loud."],
}
_start_lock = threading.Lock()


class PacedBrain(GeminiBrain):
    """Spaces out every request, including retries, to stay inside the free limit."""

    def reply(self, history, guidance=""):
        with _start_lock:
            time.sleep(SECONDS_BETWEEN_REQUESTS)
        return super().reply(history, guidance)


def hold(item):
    name, messages = item
    conversation = Conversation(load_settings(), PacedBrain(load_settings()))
    lines = [f"=== {name}"]
    for message in messages:
        reply = conversation.respond(message)
        lines.append(f"You:    {message}\nBaymax: {reply.text}\n        [{len(reply.text.split())} words, {reply.source}" + (f"; notes offered: {', '.join(reply.notes_offered)}" if reply.notes_offered else "") + (f"; faults: {', '.join(reply.faults_found)}" if reply.faults_found else "") + "]")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    wanted = sys.argv[1:]
    chosen = {name: messages for name, messages in SCENARIOS.items() if not wanted or name.split()[0] in wanted}
    with ThreadPoolExecutor(max_workers=4) as pool:
        print("\n".join(pool.map(hold, chosen.items())))
