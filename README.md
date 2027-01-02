# BAYMAXZ

A calm, voice-first desktop companion for everyday well-being, inspired by Baymaxz from *Big Hero 6*. A personal, non-commercial learning project.

**BAYMAXZ is not a medical provider.** It does not diagnose, prescribe or handle emergencies. In an emergency, call your local emergency number.

**Status:** Phase 6. You can type to Baymaxz, talk with `/talk` or `/conversation`, and hear his replies aloud. He also checks in on his own, in the morning and the evening. Phases 7 to 9 are still to come.

## Set up (Windows PowerShell, with [uv](https://docs.astral.sh/uv/) installed)

```powershell
uv venv --seed --python 3.12 .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

Add your personal Gemini key to `.env`. Git ignores that file.

## Verify

```powershell
.\.venv\Scripts\python.exe verify_environment.py
```

Add `--test-gemini-key` to check the key with Google. This only asks for the list of models; it sends no conversation or health data.

## Talk to Baymaxz

In Command Prompt or PowerShell, from the project folder:

```
baymaxz.cmd
```

The `baymaxz.cmd` and `baymaxz.ps1` launchers always use the project's virtual environment, so a plain `python` on your PATH (which lacks the dependencies) cannot get in the way. The long form still works if you prefer it:

```powershell
.\.venv\Scripts\python.exe -m baymaxz
```

Baymaxz speaks each reply aloud in a calm voice. The text of each spoken reply is sent to Microsoft's voice service (edge-tts), and he tells you so when you start. Type `/speak off` to stop, or `/speak on` to start again. Set `BAYMAXZ_SPEAK_REPLIES=off` in `.env` to start silent. `BAYMAXZ_VOICE`, `BAYMAXZ_VOICE_RATE` (e.g. `-15%`) and `BAYMAXZ_VOICE_VOLUME` (e.g. `+5%`) change the voice.

Type `/conversation` to talk back and forth: Baymaxz listens, answers aloud, and listens again when you pause. Press Space to go back to typing, or say goodbye to leave. Speak while he is talking and he stops and listens to you, carrying on from the words you began with; `BAYMAXZ_BARGE_IN=off` turns that off. Headphones work best, because speakers can be heard by the microphone and stop him by mistake.

Type `/talk`, then speak. Press Enter when you have finished, and Baymaxz shows what it heard before replying. `/talk` does not let you interrupt him; only `/conversation` does. Speech is turned into text on this computer, the first time after a download of a few hundred megabytes (the `small` model). No audio is kept. Set `BAYMAXZ_WHISPER_MODEL` in `.env` to `base` for a faster, less accurate model.

Daily check-ins are **off by default**. Set `BAYMAXZ_DAILY_ON=on` in `.env` to turn them on from the start, or type `/daily on` while the program is running. When on, Baymaxz asks how you are, on a scale of 1 to 10, and about water or pain, at 08:30 and 20:30, while the program is open. He does not store your answers as health records; they are only part of the chat. `/snooze 30` asks again in 30 minutes, and `/daily off` stops them. Setting the times and quiet hours in `.env` (`BAYMAXZ_MORNING_CHECK_IN`, `BAYMAXZ_EVENING_CHECK_IN`, `BAYMAXZ_QUIET_HOURS`) is parked until the desktop window is ready.

Type `/help` for your help contacts and `/quit` to leave. Add `--show-source` to see where each reply came from, its response mode, and which reviewed knowledge notes were offered.

Messages go to Google Gemini unless the local safety check handles them, and people may review free-tier content. Leave out names and private details.

Health logging is **off** until you turn it on, and is never started silently. If you mention something physical across more than one day, Baymaxz asks **once**, warmly, whether you'd like a small private log — you can answer in plain words ("sure", "not now", "never ask"). You can also just say "start health logging" or "stop health logging" instead of typing a command; turning it off never deletes what's saved. Until you agree, nothing is logged and nothing is backfilled. When on, pain you mention and the mood you give at a morning check-in are kept on this computer in a separate file, **never sent to Gemini** (unlike conversation text). If pain builds across several days, Baymaxz suggests seeing a doctor. `/health` shows the log, `/health export <folder>` writes CSV copies, and deleting is two-step so nothing is erased by accident: `/health delete` asks first, then `/health delete yes` (or saying "yes, delete it") erases it. Deleting clears the whole health log **and** any health notes kept in general memory, says so before it confirms, and never changes whether logging is on or off. You can also track habits (`/health habit add <name>`, `/health habit done <name>`, `/health habit stop <name>`, `/health habits`) and keep free-text notes (`/health note <text>`, `/health notes`); like the rest of the health log these stay on this computer, are never sent to Gemini, and Baymaxz never brings them up on his own. Baymaxz never comments on mood trends; your mood is yours to see in the log.

Memory is off until you type `/memory on`. Then type `remember this` to save the last thing you said, or `remember that ...`. `ask me about my interview on Friday` or `check in with me tomorrow` makes Baymaxz ask once, when you next open him from that day. You can also ask in your own words. Look for `[Saved: ...]`: without that line, nothing was saved. `/memory` shows what is saved and every command. Saving happens on this computer; matching **ordinary** facts are sent to Gemini with later messages. **Health is never sent to Gemini** — if you ask Baymaxz to remember something about your body or symptoms, it goes into your private health log (he'll offer to turn logging on if it's off), not into the facts memory.

## Test

Run the offline tests with the launcher, which uses the project's virtual environment (never a global `python`, which lacks the dependencies and makes every test fail to import):

```
run-tests.cmd
```

Use `run-tests.ps1` in PowerShell, and add a module name to run only that, e.g. `run-tests.cmd tests.test_routines`. The long form, and the live checks that reach Gemini, are:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -t .
.\.venv\Scripts\python.exe -m evals.run
.\.venv\Scripts\python.exe -m tests.live_gemini_check
.\.venv\Scripts\python.exe -m tests.live_scenarios
.\.venv\Scripts\python.exe -m tests.scenarios.live_loneliness
```

The first takes under a second and sends nothing. The others send invented messages to Gemini and take one to four minutes; run one at a time, because of the free limit.
`evals.run` writes the full replies to [evals/reading_log.md](evals/reading_log.md). Read them: the checks cannot judge everything.

## Documents

- [DESIGN.md](DESIGN.md): personality, system prompt, privacy and decisions
- [baymaxz/soul/SOUL.md](baymaxz/soul/SOUL.md) and [baymaxz/soul/VOICE.md](baymaxz/soul/VOICE.md): who Baymaxz is and how he speaks. Edit them, then restart Baymaxz
- [docs/RESPONSE_MODES.md](docs/RESPONSE_MODES.md): the seven kinds of moment and how Baymaxz answers each
- [baymaxz/situations/loneliness.md](baymaxz/situations/loneliness.md): how Baymaxz responds to loneliness
- [docs/SAFETY_AND_ESCALATION.md](docs/SAFETY_AND_ESCALATION.md): when Baymaxz points to real help
- [docs/TRUSTED_SOURCES.md](docs/TRUSTED_SOURCES.md): sources behind the design, and their limits
- [docs/KNOWLEDGE_ARCHITECTURE.md](docs/KNOWLEDGE_ARCHITECTURE.md): what Baymaxz knows, how it is checked, and how it can grow
- [docs/WISDOM_SOURCES.md](docs/WISDOM_SOURCES.md): books and thinkers Baymaxz may draw ideas from
- [docs/PHASE2_MEMORY_PLAN.md](docs/PHASE2_MEMORY_PLAN.md): how Baymaxz's memory works, and what is built so far
- [docs/MEMORY_SCHEMA.md](docs/MEMORY_SCHEMA.md): proposed local database
- [research/](research/README.md): how we approached problems, what we learned, and eval results over time
- [baymaxz_plan.html](baymaxz_plan.html): ten-phase roadmap (open in a browser)
