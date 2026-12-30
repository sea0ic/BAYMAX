# How Baymaxz's knowledge works

**Baymaxz does not have a library of books.** It has two kinds of knowledge, and they are not equally trustworthy.

| | Reviewed notes | Gemini's general knowledge |
|---|---|---|
| What it is | 22 short notes in `baymaxz/knowledge/notes.json`, written for this project | What the model absorbed in training |
| Based on | Abstracts of research papers, and passages of three philosophical works, that were actually read | Unknown mixture; cannot be traced |
| Can be checked | Yes, each note has a source and a link | No |
| May name researchers and figures | Yes, those in the note | Only when the person asks a general knowledge question |
| Main risk | Too few topics; abstracts leave out detail | It can sound certain and be wrong |

`--show-source` in the terminal shows which notes were offered for a reply, or says that none were.
"Offered" does not prove that the reply used them.

## How a note is chosen

1. The words of the message, and the three before it, are compared with each note's cue words **on this computer**.
2. Up to four matching notes go to Gemini along with the conversation.
3. Gemini picks what fits and combines it.
4. The reply is checked here: names and figures must come from those notes or from the person, and quotations are removed.

Notes are offered only when someone asks for help or a view, and with their next message, which is usually about the same problem. None are offered on first news, for a question about the world, when someone wants to be heard, after talk of crisis, or for a physical symptom. In his first two replies about something new, Baymaxz may use the idea but not mention research.

**Why simple word matching:** with 22 notes it is instant, free, private and easy to understand. Its weakness is unusual wording: if no cue word matches, no note is found.

## What a note contains

Topic, cue words, what the source says, how it can help, strength of evidence, people, source, link, limits, and sometimes a related book.
A related book is a pointer only. **None of those books has been read for this project**, so Baymaxz must not describe what they say.

Topics so far: recall and rereading, spacing, stress and memory, exam worry, breakups, rumination, procrastination, if-then plans, habits, self-compassion, impostor feelings, loneliness, worry, mindset, self-distancing, Stoicism and Taoism.

## Adding a note

1. Read the source itself, at least its abstract. A blog post about it is not enough.
2. Prefer reviews and meta-analyses. Record weak or mixed evidence honestly.
3. Write it in your own words, with its limits.
4. Add everyday cue words, run the tests, then try a few messages with `--show-source`.

## Growing it later (proposal, not built)

| Step | What it adds | When |
|---|---|---|
| 1. More reviewed notes | Wider topics, same code. Good up to a few hundred notes | Any time |
| 2. SQLite full-text search | Fast search over thousands of passages, still local and free | With the Phase 2 database |
| 3. Your own books | Import books you own or that are in the public domain, split into passages with book and chapter. Baymaxz can then truly say where an idea comes from | After step 2 |
| 4. Search by meaning | A small local embedding model finds a passage even when the words differ. Must be tested on 8 GB of RAM | After step 3 |
| 5. Research lookup | Fetch abstracts from an open index such as PubMed when asked. Only a general topic may be sent, never the person's words | Optional |

**Copyright and privacy for step 3:** passages sent to Gemini leave this computer, and book files must never be committed to the public repository. Check that the licence allows this use, and keep imported books outside the project folder.

## Patterns over time

Within one conversation, Baymaxz remembers the last 60 messages and is told to build on them.
**It forgets everything when you close it.** Noticing patterns across days needs the saved memory planned for Phase 2.
