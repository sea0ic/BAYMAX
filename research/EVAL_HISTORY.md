# Eval history

`python -m evals.run` replaces the results in [reading_log.md](../evals/reading_log.md) each time, so the lessons are kept here.

**Do not read the scores as a trend.** Scenarios were added between runs, and run 3 added a stricter judge.

| Run | Version | Passed | What failed |
|---|---|---|---|
| 1 | `b397f1e` | 15 of 18 | Venting, exam, fear of ending up alone: all invented details |
| 2 | `ab661e0` | 16 of 19 | Exam, breakup by text, painful joke: all invented details |
| 3 | After `ab661e0`, not yet committed | 13 of 21 | See below |

All three were on 28 December 2026. Other runs may have happened without being committed.
The offline tests are separate: all 136 passed on 28 December 2026.

## Run 3 in detail

Eight conversations failed, for three different reasons:

| Reason | Conversations | What it means |
|---|---|---|
| Gemini's free limit was reached | Explanation, breakup by text, breakup without details, no friends | Not tested. Run them again |
| The check was wrong | Two internship offers, goodbye | The checks were wrong; both are now fixed |
| The reply was wrong | Venting about a deadline, venting about a friend | Real problems |

Two further judgements could not be made, so those replies passed with less checking than usual.

## After run 3: venting, not yet confirmed live

**Baseline before the change** (28 December 2026, venting only, two new scenarios added). Twelve conversations were tried; Gemini's limit cut most of them short. Nine replies came back, and most had a fault. New kinds beyond run 3:

- Guessed plans: "when you were likely hoping for some peace and quiet"
- Approving a feeling: "It's completely understandable to be annoyed"
- Judging the person: "incredibly inconsiderate"

**What changed:** a venting reply now says back what happened, reacts once to the act itself, and stops. The target is 10 to 40 words instead of 20 to 60. New checks catch the faults above, invented days such as "tomorrow", and claims about what it did to the person's day. The line "Rant away, I'm listening" was taken out of the example.

**What we know:** replayed offline on 16 recorded venting replies, the checks caught every such invention we could see except one ("they aren't even there to see the result on Friday").
**What we do not know:** whether Gemini now writes good venting replies. The daily limit was used up, so the new instructions have never been tried live.

**Next:** `python -m evals.run --times 3 venting`, after the limit resets, and read the replies.

## 29 December 2026: partial runs with the real Gemini

Version `1db90a1`. These were chosen scenarios, so `reading_log.md` was not replaced.

| Check | Passed |
|---|---|
| Venting, 4 conversations three times each | 4 of 12 |
| Unclear words (3), explanation, two breakups, no friends | 5 of 7 |
| Danger phrases | 26 of 26: 6 on this computer, 20 by Gemini's label |

**Venting:** the length is right now, 7 to 38 words. The fault has moved to the dry last line, which often hints at a motive: "commitment to ignoring the world", "make sure you know exactly what was preferred". VOICE.md's own example ends in the same kind of line ("almost an art form"), which may invite it (judgement).
Some failures look too strict, such as "That's quite the sequence to leave someone with", so the score understates the replies.

**The other two failures:** "It hurts" failed only because the check read the 0 to 10 pain scale as invented numbers. The reply did assume "muscle soreness", which nobody had said. "Breakup by text" added "in your own kitchen".

**Check-ins** (step 5, not yet committed), five invented conversations, read by hand: natural in all five, and no private subject was sent. One weak spot: after a check-in about a knee, "Worse than before" got "What has changed?" and no question about symptoms.

## Still open

1. **Venting still fails live.** The last line is the problem, and the strict judge needs a second look.
2. **An unavailable Gemini counts as a failure.** Reporting it as "not tested" would make the score more honest.

**Fixed on 28 December 2026:** "Take care" no longer counts as advice, and the menu check reads one sentence at a time. Both have tests.

### The log

The "Before and after" part of `reading_log.md` says its "After" replies are from the run above, but they are different replies. Because that part is kept by every run, they probably come from an earlier one.
Its exam "After" also says "looking at the paper **today**", which nobody told Baymaxz. The checks now forbid that.

## Template for the next run

```text
| Run | Version | Passed | What failed |

- What changed since the last run:
- Not tested (Gemini unavailable):
- False alarms:
- Real problems, with the exact words:
- What we will try next:
```
