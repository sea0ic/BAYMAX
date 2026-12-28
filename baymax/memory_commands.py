"""Let the person save, see, correct and delete what Baymax remembers. Handled on this computer, never sent to Gemini."""

import re
import sqlite3
from datetime import date, datetime
from pathlib import Path

from baymax.conversation import Conversation
from baymax.local_safety_check import SafetyLevel, check_message
from baymax.memory import MOST_WORDS_IN_A_FACT, Memory, MemoryRefused, MemoryStore, choose_topic, find_date, memory_path, mentions_fact
from baymax.settings import PROJECT_FOLDER

CHOICES = """remember this       save the last thing you said
remember that ...   save the words that follow
/memory             what is saved
/memory on          switch memory on
/memory off         stop saving and using memories
/memory edit 12 ... correct memory 12 with the words you type
/memory keep 12     keep memory 12 until you delete it
/memory use 12      let me use memory 12 in replies, if I was unsure about it
/memory export ...  write a readable copy to a folder you name
/forget 12          delete memory 12
/forget everything  delete them all"""
NOTHING_SAVED = "Nothing is saved."
CANNOT_OPEN = "I can't open the memory file, so nothing was changed. If another Baymax window is open, close it and try again."
_ASKS_WHAT_IS_SAVED = re.compile(r"^(?:hey |hi )?(?:baymax,? )?what (?:do|have) you (?:remember(?:ed)?|know|saved?|stored?) (?:about|on) me[?.! ]*$", re.I)
_POLITE = r"^(?:(?:hey|hi|ok|okay|baymax|please|can you|could you|will you|yes|yeah),? )*"
_REMEMBER_LAST = re.compile(_POLITE + r"remember (?:this|that|it)(?: for me| for next time)?(?:,? please)?[?.! ]*$", re.I)
# "Remember when we...", "remember to call" and "remember me?" are ordinary talk.
_REMEMBER_WORDS = re.compile(_POLITE + r"remember(?: (?:this|that))?:? (?P<fact>(?:i|i'm|i've|i'll|i'd|my|we|we're|our|the|there|(?-i:[A-Z]\w+))\b.+)$", re.I)
_ASKS_TO_FORGET = re.compile(r"^(?:hey |hi )?(?:baymax,? )?(?:please |can you |could you )*forget (?:what|everything|anything) i(?:'ve| have)? (?:said|told you|mentioned) (?:to you )?about (?P<subject>.+?)[?.! ]*$", re.I)


class MemoryCommands:
    def __init__(self, conversation: Conversation, path: Path | None = None):
        self._conversation = conversation
        self._path = path or memory_path()

    def status(self) -> str:
        try:
            if self._path.exists():
                with MemoryStore(self._path) as store:
                    if store.is_on:
                        return "Memory is on. Type \"remember this\" to save the last thing you said."
                    if store.all():
                        return "Memory is off. Facts saved earlier are still on this computer until you delete them."
        except (sqlite3.Error, OSError, RuntimeError):
            return CANNOT_OPEN
        return "Memory is off, so nothing is saved on this computer."

    def answer(self, message: str) -> str | None:
        """Return the answer to a memory command, or None if the message belongs in the conversation."""
        message = message.strip()
        is_command = message.startswith("/")
        asks_what_is_saved, asks_to_forget = _ASKS_WHAT_IS_SAVED.match(message), _ASKS_TO_FORGET.match(message)
        remember_last, remember_words = _REMEMBER_LAST.match(message), _REMEMBER_WORDS.match(message)
        if remember_words and (message.endswith("?") or re.match(r"the (?:time|day|last)\b", remember_words["fact"], re.I)):
            remember_words = None
        if not (is_command or asks_what_is_saved or asks_to_forget or remember_last or remember_words):
            return None
        # Danger typed inside a command still gets the safety reply. During a crisis, only exact commands work.
        if check_message(message).level is not SafetyLevel.NORMAL or (self._conversation.urgent_help_needed and not is_command):
            return None
        try:
            if asks_what_is_saved:
                return self._show()
            if asks_to_forget:
                return self._offer_to_forget(asks_to_forget["subject"])
            if remember_last:
                return self._remember(self._conversation.last_message, recent=True)
            if remember_words:
                return self._remember(remember_words["fact"], recent=False)
            return self._command(message)
        except MemoryRefused as reason:
            return f"{reason} Nothing was changed."
        except (sqlite3.Error, OSError, RuntimeError):
            return CANNOT_OPEN

    def _command(self, message: str) -> str:
        name, _, rest = message.partition(" ")
        name, rest = name.lower(), rest.strip()
        action, _, details = rest.partition(" ")
        action, details = action.lower(), details.strip()
        if name == "/memory" and not rest:
            return self._show()
        if name == "/memory" and action in ("on", "off") and not details:
            return self._switch(action == "on")
        if name == "/memory" and action == "edit" and re.match(r"\d+ \S", details):
            number, _, new_text = details.partition(" ")
            return self._edit(int(number), new_text)
        if name == "/memory" and action in ("keep", "use") and re.fullmatch(r"\d+", details):
            return self._keep(int(details)) if action == "keep" else self._use(int(details))
        if name == "/memory" and action == "export" and details:
            return self._export(details.strip("\"'"))
        if name == "/forget" and re.fullmatch(r"\d+", rest):
            return self._forget(int(rest))
        if name == "/forget" and " ".join(rest.lower().split()) in ("everything", "everything yes"):
            return self._forget_everything(confirmed=rest.lower().endswith("yes"))
        return f"I don't know that command, so I did nothing. It was not sent to Gemini. You can use:\n{CHOICES}\n/help              help contacts\n/quit              leave"

    def _remember(self, words: str, recent: bool) -> str:
        words = " ".join(words.split())
        if not words:
            return "There is nothing to remember yet. Tell me first, or type: remember that ..."
        if not self._path.exists():
            return "Memory is off, so I didn't save that. Type /memory on first."
        if len(words.split()) > MOST_WORDS_IN_A_FACT:
            return "That is a lot to keep word for word. Tell me the main point in one sentence: remember that ..."
        with MemoryStore(self._path) as store:
            day = find_date(words, date.today())
            # A date makes an ordinary fact a plan. Anything protected or unclear keeps its own topic.
            topic = "plans" if day and choose_topic(words) in ("plans", "work_or_study") else None
            saved = store.save(words, words, words, asked_to_remember=True, conversation_had_crisis=self._conversation.had_crisis, topic=topic, event_date=day, recent=recent)
        lines = [f"Saved.\n{_list([saved])}"]
        if saved.topic == "unsure":
            lines.append(f"I'm not sure how personal this is, so I won't use it in replies. If it's fine to use, type: /memory use {saved.memory_id}")
        elif saved.topic == "health" and saved.expires_at:
            lines.append(f"To keep it longer, type: /memory keep {saved.memory_id}")
        return "\n".join(lines)

    def _keep(self, number: int) -> str:
        if not self._path.exists():
            return NOTHING_SAVED
        with MemoryStore(self._path) as store:
            memory = store.keep(number)
        return f"I'll keep it until you delete it.\n{_list([memory])}" if memory else f"There is no memory {number}."

    def _use(self, number: int) -> str:
        if not self._path.exists():
            return NOTHING_SAVED
        with MemoryStore(self._path) as store:
            memory, changed = store.get(number), store.mark_as_ordinary(number)
        if changed:
            return f"Thanks. I may use it when it fits what you say.\n{_list([changed])}"
        return "I only change facts I was unsure about, so I left that one as it is." if memory else f"There is no memory {number}."

    def _show(self) -> str:
        if not self._path.exists():
            return f"{NOTHING_SAVED} Memory is off.\n\n{CHOICES}"
        with MemoryStore(self._path) as store:
            memories = store.all()
            state = f"Memory is {'on' if store.is_on else 'off'}."
        return f"{_list(memories) if memories else NOTHING_SAVED}\n\n{state}\n\n{CHOICES}"

    def _switch(self, on: bool) -> str:
        if not on and not self._path.exists():
            return "Memory is already off."
        with MemoryStore(self._path) as store:
            store.switch(on)
            how_many = len(store.all())
        if on:
            return ("Memory is on.\n"
                    "- Facts are kept in a file on this computer. The file is not encrypted.\n"
                    "- Only what you ask Baymax to remember is saved: type \"remember this\" or \"remember that ...\"\n"
                    "- Up to two ordinary facts that match your message go to Google Gemini with it, so replies can use them.\n"
                    "- A health note you saved also goes there, but only after you bring the subject up again.\n"
                    "- Saved facts about breakups or someone's death are never sent, and nothing from a crisis is saved.")
        kept = f" {how_many} saved {'fact is' if how_many == 1 else 'facts are'} still on this computer. /forget everything deletes them." if how_many else ""
        return f"Memory is off. Baymax won't save or use any memories.{kept}"

    def _edit(self, number: int, new_text: str) -> str:
        if not self._path.exists():
            return NOTHING_SAVED
        with MemoryStore(self._path) as store:
            old = store.get(number)
            new = store.correct(number, new_text)
        if new is None:
            return f"There is no memory {number}."
        self._conversation.forget_turns(lambda text: mentions_fact(old, text))
        return f"Corrected. The old version is gone.\n{_list([new])}"

    def _forget(self, number: int) -> str:
        if not self._path.exists():
            return NOTHING_SAVED
        with MemoryStore(self._path) as store:
            memory = store.get(number)
            if memory is None:
                return f"There is no memory {number}."
            store.forget(number)
        self._conversation.forget_turns(lambda text: mentions_fact(memory, text))
        return f"Memory {number} is deleted, and removed from this conversation. Text already sent to Google and copies you exported can't be reached from here."

    def _forget_everything(self, confirmed: bool) -> str:
        if not self._path.exists():
            return NOTHING_SAVED
        with MemoryStore(self._path) as store:
            how_many = len(store.all())
            if not confirmed:
                return f"This deletes {how_many} saved {'fact' if how_many == 1 else 'facts'} and any check-ins, and clears this conversation. It can't be undone.\nTo go ahead, type: /forget everything yes"
            store.forget_everything()
        self._conversation.forget_turns(lambda text: True)
        return "Everything is deleted, and this conversation is cleared. Text already sent to Google and copies you exported can't be reached from here."

    def _offer_to_forget(self, subject: str) -> str:
        found = []
        if self._path.exists():
            with MemoryStore(self._path) as store:
                found = store.matching(subject)
        if not found:
            return "I have nothing saved about that. What you said in this conversation goes when you close Baymax."
        return f"{_list(found)}\n\nTo delete one, type /forget and its number, such as: /forget {found[0].memory_id}"

    def _export(self, folder_name: str) -> str:
        if not self._path.exists():
            return NOTHING_SAVED
        folder = Path(folder_name).expanduser()
        if not folder.is_absolute() or not folder.is_dir():
            return "Please give the full path of a folder that exists."
        if folder.resolve().is_relative_to(PROJECT_FOLDER):
            return "Please choose a folder outside the BayMax project, because the project is public."
        with MemoryStore(self._path) as store:
            memories = store.all()
        if not memories:
            return NOTHING_SAVED
        file = folder / f"baymax_memory_{date.today().isoformat()}.txt"
        try:
            with file.open("x", encoding="utf-8") as copy:
                copy.write(_list(memories) + "\n")
        except FileExistsError:
            return f"There is already a file called {file.name} in that folder, so I left it alone."
        return f"Saved a readable copy to {file}. It is not encrypted, and deleting memories here does not change it."


def _list(memories: list[Memory]) -> str:
    lines = []
    for memory in memories:
        saved_on = datetime.fromisoformat(memory.recorded_at).astimezone().date().isoformat()
        if memory.expires_at:
            saved_on += f", kept until {datetime.fromisoformat(memory.expires_at).astimezone().date().isoformat()}"
        rule = {"unsure": "; never used in replies"}.get(memory.topic, "; Baymax never raises this first" if memory.is_protected else "")
        lines.append(f"{memory.memory_id:>4}  {memory.fact_text}\n      [{memory.topic.replace('_', ' ')}, saved {saved_on}{rule}]")
        if memory.their_words != memory.fact_text:
            lines.append(f"      You said: \"{memory.their_words}\"")
    return "\n".join(lines)
