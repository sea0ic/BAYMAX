# Ideas from outside

## AWS: Agent memory systems

- **Source:** [AWS Marketplace, AI agent learning series](https://aws.amazon.com/marketplace/build-learn/ai-agent-learning-series/agent-memory-systems), read on 28 December 2026. The linked workshop and other modules were not read.
- **Keep in mind:** it is written for companies running many agents in the cloud, and it promotes AWS and partner products. The concepts are useful; most of the tools are not for us.

### Already in Baymaxz

| Idea on the page | In Baymaxz |
|---|---|
| Separate short-term and long-term memory | This conversation, and the saved memory file |
| Save short structured facts, not raw transcripts | One fact per row, with topic and dates |
| Give the model only what it needs | At most two matching facts |
| Decide how long to keep data | Plans go 30 days after their date |
| Deletion must reach every copy | The file, its check-ins and the current conversation |
| Record a version of the data format | The memory file has a version number |

### Worth adding

| Idea | What it would do here | When |
|---|---|---|
| **Give each fact its age** | "Saved 5 months ago" lets Baymaxz ask "Are you still learning the violin?" instead of treating old news as current | Done in step 3 |
| **Test retrieval by itself** | The page warns that search can return related but incomplete results, without giving a test. We would add a list of messages and the facts each should find | Done in step 3 |
| **Hide names before sending** | Send "[PERSON]" to Gemini and put "Asha" back on this computer. Better privacy, but it must also cover names typed in the chat, and replies may sound less natural | Try after step 4 |
| **Search by words and by meaning, combined** | "My sibling" would find "my sister". Exact names still work | Only if real use shows missed facts |
| **Summarise the older part of a long chat** | Today, anything beyond 60 messages is dropped. A summary would keep the thread. It must never include a crisis, and deleting a fact must reach it too | Only if long chats lose the thread |

### Not for us

| Idea | Why not |
|---|---|
| Cloud databases, such as DynamoDB, Redis or a vector database | Memory stays on this computer, and there are only dozens of facts |
| Graph memory | The page itself says it is not worth it when simple search already works |
| Memory shared between agents | Baymaxz is one agent |
| Automatically picking facts out of past chats | The owner decided that he saves only when asked |
