# How we approached it

## The way we work

1. **Design before code.** Safety rules, personality and privacy were written down before the first chat program.
2. **Safety is separate from personality.** It has its own document, its own code and fixed replies, and it always wins.
3. **Try it, read the replies, name the exact fault.** "It sounds shallow" becomes "our rule rejects anything over 80 words".
4. **Fix the cause in the smallest place that can hold it:** a prompt line, a mode, a code check or a situation file.
5. **Turn the fault into a test or eval,** so it cannot return unnoticed.
6. **The owner decides what a good reply is.** Automatic checks only point at replies worth reading.

## The story so far

### 1. Foundations (27 December 2026)

- **Problem:** a companion that hears about health and feelings can do harm, and a free cloud model is not private.
- **Approach:** write the safety rules first. Choose Gemini's free tier knowingly, with the privacy cost recorded. Review sources before using them.
- **Result:** the design documents, and the rule that the safety document wins any disagreement.
- **Commits:** `21f3e19`, `986d398`, `9b8ae32`, `a96de4f`

### 2. First chat, with two safety layers

- **Problem:** people describe danger in endless ways, so word patterns miss a lot. A model alone is unpredictable and needs the internet.
- **Approach:** local patterns run first and use fixed replies. Gemini then labels every message that gets through, and a danger label also gets our fixed reply.
- **Result:** of 20 newly invented danger phrases, the local check caught 1 and Gemini's label caught the other 19.
- **Commit:** `e197e42`

### 3. From facilitator to friend

- **Problem:** Baymaxz kept asking "Do you want to talk, or have quiet company?" That hands work back to someone who is already struggling.
- **Approach:** join in without asking permission, and ban menus. Add a few reviewed ideas from philosophy.
- **What went wrong:** with thinkers listed in the prompt, replies recited them: "As Epictetus reminds us".
- **Commit:** `82c55a0`

### 4. From shallow to deep

- **Problem:** replies only repeated the feeling.
- **Cause:** our own rules, not the model. The code rejected anything over 80 words, held back perspective, and gave no knowledge to draw on.
- **Approach:** 22 reviewed notes, chosen on this computer to match each message. Private reasoning before the reply. A minimum length for serious topics.
- **What went wrong:** even first news got a small essay.
- **Commit:** `473b8cb`

### 5. Character and voice in their own files

- **Problem:** one long prompt mixed who Baymaxz is, how he speaks and what he must never do.
- **Approach:** `SOUL.md` for character, `VOICE.md` for speech, and a rules file that comes last and wins. Length follows the moment.
- **What went wrong:** the kind of moment was only a suggestion, so a joke, bad news and a fact could be handled alike.
- **Commit:** `154fa2f`

### 6. Loneliness is not a crisis

- **Problem:** lonely messages could trigger the crisis question.
- **Approach:** the owner decided that loneliness alone never does. It got its own situation file: ask why once, say it is normal, suggest one small step. Danger mentioned in the same message still gets the safety reply.
- **Commit:** `6c0d189`

### 7. One mode per reply, and evals (28 December 2026)

- **Problem:** the same style was used for very different moments, and we had no repeatable way to see whether a change helped.
- **Approach:** draft the modes, have the owner decide the open points, then build. Clear wording is decided by code; Gemini chooses only between the last three modes. Add evals with invented messages and a log of full replies.
- **Result:** the first recorded run. It showed the next problem clearly: invented details.
- **Commits:** `6a4ad11`, `cf7a223`, `b397f1e`

### 8. Stopping invented details

- **Problem:** Baymaxz said things nobody had told him: that a manager "enjoyed" a day off, or that exam trouble came from rereading notes.
- **First approach** (`ab661e0`): checks for guessed exam reasons, study habits and how a feeling began. The next run still invented details in new words.
- **Second approach** (not yet committed when this was written):
  - When someone asks why something keeps happening, ask what happens first. No cause, advice or notes yet.
  - When someone has said very little, aim for 20 to 60 words instead of 60 to 140.
  - No guesses about what other people wanted or felt, and no causes stated as fact.
  - A second, stricter judge for the scenarios where this matters most.
- **Result:** the exam conversation passed in the latest run. **Venting still fails**, see [EVAL_HISTORY.md](EVAL_HISTORY.md).

### 9. Venting: react to the act, then stop

- **Problem:** venting replies still guessed at motives, plans and consequences.
- **Cause:** the same as in step 8. One sentence from the person does not hold 20 to 60 words of reply.
- **Approach:** a shorter target, one reaction to the act itself, and checks as a backstop.
- **Result:** the checks work on recorded replies. The new instructions still need a live run, see [EVAL_HISTORY.md](EVAL_HISTORY.md).

### 10. Memory, step 1: the rules before the feature

- **Problem:** a companion that brings up a breakup or an illness uninvited does harm, and a word list cannot name every painful thing.
- **Approach:** build storage and the topic rule first, connected to nothing. Then try wording the patterns were not written for.
- **What went wrong:** the first version passed all its tests, but 24 of 27 new painful phrases were treated as ordinary, such as "I have lupus" and "We lost the baby".
- **Fix:** turn the default around. A fact must be recognised as ordinary; anything else is protected and never used in a reply.
- **Result:** none of the 27 is treated as ordinary now. Those phrases then helped shape the word lists, so only new ones can test it fairly. The cost is that some harmless facts, such as "I play chess", are never used.

### 11. Memory, step 2: the person's controls

- **Approach:** seeing, correcting and deleting memories came before Baymaxz can save any. Memory starts switched off.
- **Choices:** a mistyped command is never sent to Gemini. Danger typed inside a command still gets the safety reply. Deleting a fact also removes related messages from the current conversation.
- **What a test found:** "My sister paints" was treated as health, because the safety patterns match every word starting with "pain". Fixed for memory only; the safety code was left as it is.

### 12. Reading the sentence, not only the word

- **Problem:** "I painted 8 rooms" got the fixed reply for strong pain. "I'm sick of my job" was handled as a symptom.
- **Owner's idea:** evaluate the whole sentence instead of looking for single words.
- **Approach:** do that where a mistake is harmless, and keep words where it is not. Danger patterns still run first and offline. Clear symptoms still go to safety. Only unclear words are left to Gemini, which reads the whole conversation.
- **Result:** of 1,192 phrases in the test files, the danger check changed only for "paint". In 18 new phrases about real symptoms, none was treated as harmless: 12 go straight to safety, 5 to Gemini, and one ("been in agony since the fall") has no word the local check knows, as before.
- **Follow-up:** "cold shoulder from my boss" was still a symptom, because "cold" beside a body part counted as proof. It no longer does. "Agony" was added to the word check, so "in agony since the fall" now gets the severe pain reply.
- **Not known yet:** how well Gemini decides. Three eval scenarios are ready for when the limit resets.

### 13. Memory, step 3: facts in replies

- **Approach:** at most two matching ordinary facts go along with a message, each with its age. A protected fact the person raises is shown on screen, not sent.
- **Easy to miss:** when a draft is wrong, Gemini is told why. That explanation must not name the held-back subject, or the retry itself would leak it. It says only "brings up something they have not mentioned".
- **Contradictions found:** `SOUL.md` and `VOICE.md` told Gemini that only this conversation counts. Both now allow saved facts.
- **Search test:** 13 messages find the right fact first and 8 unrelated ones find nothing. Four known misses are written down, such as "my sibling" for "my sister". These examples were written by us, so real wording may do worse.
- **Not known yet:** how naturally Gemini uses the facts.

### 14. Memory, step 4: remembering yesterday

- **Problem:** the owner asked whether Baymaxz would know tomorrow what they said today about a sore leg or a bad day. Under the strict rules he would not: health notes were never sent, and "a bad day" had no word to match.
- **Owner's decision:** saved health notes may go to Gemini once raised again. Bring-your-own-key is the later answer for people who want stronger privacy.
- **Approach:** "remember this" saves the person's own words, without Gemini, so nothing can be invented. The offer appears beside the reply, not in it, because a "yes" to two questions would be unclear.
- **Kept strict:** breakups, bereavement and crisis.

### 15. Memory, step 5: check-ins

- **Problem:** Baymaxz cannot start a conversation, and a check-in may be about something painful.
- **Approach:** read the request on this computer, and ask in the greeting, which is also written here. An unclear day is asked about, never guessed.
- **Easy to miss:** the opening used to go to Gemini along with the first replies. For a protected subject it now says only that the opening was private.
- **Also easy to miss:** "worse" after a check-in about a knee names no symptom, so safety stays available for the first three messages, and a number after a check-in about pain counts as a pain score.
- **After a crisis:** only the day is kept, never the subject.
- **First live try** (29 December 2026): natural in five short conversations. "Worse than before", about a knee, was not followed by a question about symptoms.

### 16. He said he remembered, and nothing was saved

- **Problem** (reported by the owner, 29 December 2026): they asked Baymaxz to remember an interview. He never asked about it, but said he remembered. The memory file held nothing.
- **Cause:** "remember about my interview" did not fit the wording the commands knew, so it went to Gemini as ordinary talk. `SOUL.md` forbids promising to remember, but nothing checked it.
- **Fix:** more wordings are understood, and "remember about..." now means "ask me about it", next time if no day is given. After saving, he says whether he will ask. A reply that claims or promises to remember is sent back, and the sentence is removed if it stays.
- **Lesson:** the step 8 lesson again. A promise the program cannot keep needs a check in code, not only an instruction.

### 17. Requests to remember, in any wording

- **Problem:** step 16 added more sentence patterns, but "Tomorrow I have a second round so remember to ask me again" was still missed. Patterns for whole sentences never finish.
- **Owner's decision** (29 December 2026): Gemini may extract the request. Only this computer may save.
- **Approach:** Gemini names the subject and the day. The code then looks for a plain request in the message, finds those exact words in it, works out the day itself, and applies the usual rules. Doubt means not saved, and the person sees why.
- **Easy to miss:** "I don't like jazz" contains "like jazz". Words copied exactly can still reverse the meaning, so a "not" just before them stops the save.
- **The cost:** an unusual way of asking may still get `[Not saved: ...]`. That is annoying, but it is honest.
- **Not known yet:** how well Gemini extracts. The tests use a stand-in.

### 18. An interview he was asked to remember was never followed up

- **Problem** (reported by the owner, 30 December 2026): "I have an interview tomorrow. Please remember this and ask me how it went." Baymaxz did not ask about it after a restart. Memory had been off, so nothing was saved; with memory on, the saved fact had no date and no follow-up.
- **Cause, checked in code:** saving a fact and scheduling a follow-up were separate. An explicit follow-up was saved without its event date, so the plan question never applied. It was due on the event day, not after it, and the greeting said "How are things with that now?" instead of asking how it went. Check-ins were deleted when handed over, so nothing recorded whether they were answered.
- **Fix:** the schema is now version 2, with a migration that keeps every row. A follow-up has a status (pending, presented, completed) and a purpose (check-in or how it went). An explicit "ask me how it went" after an event is due the day after the event, and the event date is kept. The greeting asks how it went. Presented follow-ups are never asked again. "Not now" moves one to tomorrow. An answer completes it. A safety reply leaves it presented.
- **Also added:** a plain "remember this" with no follow-up now asks whether to follow up, and a yes or no on the next message is the answer.
- **Easy to miss:** the event's day can be in the message even when Gemini leaves its "when" field empty. The code counts it.
- **Kept as it was:** the owner's decision that a dated plan is asked about once after its day, with no request needed. This conflicts with "save the event and do not schedule a follow-up" in the brief, so it needs the owner's decision.
- **Not changed:** the greeting does not ask "how are you?" first when a follow-up is due. The example in the brief does, so this needs a decision too.
- **Tests:** 303 offline tests pass, including 22 for restarts that use a real file, and a migration test from version 1.

### 19. "Make sure you ask me how it went" was not understood

- **Problem** (manual test, 30 December 2026): "I have an important presentation next week. Make sure you ask me how it went when we talk again." Nothing was saved and no follow-up was made.
- **Where it failed, checked with one live Gemini call:** Gemini read the message correctly (a check-in, the event "presentation", the day "next week", and a request for an outcome). Python then refused it: the request had to match a fixed list of phrasings, and "make sure you ask me" was not on it. The result was "[Not saved: I wasn't sure you were asking me to]".
- **Fix:** Gemini now copies the request words, and says whether the person wants to hear how it went. The code checks that the words really are in the message, that they contain a verb such as ask, check or remind, that they are addressed to Baymaxz, and that they are not reported speech, negated, or about a third person ("my teacher will ask me"). No list of sentences.
- **Also fixed:** the subject is now the whole event sentence, not just its name. A follow-up with no day of its own is asked the day after the event it names. A request with no day at all is not moved (an earlier version moved it a day).
- **Kept:** "tomorrow I have a second round, so remember to ask me again" still asks on the named day. Only a request to hear how it went moves the day.
- **Tests:** 13 new tests in `tests/test_natural_follow_ups.py` cover nine wordings, reported speech, negation, invented words, and a third person. 316 offline tests pass. Live, two of the wordings were checked with Gemini and both were saved with the right dates.
- **Also added:** `/memory list` is the same as `/memory`. An unknown command now suggests the closest valid one ("Did you mean /memory?") and still lists all of them.
- **Not known:** how Gemini reads a very different wording. Each new wording should be tried once live.

### 20. The project was renamed from Baymax to Baymaxz

- **Problem** (owner's decision, 30 December 2026): "Baymax" is a Disney character, so the project was renamed "Baymaxz" with a Z.
- **Done:** every text file now uses Baymaxz, BAYMAXZ or BayMaxz in the form it had. The `baymax/` package is now `baymaxz/`, and `baymax_plan.html` is now `baymaxz_plan.html`. The outer folder name (`BayMax`) was not changed, because the virtual environment and the Claude memory folder point at it.
- **Checked:** no old name remains in the repository, and 316 offline tests pass.
- **Not yet done:** the `.git` history still holds the old name. Nothing was committed or pushed.

### 21. Phase 3: talking instead of typing

- **Built** (30 December 2026): `/talk` records from the default microphone while you speak, stops when you press Enter (push-to-talk), turns the audio into text with `faster-whisper` on this computer, shows "[I heard: ...]", then handles the words exactly as typed text. The audio is kept in memory only and is never saved or sent.
- **Decisions, for the owner to change:** push-to-talk by Enter rather than a wake word, because a wake word would listen all the time. The model is `small` at int8 (set with `BAYMAXZ_WHISPER_MODEL`). The heard words are sent at once, without a confirm step, so a wrong transcript is shown but can already have been sent. A confirm step would be safer if mishearing turns out to be common.
- **Tested:** 11 offline tests (`tests/test_voice_input.py`) use stand-ins for the microphone and the model. A real check with a spoken sentence from the Windows voice gave the exact text, on the first run after a download of about 1 minute, and about 12 seconds on a warm run. The 12 seconds is too slow for the natural conversation Phase 5 wants, so speed needs work there.
- **Not tested:** a live microphone recording by the owner, and speech with background noise, accents or a cold.

### 22. Phase 4: Baymaxz speaks

- **Built** (30 December 2026): each reply is read aloud with `edge-tts` in the voice `en-GB-SoniaNeural`, slightly slower than normal (`-10%`), after a short pause so the first word is not clipped. `/speak on` and `/speak off` switch it, and `.env` sets the voice, speed, volume and whether it starts on.
- **Privacy:** the text of each spoken reply goes to Microsoft, as DESIGN.md, section 5 already records. The program says so once at the start, and says so when it is on. The audio is played and not saved. Saved notes the person raised are never spoken, because they are not part of the reply.
- **Decisions, for the owner to change:** the voice waits until the speech is finished before you can type again. Interrupting it is Phase 5. Speech is decoded with `soundfile`, which needs no separate ffmpeg install.
- **Tested:** 9 offline tests (`tests/test_voice_output.py`) cover the settings sent, the pause, off, empty text, a failed connection, an empty answer and bad settings. A live check made a real voice sample, decoded it and passed it to the player (stubbed), with no error.
- **Not tested:** hearing it through the speakers, and a long reply's timing.

### 23. Phase 5: a talking loop

- **Built** (30 December 2026): `/conversation` listens until a pause of one second, answers aloud, and listens again. Speaking while he talks stops him, after he has been speaking for 0.8 seconds and the voice has been loud for 0.4 seconds. Space goes back to typing (Ctrl+C does not, because Command Prompt closes on it). When you interrupt him, the words you began with are kept and he listens straight away. Typed and spoken messages go through one handler (`Session.handle` in `baymaxz/__main__.py`).
- **Latency:** the speech model now uses beam size 1. On the sample, `small` took about 7 seconds with beam size 5 and about 3.5 to 5 seconds with beam size 1, with the same words. The reply itself still waits for Gemini and the voice service, so the whole turn is not yet measured.
- **Decisions, for the owner to change:** the thresholds (0.02 to hear speech, 0.08 to interrupt) are guesses that have not been tuned with a real voice. Interrupting needs headphones to be reliable. Words said while he was speaking are not kept: the rest of the sentence is heard, but its start is lost.
- **Tested:** 11 offline tests in the two voice files, covering the pause rule, the maximum length, barge-in with fake speakers, and a microphone that fails. Live: the real microphone waited 15 seconds in silence and returned nothing, as designed. Not tested live: a real interruption.

### 24. Phase 6: check-ins on Baymaxz's own initiative

- **Built** (30 December 2026): a morning and an evening check-in, at times set in `.env`, asked while the program is open (APScheduler checks once a minute). Each happens once a day, within three hours of its time, and never in quiet hours. `/snooze` brings back the one just asked. `/daily off` and `/daily on` switch them.
- **Decision, following the on-hold rule:** the check-ins ask about mood, water and pain, but their answers are not stored as health records. This keeps `docs/MEMORY_SCHEMA.md` true. Storing the answers, for trends, is Phase 7 and needs the owner's decision first.
- **Limit:** Baymaxz reaches out only while the program is open. Reaching out when it is closed needs a background service, which is part of Phase 9.
- **Tested:** 19 offline tests with fixed times cover the due times, windows, quiet hours, once a day, snoozing and disabling. A live run started and stopped the scheduler without error. Not tested live: a check-in arriving while you are typing.

### 25. "All the tests failed" was the wrong Python, not the tests

- **Problem** (owner's report, 30 December 2026): every test failed. Reproduced: a plain `python` on this PC runs a global Python 3.14 at `AppData\Local\Python\pythoncore-3.14-64`, which does not have the project's dependencies. Most test modules then fail to import (`dotenv`, `soundfile`, `sounddevice`), so a whole-suite run reports a wall of import errors and almost nothing actually runs. With `.venv\Scripts\python.exe`, all 382 tests pass.
- **Fix:** launchers that always use the virtual environment, so a stray global `python` cannot be used by mistake: `run-tests.cmd` / `run-tests.ps1` for the tests, `baymaxz.cmd` / `baymaxz.ps1` for the app. No test or app code changed, because nothing there was wrong.
- **Two Windows details the launchers handle:** the project folder has a space in its path, so paths are quoted and the scripts `cd` to their own folder first. `unittest` writes its progress dots and the final `OK` to stderr; PowerShell would show that as red "errors" (and, under `-ErrorActionPreference Stop`, treat a pass as a failure), so `run-tests.ps1` converts those lines to plain text and reports python's real exit code. `baymaxz.ps1` runs without a pipe, so typing to Baymaxz still works.
- **Checked:** `run-tests.cmd` and `run-tests.ps1` both end in `Ran 382 tests ... OK` with exit code 0; `baymaxz.cmd`/`.ps1` start the app and `/quit` leaves cleanly.

### 26. Phase 7: a local health log, with the hold lifted

- **Decision reversed** (owner, 30 December 2026): health logging and trends, put on hold on 28 December (see [PHASE2_MEMORY_PLAN.md](../docs/PHASE2_MEMORY_PLAN.md) question 1), were chosen to be built. The owner picked "full logging + trend view" when asked.
- **Built:** [baymaxz/health_log.py](../baymaxz/health_log.py) stores mood, water, sleep and pain in a **separate file** (`baymaxz_health.sqlite3`), opt-in (off until `/health on`), never sent to Gemini. `/health` shows the log, `/health export <folder>` writes CSVs, `/health delete` erases it. Pain scores are logged during a conversation; a cross-day pain pattern (SAFETY section 6) now nudges toward a doctor across days, not only within one conversation. A morning check-in answer with a 1-10 is logged as mood.
- **How the topic rule is kept** (the reason for the original hold): mood is stored and shown to the person in their own log, but Baymaxz never says a mood trend such as "you've felt low three days". The only trend he speaks is a pain trend, and only as a doctor nudge, which is a safety action, not a topic remark. The nudge is enforced in `conversation.py` after the existing crisis, red-flag and high-pain checks, so it can never override them.
- **Privacy:** separate file so "delete all health data" is one action; `secure_delete` on; path kept outside the public repo; health data is never put in a Gemini prompt.
- **Tested:** 38 new offline tests (`test_health_log.py`, `test_health_in_conversation.py`, `test_health_commands.py`): the store and its range checks, both section-6 trend rules, the doctor nudge never overriding a crisis or red flag, the `/health` commands, and mood capture (and that a number beside a pain word is not taken as mood). All 420 offline tests pass. A live CLI run logged a knee pain of 6, showed it in `/health`, and deleted it.
- **Not built yet (at the time):** water and sleep amounts are not captured from free text (an amount can't be read reliably, and guessing one would fabricate health data), and the `habits`/`free_text_notes` tables. A trend view in the desktop window waits for Phase 8. (The `habits`/`free_text_notes` tables were built on 2 January 2027 — see section 28.)

### 27. De-nagging the doctor nudge (1 January 2027)

- **Problem:** the cross-day pain trend nudges toward a doctor, but nothing stopped it repeating that nudge day after day once the person had already said no. Being nagged is the opposite of care.
- **Approach:** record a decline on this computer, then keep only the cross-day *trend* nudge quiet for a week (`DE_NAG_DAYS`). The health schema is now version 2, with a migration that keeps every row and adds one `doctor_nudge_declines` table. A decline is read only in the message straight after Baymaxz suggested a doctor, so a plain "no" is safe to treat as declining; when unsure, nothing is recorded and the nudge may still come (the safe default is to keep nudging). "No need, I already booked" is taking it up, not declining.
- **Kept safe:** de-nagging touches only the trend nudge. A high or severe pain score today still gets the fixed safety reply through the local check, because that path is never gated. "Delete all health data" now clears the declines too.
- **Tests:** 14 new offline tests (store-level record/window/off-gating, the version-1 migration, and the conversation recording a decline then staying quiet, while an acute score still gets help). All 434 offline tests pass.
- **Not done:** re-nagging sooner if a new, worse trend builds within the quiet week. Left out because the acute safety path already catches a genuinely high score on any day.

### 28. Completing Phase 7: habits and free-text notes (2 January 2027)

- **Built:** the last two pieces of the Phase 7 schema, `habits`/`habit_entries` and `free_text_notes`, in [baymaxz/health_log.py](../baymaxz/health_log.py). The health schema is now **version 3**, with a migration from version 2 (and, chained, from version 1) that keeps every existing row. New commands: `/health habit add <name>`, `/health habit done <name>`, `/health habit stop <name>`, `/health habits`, `/health note <text>`, `/health notes`. Habits and notes also appear in `/health` (the full log) and in `/health export`, and `/health delete` clears them.
- **Why these are safe to store, unlike the mood-trend worry that held Phase 7 back:** habits and notes drive **no trend and no nudge**. Baymaxz never speaks about them on his own — they are shown back only when the person asks — and, like the rest of the health file, they are never put in a Gemini prompt. So there is nothing for the topic rule to forbid.
- **Decisions, for the owner to change:** a habit is matched by name, case-insensitive, and marking a new name creates the habit, so `/health habit done floss` works without adding it first. Marking twice in a day counts as one day done. `stop` keeps a habit's history but hides it from the active list (and marking it again brings it back); only `/health delete` erases history. Notes are free text, stored verbatim, shown newest first within the view's window.
- **Tested:** 27 new offline tests (store-level habits and notes, the 1→3 and 2→3 migrations keeping data, export and delete covering the new tables, and the `/health habit` and `/health note` commands including the off-logging and empty-input paths). All 461 offline tests pass. A live run added a habit, marked it done, added a note, viewed and exported the log, stopped the habit and deleted everything, all as designed.
- **Phase 7 is now complete.** The only items still open were deliberate non-goals (water/sleep amounts from free text; re-nagging inside the quiet week) or belong to Phase 8 (a trend view in the desktop window).

### 29. Consent for the health log, and plain-language control (2 January 2027)

- **Goal:** keep the default-off privacy promise, but stop the log needing slash commands. Baymaxz should notice a physical complaint repeated across days, ask **once** at a safe moment, and let the person answer — or turn logging on and off — in plain words.
- **Built:** [baymaxz/health_consent.py](../baymaxz/health_consent.py), a small consent state machine (`unasked` → `granted` / `not_now` with a 14-day cooldown / `never_ask`), a **date-only** tracker of recent complaints (at most seven calendar dates, no scores/body parts/text), deterministic matchers for the plain-language commands and the prompt answers, and the local prompt wording. Wired into [conversation.py](../baymaxz/conversation.py) after the safety routing, and shared by the typed and voice paths because both go through `respond`.
- **The one-question rule in practice:** the consent prompt is only appended to a calm Gemini reply that has no question of its own, is never attached to a crisis/red-flag/high-pain reply, and fires only once a complaint has spanned two separate days. So a turn never carries two questions, and health is never raised on a safety turn.
- **Why code, not Gemini, flips the switch:** following step 8's lesson, state changes are decided by unit-tested patterns here, never by the model's phrasing. A bare "yes" enables logging only when the consent question is actually pending; "should I log this?" and "maybe I should track it" change nothing. This is the narrow, owner-approved exception to the topic rule, documented in [DESIGN.md](../DESIGN.md) section 11.
- **Delete by plain words** ("delete my health data") asks for confirmation first and never bypasses it; the explicit typed `/health delete` keeps its existing immediate behaviour.
- **Privacy:** consent state, cooldown and the date list live in their own `baymaxz_health_consent.json`, separate from the health database, never in the exported CSVs, never in a Gemini prompt. A spy test asserts none of it (and no health data) reaches the brain.
- **Tested:** 33 new offline tests (`test_health_consent.py`): the store's states/cooldown/date-window, the matchers including ambiguous phrases that must not toggle, the whole flow in a conversation (prompt timing, safety suppression, the one-question rule, yes/not-now/topic-change/stray-yes, plain-language on/off/delete), and the privacy spy. All 494 offline tests pass. An offline CLI run showed default-off → second-day prompt → "sure" → pain logged → `/health` view → "stop health logging" → a later mention not logged.
- **Decision flagged for review:** the spec referred to an "existing `/health delete` confirmation flow", but the typed `/health delete` has always deleted immediately. Rather than change that tested command, the confirmation was added to the riskier plain-language delete (and made voice-friendly: a spoken "yes, delete it" confirms).

### 30. One home for health, and no health to Gemini (2 January 2027)

- **Problem found in a smoke test:** a symptom message still drew the old "remember this?" nudge, and saving it put the health note in the *facts* memory (`baymaxz_memory.sqlite3`, `topic='health'`), a different store from the Phase 7 health log — with different delete rules, and a deliberate path that *sent* it to Gemini once the person raised health again (the 28 December 2026 decision). Two stores, two privacy rules, one confusing "health".
- **Owner's decision:** reconcile to one home, and send **no** health to Gemini at all. This **supersedes the 28 December 2026 rule**.
- **Built:**
  - `is_worth_offering_to_remember` now always returns `False` — the nudge only ever fired for health, which no longer belongs in the facts memory.
  - An explicit "remember this" / "remember that …" that `choose_topic` (local, not Gemini's label) judges to be health is routed by `Conversation.save_health_remember` into the health log's `free_text_notes`. If logging is off it offers to turn it on to keep that one note (one question, honouring `never_ask`, no backfill); the offer, grant-and-save, and decline are isolated from the consent-prompt and delete-confirm pending states, so only ever one is pending and a "yes" triggers exactly one action.
  - `MemoryStore.recall` no longer returns `health_for_gemini`; the `SAVED_HEALTH_GUIDANCE` block is gone. Old `topic='health'` rows stay on disk and show in `/memory`, but never reach a prompt.
  - `MemoryStore.count_health` / `forget_health` let a confirmed `/health delete` (and the plain-words delete) clear health from **both** stores, and name the general-memory notes before confirming.
- **Tested:** 11 new offline tests in `test_health_consent.py` (explicit health remember → health log not facts memory, with/without logging on, the opt-in-then-save flow, `never_ask` safety, and a spy test that pre-seeds a `topic='health'` row and a health-log note and asserts neither reaches Gemini while an ordinary fact still does), plus updates to `test_memory.py`, `test_memory_in_replies.py` and `test_health_commands.py`. **All 507 offline tests pass.**

### The idea behind the memory plan

The plan is in [PHASE2_MEMORY_PLAN.md](../docs/PHASE2_MEMORY_PLAN.md). It uses the main lesson from step 8: a protected fact is never sent to Gemini, instead of being sent with a request not to mention it. The parts and the flow are drawn in [MEMORY_FLOW.md](MEMORY_FLOW.md).
