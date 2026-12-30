"""Talk to Baymaxz in the terminal: python -m baymaxz"""

import argparse
import sys
import textwrap

from baymaxz.conversation import Conversation
from baymaxz.gemini_brain import GeminiBrain
from baymaxz.memory import SavedMemory
from baymaxz.memory_commands import MemoryCommands
from baymaxz.settings import load_settings
from baymaxz.voice_input import VoiceInput, listen
from baymaxz.voice_output import PRIVACY_NOTE, SPEAK_OFF_NOTE, SPEAK_ON_NOTE, VoiceOutput

GOODBYES = {"/quit", "/exit", "quit", "exit", "bye", "goodbye", "bye baymaxz", "goodbye baymaxz", "good night", "goodnight"}


def say(text: str) -> None:
    paragraphs = f"Baymaxz: {text}".split("\n\n")
    wrapped = [textwrap.fill(paragraph, width=90, initial_indent="" if first else "        ", subsequent_indent="        ")
               for first, paragraph in ((index == 0, paragraph) for index, paragraph in enumerate(paragraphs))]
    print("\n\n".join(wrapped))



def _speak(voice_out: VoiceOutput, text: str) -> None:
    problem = voice_out.speak(text)
    if problem:
        print(f"        [{problem}]")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m baymaxz", description="Talk to Baymaxz in the terminal.")
    parser.add_argument("--show-source", action="store_true", help="show where each reply came from and which mode it used")
    show_source = parser.parse_args().show_source
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    settings = load_settings()
    help_details = f"[Help: emergency {settings.emergency_contact} | support {settings.crisis_contact}]"
    conversation = Conversation(settings, GeminiBrain(settings), SavedMemory())
    memory_commands = MemoryCommands(conversation)
    voice = VoiceInput(settings.whisper_model)
    voice_out = VoiceOutput(settings.voice_name, settings.voice_rate, settings.voice_volume, on=settings.speak_replies)

    print("Baymaxz is a wellbeing companion, not a medical provider. It can miss an emergency.")
    print("What you type is sent to Google Gemini, except messages its local safety check handles.")
    print("On Gemini's free tier, people may review it, so leave out names and private details.")
    print("Speech is turned into text on this computer. Only the words are sent, and no audio is kept.")
    if voice_out.on:
        print(PRIVACY_NOTE)
    print(memory_commands.status())
    print("Type /help for help contacts, /talk to speak, /speak off to stop spoken replies, /memory for what is saved, or /quit to leave.")
    if settings.missing_help_settings:
        print(f"\nWARNING: please add {' and '.join(settings.missing_help_settings)} to .env.")
    if settings.emergency_number_looks_personal:
        print("\nWARNING: BAYMAXZ_EMERGENCY_NUMBER in .env looks like a personal phone number, so Baymaxz will say")
        print("\"your local emergency number\" instead. Please correct it.")
    print()
    greeting = conversation.greet()
    say(greeting)
    _speak(voice_out, greeting)

    while True:
        try:
            message = input("\nYou:    ").strip()
        except (EOFError, KeyboardInterrupt):
            message = "/quit"
            print()
        if not message:
            continue
        if message.lower() == "/help":
            print(help_details)
            continue
        if message.lower() == "/talk":
            message = listen(voice, input_fn=input)  # the words heard, then handled exactly like typed text
            if not message:
                continue
        if message.lower() in ("/speak on", "/speak off"):
            voice_out.on = message.lower() == "/speak on"
            print(SPEAK_ON_NOTE if voice_out.on else SPEAK_OFF_NOTE)
            continue
        if message.lower().rstrip(".!") in GOODBYES:
            if conversation.urgent_help_needed:
                print(help_details)
                say("Please don't stay alone with this. Help is there whenever you're ready.")
            else:
                say("Goodbye for now. Take care of yourself.")
            return
        answer = memory_commands.answer(message)
        if answer is not None:
            print(answer)
            continue
        reply = conversation.respond(message)
        say(reply.text)
        _speak(voice_out, reply.text)
        for note in reply.saved_notes:
            print(f"        [Your saved note, not sent to Gemini: {note}]")
        if reply.memory_line:
            print(f"        {reply.memory_line}")
        if reply.offer_to_remember:
            print("        [Type \"remember this\" and I'll keep what you just said for 14 days, so I can ask about it if you bring it up again.]")
        if reply.show_help_details:
            print(help_details)
        if show_source:
            offered = f"; mode: {reply.mode}" if reply.mode else ""
            if reply.situation:
                offered += f"; situation file: {reply.situation}"
            elif reply.source == "Gemini":
                offered += f"; reviewed notes offered: {', '.join(reply.notes_offered)}" if reply.notes_offered else "; no reviewed notes, so any facts are Gemini's general knowledge"
            if reply.facts_offered:
                offered += f"; saved facts sent: {' | '.join(reply.facts_offered)}"
            print(f"        ({reply.source}{offered})")


if __name__ == "__main__":
    main()
