# BAYMAX

A calm, voice-first desktop companion for everyday well-being, inspired by Baymax from *Big Hero 6*. A personal, non-commercial learning project.

**BAYMAX is not a medical provider.** It does not diagnose, prescribe or handle emergencies. In an emergency, call your local emergency number.

**Status:** Phase 0 (design and setup). There is no companion to talk to yet.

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

## Documents

- [DESIGN.md](DESIGN.md): personality, system prompt, privacy and decisions
- [docs/SAFETY_AND_ESCALATION.md](docs/SAFETY_AND_ESCALATION.md): when Baymax points to real help
- [docs/TRUSTED_SOURCES.md](docs/TRUSTED_SOURCES.md): sources behind the design, and their limits
- [docs/MEMORY_SCHEMA.md](docs/MEMORY_SCHEMA.md): proposed local database
- [baymax_plan.html](baymax_plan.html): ten-phase roadmap (open in a browser)
