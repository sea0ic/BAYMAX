"""Talk to Baymaxz in the terminal: python -m baymaxz"""

import argparse
import sys
import textwrap
from datetime import datetime

from baymaxz.conversation import Conversation
from baymaxz.gemini_brain import GeminiBrain
from baymaxz.memory import SavedMemory
from baymaxz.memory_commands import MemoryCommands
from baymaxz.routines import DEFAULT_EVENING, DEFAULT_MORNING, DEFAULT_SNOOZE_MINUTES, Routines, parse_clock, parse_quiet_hours
from baymaxz.health_consent import ConsentStore, consent_status_line, health_notes_phrase
from baymaxz.health_log import SavedHealth, read_scale
from baymaxz.local_safety_check import PAIN_WORD, normalise
from baymaxz.settings import load_settings
from baymaxz.voice_input import BackToTyping, VoiceInput, drain_keys, listen, listen_hands_free, space_pressed
from baymaxz.voice_output import PRIVACY_NOTE, SPEAK_OFF_NOTE, SPEAK_ON_NOTE, VoiceOutput

GOODBYES = {"/quit", "/exit", "quit", "exit", "bye", "goodbye", "bye baymaxz", "goodbye baymaxz", "good night", "goodnight"}
CONVERSATION_NOTE = ("Voice conversation is on. I listen, answer aloud, then listen again. Speak while I am talking to interrupt me. "
                     "Press Space to go back to typing, or say goodbye to leave.")
STOPPED_NOTE = "Stopped. You are back at the prompt. Baymaxz is still here."
CONVERSATION_OFF_NOTE = "Back to typing. Type /conversation to talk again."
INTERRUPTED_NOTE = "        [You interrupted me. Listening.]"
DAILY_ON_NOTE = "Daily check-ins are on."
DAILY_OFF_NOTE = "Daily check-ins are off. Type /daily on to start them again."
SNOOZE_NOTE = "Not now. I'll ask again in {minutes} minutes, if it is still within the time for that check-in."
SNOOZE_NONE_NOTE = "Nothing to snooze. Check-ins come at the times you set."
HEALTH_ON_NOTE = ("Health logging is on. Mood and pain you mention are kept on this computer only, never sent to Gemini. "
                  "If pain builds over several days, I'll suggest a doctor. Type /health to see the log, /health off to stop.")
HEALTH_OFF_NOTE = "Health logging is off. Anything already saved stays until you delete it with /health delete."
HEALTH_HELP_NOTE = ("Health commands: /health (see the log), /health on, /health off, /health never-ask, "
                    "/health habits, /health habit add <name>, /health habit done <name>, /health habit stop <name>, "
                    "/health note <text>, /health notes, /health export <folder>, "
                    "/health delete (then /health delete yes to confirm). "
                    "You can also just say things like \"start health logging\" or \"stop health logging\".")


def say(text: str) -> None:
    paragraphs = f"Baymaxz: {text}".split("\n\n")
    wrapped = [textwrap.fill(paragraph, width=90, initial_indent="" if first else "        ", subsequent_indent="        ")
               for first, paragraph in ((index == 0, paragraph) for index, paragraph in enumerate(paragraphs))]
    print("\n\n".join(wrapped))


def _speak(voice_out: VoiceOutput, text: str) -> None:
    problem = voice_out.speak(text)
    if problem:
        print(f"        [{problem}]")


class Session:
    """One run of the program: typed, spoken and scheduled messages all go through here."""

    def __init__(self, settings, show_source: bool):
        self.help_details = f"[Help: emergency {settings.emergency_contact} | support {settings.crisis_contact}]"
        self.show_source = show_source
        self.at_typing_prompt = False  # true while waiting at "You:", so a check-in can show the prompt again after it
        self.awaiting_morning_mood = False  # the next message answers a morning check-in, so a 1-10 in it is a mood score
        self.health = SavedHealth()
        self.consent = ConsentStore()
        self.conversation = Conversation(settings, GeminiBrain(settings), SavedMemory(), saved_health=self.health,
                                         consent=self.consent)
        self.memory_commands = MemoryCommands(self.conversation)
        self.voice = VoiceInput(settings.whisper_model)
        self.voice_out = VoiceOutput(settings.voice_name, settings.voice_rate, settings.voice_volume,
                                     on=settings.speak_replies, barge_in=settings.barge_in)
        self.routines = Routines(self.check_in, morning=parse_clock(settings.morning_check_in, DEFAULT_MORNING),
                                 evening=parse_clock(settings.evening_check_in, DEFAULT_EVENING),
                                 quiet=parse_quiet_hours(settings.quiet_hours), enabled=settings.daily_check_ins)

    def check_in(self, kind: str, prompt: str) -> None:
        """Called by the scheduler's thread: Baymaxz reaches out on his own."""
        print(f"\n        [{kind.capitalize()} check-in]")
        say(prompt)
        _speak(self.voice_out, prompt)
        if kind == "morning" and self.health.is_on:
            self.awaiting_morning_mood = True  # a 1-10 in the reply is this morning's mood
        if self.at_typing_prompt:
            print("\nYou:    ", end="", flush=True)

    def _health_command(self, message: str) -> str | None:
        """Handle a /health command. Returns the text to show, or None if this is not a health command."""
        lowered = message.lower().strip()
        if lowered in ("/health", "/health view"):
            return "\n".join([*self.health.summary(), "", consent_status_line(self.consent.state, self.health.is_on)])
        if lowered == "/health on":
            self.health.switch(True)
            self.consent.grant()
            return HEALTH_ON_NOTE
        if lowered == "/health off":
            self.health.switch(False)
            self.consent.note_logging_off()
            return HEALTH_OFF_NOTE
        if lowered in ("/health never-ask", "/health never ask"):
            self.consent.never_ask()
            return "Okay, I won't offer to start a health log again. You can still turn it on anytime with /health on."
        if lowered.startswith("/health export"):
            folder = message.split(maxsplit=2)[2].strip().strip('"') if len(message.split()) > 2 else ""
            if not folder:
                return "Tell me where to write it, for example: /health export C:\\Users\\you\\Documents\\baymaxz-health"
            written = self.health.export(folder)
            return f"Wrote your health log to {written}." if written else "I couldn't write the export. Check the folder and try again."
        if lowered in ("/health delete yes", "/health delete confirm"):
            removed = self.health.delete_all()
            removed_memories = self.conversation.forget_health_memories()  # health notes in general memory go too
            self.consent.clear_complaint_days()
            self.conversation.disarm_delete_confirmation()
            if removed is None:
                return "I couldn't open the health log, so nothing was deleted."
            kept = "on" if self.health.is_on else "off"
            phrase = health_notes_phrase(removed_memories)
            extra = f" and {phrase} from general memory" if phrase else ""
            return (f"Deleted {removed} health {'entry' if removed == 1 else 'entries'}{extra}. This can't be undone. "
                    f"Health logging is still {kept}.")
        if lowered == "/health delete":
            self.conversation.arm_delete_confirmation()  # so "yes, delete it" can also confirm
            kept = "on" if self.health.is_on else "off"
            phrase = health_notes_phrase(self.conversation.count_health_memories())
            extra = f" It will also erase {phrase} saved in your general memory." if phrase else ""
            return ("This will permanently erase your whole health log on this computer, and it can't be undone." + extra +
                    f" Health logging will stay {kept} either way. "
                    "To go ahead, type /health delete yes (or say \"yes, delete it\").")
        if lowered == "/health habits":
            return "\n".join(self.health.habits_summary())
        if lowered.startswith("/health habit"):
            return self._habit_command(message)
        if lowered == "/health notes":
            return "\n".join(self.health.notes_summary())
        if lowered.startswith("/health note"):
            parts = message.split(maxsplit=2)
            text = parts[2].strip() if len(parts) > 2 else ""
            if not text:
                return "Tell me the note, for example: /health note started a new medication today"
            return "Saved your note." if self.health.add_note(text) else \
                "I couldn't save that. Turn logging on with /health on first."
        if lowered.startswith("/health"):
            return HEALTH_HELP_NOTE
        return None

    def _habit_command(self, message: str) -> str:
        """Handle /health habit <add|done|stop> <name>. Assumes the message starts with '/health habit'."""
        parts = message.split(maxsplit=3)  # ["/health", "habit", "<verb>", "<name>"]
        verb = parts[2].lower() if len(parts) > 2 else ""
        name = parts[3].strip() if len(parts) > 3 else ""
        if verb == "add":
            if not name:
                return "Tell me the habit, for example: /health habit add morning walk"
            return f"Added the habit '{name}'." if self.health.add_habit(name) else \
                "I couldn't add that. Turn logging on with /health on first."
        if verb == "done":
            if not name:
                return "Tell me which habit, for example: /health habit done morning walk"
            return f"Marked '{name}' done for today." if self.health.mark_habit(name) else \
                "I couldn't record that. Turn logging on with /health on first."
        if verb == "stop":
            if not name:
                return "Tell me which habit, for example: /health habit stop morning walk"
            return f"Stopped tracking '{name}'. Its history stays until you delete it." if self.health.stop_habit(name) else \
                "I couldn't find a habit by that name."
        return HEALTH_HELP_NOTE

    def _capture_morning_mood(self, message: str) -> None:
        """Log a mood score from a morning check-in answer, if it has one and isn't about pain."""
        if not self.awaiting_morning_mood:
            return
        self.awaiting_morning_mood = False
        if PAIN_WORD.search(normalise(message)):  # a number beside pain is a pain score, handled elsewhere
            return
        score = read_scale(message)
        if score is not None:
            self.health.log_mood(score)

    def handle(self, message: str) -> bool:
        """Answer one message. Returns False when the person has said goodbye."""
        lowered = message.lower()
        if lowered == "/help":
            print(self.help_details)
            return True
        if lowered in ("/speak on", "/speak off"):
            self.voice_out.on = lowered == "/speak on"
            print(SPEAK_ON_NOTE if self.voice_out.on else SPEAK_OFF_NOTE)
            return True
        if lowered in ("/daily on", "/daily off"):
            self.routines.enabled = lowered == "/daily on"
            print(DAILY_ON_NOTE if self.routines.enabled else DAILY_OFF_NOTE)
            return True
        if lowered == "/snooze" or lowered.startswith("/snooze "):
            words = lowered.split()
            minutes = int(words[1]) if len(words) == 2 and words[1].isdigit() else DEFAULT_SNOOZE_MINUTES
            if self.routines.snooze(datetime.now().astimezone(), minutes):
                print(SNOOZE_NOTE.format(minutes=minutes))
            else:
                print(SNOOZE_NONE_NOTE)
            return True
        if lowered.startswith("/health"):
            print(self._health_command(message))
            return True
        if lowered.rstrip(".!") in GOODBYES:
            if self.conversation.urgent_help_needed:
                print(self.help_details)
                say("Please don't stay alone with this. Help is there whenever you're ready.")
            else:
                say("Goodbye for now. Take care of yourself.")
            return False
        answer = self.memory_commands.answer(message)
        if answer is not None:
            print(answer)
            return True
        self._capture_morning_mood(message)
        reply = self.conversation.respond(message)
        say(reply.text)
        _speak(self.voice_out, reply.text)
        for note in reply.saved_notes:
            print(f"        [Your saved note, not sent to Gemini: {note}]")
        if reply.memory_line:
            print(f"        {reply.memory_line}")
        if reply.offer_to_remember:
            print("        [Type \"remember this\" and I'll keep what you just said for 14 days, so I can ask about it if you bring it up again.]")
        if reply.show_help_details:
            print(self.help_details)
        if self.show_source:
            offered = f"; mode: {reply.mode}" if reply.mode else ""
            if reply.situation:
                offered += f"; situation file: {reply.situation}"
            elif reply.source == "Gemini":
                offered += f"; reviewed notes offered: {', '.join(reply.notes_offered)}" if reply.notes_offered else "; no reviewed notes, so any facts are Gemini's general knowledge"
            if reply.facts_offered:
                offered += f"; saved facts sent: {' | '.join(reply.facts_offered)}"
            print(f"        ({reply.source}{offered})")
        return True

    def conversation_mode(self) -> bool:
        """Hands-free: listen, answer aloud, listen again. Space goes back to typing. Returns False on goodbye."""
        print(CONVERSATION_NOTE)
        drain_keys()  # keys typed before this point must not stop the conversation at once
        self.voice_out.stop = space_pressed
        head: list = []  # the start of an interruption, so the words said over him are not lost
        try:
            while True:
                try:
                    heard = listen_hands_free(self.voice, head=head, stop=space_pressed)
                except BackToTyping:
                    print(CONVERSATION_OFF_NOTE)
                    return True
                head = []
                if not heard:
                    continue
                if not self.handle(heard):
                    return False  # goodbye ends the program, as it does when typed
                if self.voice_out.stopped:
                    print(CONVERSATION_OFF_NOTE)
                    return True
                drain_keys()  # keys pressed while he was thinking are not a reason to stop
                if self.voice_out.interrupted:
                    print(INTERRUPTED_NOTE)
                    head = list(self.voice_out.heard)
        finally:
            self.voice_out.stop = None


def run(session: Session, settings) -> None:
    print("Baymaxz is a wellbeing companion, not a medical provider. It can miss an emergency.")
    print("What you type is sent to Google Gemini, except messages its local safety check handles.")
    print("On Gemini's free tier, people may review it, so leave out names and private details.")
    print("Speech is turned into text on this computer. Only the words are sent, and no audio is kept.")
    if session.voice_out.on:
        print(PRIVACY_NOTE)
    print(session.memory_commands.status())
    print("Type /help for help contacts, /talk to speak once (no interrupting), /conversation to talk back and forth (you can interrupt him there), "
          "/speak off to stop spoken replies, /memory for what is saved, /health for the health log, or /quit to leave.")
    if session.health.is_on:
        print("Health logging is on: mood and pain stay on this computer, never sent to Gemini. /health shows it; /health off stops it.")
    if session.routines.enabled:
        print(f"Daily check-ins: morning {session.routines.morning:%H:%M}, evening {session.routines.evening:%H:%M}. "
              "/snooze 30 asks later, /daily off stops them, and none come during quiet hours.")
    if settings.missing_help_settings:
        print(f"\nWARNING: please add {' and '.join(settings.missing_help_settings)} to .env.")
    if settings.emergency_number_looks_personal:
        print("\nWARNING: BAYMAXZ_EMERGENCY_NUMBER in .env looks like a personal phone number, so Baymaxz will say")
        print("\"your local emergency number\" instead. Please correct it.")
    print()
    greeting = session.conversation.greet()
    say(greeting)
    _speak(session.voice_out, greeting)

    while True:
        try:
            session.at_typing_prompt = True
            message = input("\nYou:    ").strip()
        except (EOFError, KeyboardInterrupt):
            message = "/quit"
            print()
        finally:
            session.at_typing_prompt = False
        if not message:
            continue
        try:  # Ctrl+C while listening, speaking or thinking stops that step only: the program keeps running
            if message.lower() == "/talk":
                message = listen(session.voice, input_fn=input)  # the words heard, then handled exactly like typed text
                if not message:
                    continue
            elif message.lower() == "/conversation":
                if not session.conversation_mode():
                    return
                continue
            if not session.handle(message):
                return
        except KeyboardInterrupt:
            print()
            print(STOPPED_NOTE)


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m baymaxz", description="Talk to Baymaxz in the terminal.")
    parser.add_argument("--show-source", action="store_true", help="show where each reply came from and which mode it used")
    show_source = parser.parse_args().show_source
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    settings = load_settings()
    session = Session(settings, show_source)
    session.routines.start()
    try:
        run(session, settings)
    finally:
        session.routines.stop()


if __name__ == "__main__":
    main()
