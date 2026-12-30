# Trusted sources

A small allowlist of sources used to **design** BAYMAXZ's comfort measures and listening behaviour.
It is not a medical authority. [SAFETY_AND_ESCALATION.md](SAFETY_AND_ESCALATION.md) always wins.

Reviewed 27 December 2026. "Read" means the page itself was read for this review.

## Rules for using these sources

- **Design time only.** Baymaxz does not browse these sites or quote them during a conversation.
- Write short, general guidance in our own words. Never copy articles into the prompt.
- **Only the comfort measures listed in the safety document, section 9, may be offered.** Being on a trusted site is not enough.
- No diagnosis, no naming conditions, no amounts, and no claim that a symptom is harmless.
- Never recommend medicines, supplements or herbal products, **for any purpose**.
- The local safety check runs first. Comfort must never delay real care.
- Crisis contacts are checked by the user and kept in `.env`, never hardcoded.
- Keep a source note beside each rule so it can be checked later.
- The privacy notes in [DESIGN.md](../DESIGN.md), section 5, still apply.

## Health and self-care

| Source | Use for | Limits |
|---|---|---|
| [NHS](https://www.nhs.uk/conditions/) (UK public health service) | Self-care for mild symptoms and when to get help | Read: cough, sore throat, common cold. Phone numbers and services are for the UK. |
| [MedlinePlus](https://medlineplus.gov/) (US National Library of Medicine) | Plain-language health topics | Read: muscle aches. The page restricts AI and automated use of its content, so paraphrase briefly. Emergency numbers are for the US. |
| [WHO](https://www.who.int/publications/i/item/9789240003927) (UN health agency) | General coping with stress | Reliable, but only the summary page could be read. No rule relies on it yet. |
| [NIMH](https://www.nimh.nih.gov/health/topics/caring-for-your-mental-health) (US government) | When to seek help; listening without judgment | Read. It is an information source, not a helpline. Never use it to diagnose. |

## Finding crisis help

These are directories. They help the user find a contact, which must then be checked with the helpline itself.

| Source | Use for | Limits |
|---|---|---|
| [Find A Helpline](https://findahelpline.com/) | Main directory of crisis lines by country | Run by a company, ThroughLine; free to use |
| [Befrienders Worldwide](https://www.befrienders.org/) (UK-registered charity) | Backup directory | Its home page gives inconsistent country totals, so check any listing carefully |

### Contacts chosen for this computer (India)

The numbers themselves are kept in `.env`, not here. Both pages were read on 27 December 2026.

| Setting | Service | Official page |
|---|---|---|
| `BAYMAXZ_CRISIS_LINE` | Tele-MANAS, the government's free 24-hour mental health helpline | [Directorate General of Health Services, Ministry of Health](https://dghs.mohfw.gov.in/national-mental-health-programme.php), also confirmed by the [Press Information Bureau](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2100706) |
| `BAYMAXZ_EMERGENCY_NUMBER` | India's single emergency number | [Ministry of Home Affairs, Emergency Response Support System](https://www.mha.gov.in/en/commoncontent/emergency-response-support-system-erss) |

Check them again about once a year, and after moving to another country.

## Companion behaviour and listening

The letters match the rules in [DESIGN.md](../DESIGN.md), section 9.

| Source | Use for | Limits |
|---|---|---|
| [S] [Samaritans listening tips](https://www.samaritans.org/how-we-can-help/if-youre-worried-about-someone-else/how-support-someone-youre-worried-about/what-do-if-you-think-someone-struggling/) (UK charity) | Patience, open questions, saying it back, allowing silence, not rushing to advice | Read. Written for people supporting people. |
| [B] [Befrienders listening skills](https://befrienders.org/articles/listening-skills/) | Attending to feelings; not advising or claiming to understand too soon | Read. Same limit. |
| [P] Comforting-message research: [review of 23 studies](https://pure.psu.edu/en/publications/a-review-and-meta-analysis-of-person-centered-messages-and-social/) and a [2020 experiment](https://www.psu.edu/news/research/story/validation-may-be-best-way-support-stressed-out-friends-and-family) | Acknowledging feelings before anything else | Summaries only. The 2020 study used written messages about relationship arguments. |
| [G] [Sharing good news, 2004](https://pubmed.ncbi.nlm.nih.gov/15301629/) | Responding to good news with interest | Summaries only. Studies human relationships. |
| [M] [Chatbot use and loneliness, 2025](https://arxiv.org/abs/2503.17473) | Avoiding dependence on Baymaxz | Summary only. A preprint; shows a link with heavy use, not a cause. |

## Knowledge used in conversation

Psychology, learning science and philosophy are kept separately, because they are used differently. See [KNOWLEDGE_ARCHITECTURE.md](KNOWLEDGE_ARCHITECTURE.md) and [WISDOM_SOURCES.md](WISDOM_SOURCES.md).

| | Health and listening sources | Knowledge notes |
|---|---|---|
| Used in conversation | No, only when designing | Yes, in Baymaxz's own words |
| May be named aloud | No | Briefly, when the note supplies the name |
| May be copied | Never | Never |
| Evidence | Health guidance or research | Marked on each note, from strong research to a philosophical point of view |

## Removed or on hold

| Source | Decision | Why |
|---|---|---|
| Gottman Institute | Removed | A company that sells courses, focused mainly on couples. Samaritans and Befrienders cover listening more directly. |
| Center for Nonviolent Communication | Removed | Promotes one method and sells its training. Its home page cites no research studies. |
| American Psychological Association | On hold | A respected professional body, but its pages could not be read in this review. Add it when a specific page has been read. |

This is about fit for BAYMAXZ, not a claim that these organisations give bad advice.

For later research, [PubMed](https://pubmed.ncbi.nlm.nih.gov/) is a search index, so a paper being listed there does not make it reliable. [Cochrane](https://www.cochrane.org/) reviews mostly assess treatments, which Baymaxz does not recommend.

## Out of scope

- Forums, blogs, social media and comment threads
- Symptom-checker apps and AI-generated health advice
- Supplement sellers and "natural remedy" sites
- Any source that offers to diagnose, prescribe or cure through Baymaxz

## Adding a source

Read the specific page, record who runs it, what it is used for and its limits, and note the date.
Check existing links about once a year, or whenever a rule that depends on one changes.
