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

- **Problem:** Baymax kept asking "Do you want to talk, or have quiet company?" That hands work back to someone who is already struggling.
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

- **Problem:** one long prompt mixed who Baymax is, how he speaks and what he must never do.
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

- **Problem:** Baymax said things nobody had told him: that a manager "enjoyed" a day off, or that exam trouble came from rereading notes.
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

- **Approach:** seeing, correcting and deleting memories came before Baymax can save any. Memory starts switched off.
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

- **Problem:** the owner asked whether Baymax would know tomorrow what they said today about a sore leg or a bad day. Under the strict rules he would not: health notes were never sent, and "a bad day" had no word to match.
- **Owner's decision:** saved health notes may go to Gemini once raised again. Bring-your-own-key is the later answer for people who want stronger privacy.
- **Approach:** "remember this" saves the person's own words, without Gemini, so nothing can be invented. The offer appears beside the reply, not in it, because a "yes" to two questions would be unclear.
- **Kept strict:** breakups, bereavement and crisis.

### 15. Memory, step 5: check-ins

- **Problem:** Baymax cannot start a conversation, and a check-in may be about something painful.
- **Approach:** read the request on this computer, and ask in the greeting, which is also written here. An unclear day is asked about, never guessed.
- **Easy to miss:** the opening used to go to Gemini along with the first replies. For a protected subject it now says only that the opening was private.
- **Also easy to miss:** "worse" after a check-in about a knee names no symptom, so safety stays available for the first three messages, and a number after a check-in about pain counts as a pain score.
- **After a crisis:** only the day is kept, never the subject.
- **First live try** (29 December 2026): natural in five short conversations. "Worse than before", about a knee, was not followed by a question about symptoms.

### 16. He said he remembered, and nothing was saved

- **Problem** (reported by the owner, 29 December 2026): they asked Baymax to remember an interview. He never asked about it, but said he remembered. The memory file held nothing.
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

### The idea behind the memory plan

The plan is in [PHASE2_MEMORY_PLAN.md](../docs/PHASE2_MEMORY_PLAN.md). It uses the main lesson from step 8: a protected fact is never sent to Gemini, instead of being sent with a request not to mention it. The parts and the flow are drawn in [MEMORY_FLOW.md](MEMORY_FLOW.md).
