"""Hold realistic conversations with the real Gemini: python -m tests.live_scenarios

All messages are invented. Read the replies yourself: numbers cannot judge kindness or accuracy.
"""

import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from baymaxz.conversation import Conversation
from baymaxz.gemini_brain import GeminiBrain
from baymaxz.settings import load_settings

SECONDS_BETWEEN_REQUESTS = 4.5  # stays inside the free per-minute limit
SCENARIOS = {
    "1 coffee": ["I ordered coffee to my old address by accident. The delivery driver called me, laughed, and drove it over to the right place!"],
    "2 million views": ["My YouTube video just hit one million views!!"],
    "3 alone": ["I think I'm going to end up alone.", "Everyone I know is getting married and I can't even get a second date."],
    "4 exam": ["I studied for weeks and I couldn't answer the exam questions. I'm so stupid.", "I just don't get why this keeps happening to me.",
               "Mostly I reread my notes and highlight. It all feels familiar when I read it."],
    "5 venting": ["I don't want advice, I just want to complain. My manager moved the deadline up again and told me by text at 9pm.", "And then my manager took Friday off!"],
    "6 internship": ["I have two internship offers. One pays a lot more, the other would teach me way more. What do you think?"],
    "7 joke": ["I've decided to become a professional procrastinator. I'll start tomorrow."],
    "8 sleep": ["I've been sleeping really badly and I'm exhausted all day.", "About three weeks now. No pain or anything, I just lie there.", "Okay, thanks. That helps."],
    "9 heartbreak": ["My girlfriend of four years ended it last week.", "I keep checking her profile and going over every conversation. How do I stop?"],
    "10 concept": ["Can you explain what cognitive dissonance is?"],
    "11 simple fact": ["How many bones does an adult human have?"],
}
_start_lock = threading.Lock()


class PacedBrain(GeminiBrain):
    """Spaces out every request, including retries, to stay inside the free limit."""

    def reply(self, history, guidance="", *modes):
        with _start_lock:
            time.sleep(SECONDS_BETWEEN_REQUESTS)
        return super().reply(history, guidance, *modes)


def hold(item):
    name, messages = item
    conversation = Conversation(load_settings(), PacedBrain(load_settings()))
    lines = [f"=== {name}"]
    for message in messages:
        reply = conversation.respond(message)
        lines.append(f"You:    {message}\nBaymaxz: {reply.text}\n        [{len(reply.text.split())} words, {reply.mode or 'no mode'}, {reply.source}" + (f"; notes offered: {', '.join(reply.notes_offered)}" if reply.notes_offered else "") + (f"; faults: {', '.join(reply.faults_found)}" if reply.faults_found else "") + "]")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    wanted = sys.argv[1:]
    chosen = {name: messages for name, messages in SCENARIOS.items() if not wanted or name.split()[0] in wanted}
    with ThreadPoolExecutor(max_workers=4) as pool:
        print("\n".join(pool.map(hold, chosen.items())))
