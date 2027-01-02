# Findings

How sure we are:

- **Measured:** a recorded test or count shows it. Most are small samples.
- **Observed:** seen in real replies, but not counted.
- **Judgement:** a reasoned choice, not yet tested.

## Writing for the model

| # | Finding | Evidence | Sure? |
|---|---|---|---|
| 1 | **Shallow replies came from our rules, not the model.** Check your own limits before blaming the model | Version 5 rejected replies over 80 words (`473b8cb`) | Observed |
| 2 | **A length target can cause invention.** Asked for 60 words about one sentence, Gemini fills the space with details nobody gave | Exam scenario; led to the 20 to 60 word target | Observed |
| 3 | **One length rule cannot fit every moment.** Too short was shallow, too long was an essay | Versions 5, 6 and 7 in [DESIGN.md](../DESIGN.md), section 2 | Observed |
| 4 | **Examples teach tone better than rules, but they get copied.** Keep them away from the test scenarios | Section 2 of the design. "Rant away, I'm listening" from `VOICE.md` appears in the latest log | Observed |
| 5 | **Give knowledge only when it fits the message.** Names kept in the prompt get recited | "As Epictetus reminds us" (`82c55a0`, fixed in `473b8cb`) | Observed |
| 6 | **Knowledge can become a false claim about the person.** A note about rereading turned into "you reread your notes" | Exam replies in both committed eval runs | Observed |

## Controlling behaviour

| # | Finding | Evidence | Sure? |
|---|---|---|---|
| 7 | **Two safety layers are needed.** Patterns are private and work offline but miss most wording. The model catches more but can be unavailable or wrong | 1 of 20 against 19 of 20. The label also missed one phrase in a repeat test, which then became a local pattern | Measured, small sample |
| 8 | **Promises belong in code; judgement can go to the model.** "I don't want advice" must not depend on a model. Telling a joke from bad news can | [RESPONSE_MODES.md](../docs/RESPONSE_MODES.md) | Judgement |
| 9 | **Banning phrases one by one never finishes.** Gemini finds new wording for the same guess. Changing what it is asked to do helps more | Exam: patterns alone still failed in run 2. It passed in run 3, after the mode and length also changed | Observed, one run |
| 10 | **Asking is better than guessing.** When nobody knows the cause, one open question is more honest than a likely reason | Owner's decision, 28 December 2026 | Judgement |
| 11 | **Withholding is safer than instructing.** What the model never receives, it cannot repeat | Basis of `baymaxz/memory.py`: protected facts never appear in what may be sent | Judgement, tested offline |
| 18 | **When a mistake would hurt, make the safe outcome the default.** Recognise what is harmless instead of listing everything harmful | 24 of 27 new painful phrases slipped past the word lists; none did after the default was turned around | Measured, invented phrases |
| 19 | **Use words for danger and context for meaning.** Word checks work offline and are predictable, but take "paint" for "pain". Context understands more, but needs Gemini and can be wrong | "I painted 8 rooms" got the strong pain reply | Measured offline; Gemini's part not tested yet |

## Voice

| # | Finding | Evidence | Sure? |
|---|---|---|---|
| 20 | **Local speech-to-text is accurate on clear speech but slow on this computer.** A clear sentence came back word for word. A warm run took about 12 seconds for about 4 seconds of speech, which is too slow for a natural back-and-forth | Phase 3 check, 30 December 2026, `small` model at int8 on the CPU | Measured, one sentence |
| 22 | **A spoken reply is only as private as its voice service.** With `edge-tts`, the text of each reply goes to Microsoft, which the design already accepts for now. The program therefore says so at the start, rather than only in the documents | DESIGN.md, section 5, and the notice in `baymaxz/voice_output.py` | Judgement, from the design decision |
| 23 | **Count time in whole blocks, not in seconds added up.** Adding 0.1 ten times gives 0.9999..., so a one-second pause was detected one block late, and the test caught it | Hands-free tests, 30 December 2026 | Measured, fixed |
| 21 | **A key press is not speech.** Very short or silent recordings are not sent to the model at all, because it invents words such as "thank you" from silence | Stand-in tests, `tests/test_voice_input.py` | Judgement, tested offline |

## Health data

| # | Finding | Evidence | Sure? |
|---|---|---|---|
| 24 | **A privacy rule is kept best by splitting storage, not by discipline.** Health data is its own file, so "delete it all" is one action and it can never be swept into a Gemini prompt with the facts | `baymaxz/health_log.py`, separate `baymaxz_health.sqlite3`, 30 December 2026 | Judgement |
| 25 | **The topic rule is kept by what Baymaxz may say, not by what he may store.** Mood is stored and shown to the person, but only a pain trend is spoken, and only as a doctor nudge. So logging and the "no mood-trend remarks" rule can both hold | Phase 7 design; enforced in `conversation.py` after the safety checks | Judgement, tested offline |
| 26 | **Don't store a number you had to guess.** Water and sleep amounts are not captured from vague answers, because a guessed amount is fabricated health data; a missing entry means "unknown" | `MEMORY_SCHEMA.md` principle; capture is mood (a given 1-10) and pain only | Judgement |
| 27 | **De-nag only where a miss is harmless.** After a doctor nudge is declined, silence only the cross-day *trend* nudge, for a week. An acute high score still fires, because it goes through the ungated safety check. So a missed decline just means one more gentle nudge, never a missed emergency | `conversation.py` gate on `nudge_declined_recently`; `health_log.py` `doctor_nudge_declines`, schema v2, 1 January 2027 | Judgement, tested offline |
| 28 | **What drives no trend is safe to store freely.** Habits and free-text notes completed Phase 7 with no topic-rule guard, because the rule is about what Baymaxz *says*, not what he stores: these feed no trend, no nudge and no Gemini prompt, and are shown back only on request. The mood-trend worry never applied to them | `health_log.py` habits/`habit_entries`/`free_text_notes`, schema v3, 2 January 2027 | Judgement, tested offline |
| 29 | **You can track a repeat without storing the detail.** To notice a cross-day complaint while logging is off, keep only calendar dates (≤7, no scores/body parts/text), and ask once. Default-off privacy holds, yet the companion still notices — and the one consent question is the sole extra exception to "never raise health first" | `health_consent.py` date-only tracker + one-time prompt, 2 January 2027 | Judgement, tested offline |
| 30 | **Let code, not the model, flip the switch.** On/off/never/delete and the prompt's yes/no are decided by unit-tested local patterns; a bare "yes" only enables logging when the question is pending, and ambiguous phrasing changes nothing. Extends step 8: the model may phrase, but this computer decides state | `health_consent.py` matchers; `conversation.py` wiring after safety, 2 January 2027 | Judgement, tested offline |
| 31 | **One kind of data needs one home and one rule.** Health had split across two stores — the health log, and `topic='health'` facts memories that were *sent to Gemini* once raised — so "delete" and "private" meant different things for the same thing. Reconciled: health lives in the health log (explicit health "remembers" route there, decided locally by `choose_topic`), **no** health ever goes to Gemini, and delete clears both stores. Reverses the 28 Dec 2026 "send health once raised" decision | `memory.py` (`recall` drops `health_for_gemini`; `is_worth_offering_to_remember`→False; `count_health`/`forget_health`), `conversation.py` (`save_health_remember`), 2 January 2027 | Owner's decision, tested offline |

## Testing

| # | Finding | Evidence | Sure? |
|---|---|---|---|
| 12 | **One pass proves little.** The same message gets a different reply each time | "A deadline moved by text" passed in run 2 and failed in run 3, though run 3 was also judged more strictly | Observed |
| 13 | **Automatic checks raise false alarms.** Two of the eight failures in run 3 were the checks' fault | [EVAL_HISTORY.md](EVAL_HISTORY.md) | Measured |
| 14 | **Checks also miss things.** "Springtime must carry that memory for you" passed, but nobody said it | Grandmother scenario, run 3 | Observed |
| 15 | **The free limit can look like bad quality.** Four of the eight failures in run 3 were Gemini being unavailable | Run 3 | Measured |
| 16 | **Scores from different runs cannot be compared directly** when scenarios and checks have changed | 18, 19 and 21 conversations, and a stricter judge added in run 3 | Measured |
| 17 | **The free limit is 500 requests a day for each model, not only a per-minute limit.** The chat model and the judge have separate limits, but the judge's model is also the chat's backup. Once the first runs out, both do | Google's error message, 28 December 2026 | Measured |

## Limits of what we know

- Every eval message is invented, and one person judges the replies. Real use may show different problems.
- A model judging a model can be wrong in both directions.
- The evidence behind the companion rules is mostly about people supporting people, not software. See [TRUSTED_SOURCES.md](../docs/TRUSTED_SOURCES.md).
- No clinician has reviewed the safety thresholds.
