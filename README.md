# BAYMAXZ

A calm, voice-first desktop companion for everyday well-being, inspired by Baymaxz from *Big Hero 6*. A personal, non-commercial learning project.

**BAYMAXZ is not a medical provider.** It does not diagnose, prescribe or handle emergencies. In an emergency, call your local emergency number.

**Status:** Phase 4. You can type to Baymaxz in the terminal, or talk with `/talk`. Baymaxz speaks his replies aloud. Full back-and-forth voice conversation comes in Phase 5.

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

```powershell
.\.venv\Scripts\python.exe -m baymaxz
```

Baymaxz speaks each reply aloud in a calm voice. The text of each spoken reply is sent to Microsoft's voice service (edge-tts), and he tells you so when you start. Type `/speak off` to stop, or `/speak on` to start again. Set `BAYMAXZ_SPEAK_REPLIES=off` in `.env` to start silent. `BAYMAXZ_VOICE`, `BAYMAXZ_VOICE_RATE` (e.g. `-15%`) and `BAYMAXZ_VOICE_VOLUME` (e.g. `+5%`) change the voice.

Type `/talk`, then speak. Press Enter when you have finished, and Baymaxz shows what it heard before replying. Speech is turned into text on this computer, the first time after a download of a few hundred megabytes (the `small` model). No audio is kept. Set `BAYMAXZ_WHISPER_MODEL` in `.env` to `base` for a faster, less accurate model.

Type `/help` for your help contacts and `/quit` to leave. Add `--show-source` to see where each reply came from, its response mode, and which reviewed knowledge notes were offered.

Messages go to Google Gemini unless the local safety check handles them, and people may review free-tier content. Leave out names and private details.

Memory is off until you type `/memory on`. Then type `remember this` to save the last thing you said, or `remember that ...`. `ask me about my interview on Friday` or `check in with me tomorrow` makes Baymaxz ask once, when you next open him from that day. You can also ask in your own words. Look for `[Saved: ...]`: without that line, nothing was saved. `/memory` shows what is saved and every command. Saving happens on this computer; matching facts are sent to Gemini with later messages.

## Test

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
