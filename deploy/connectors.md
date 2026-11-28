# Connector setup (once, in the Fly dashboard)

Sprites → Connectors → Add connector, then **Access Configuration → by label**.
ATTIC discovers whatever is granted at runtime from `GET https://api.sprites.dev/v1/gateway/list`
and caches it in the `connectors` table; nothing is hardcoded.

| Connector | Grant to label | Used for | Without it |
|---|---|---|---|
| Box (OAuth) | `attic-home` | intake from a folder ID (`/api/sources/box`) | owner intake unavailable; demo works |
| TypeSafe (Jev) | `attic-home`, `attic-lab` | triage route/priority, faithful verdicts, Lab meaningfulness | outcomes rest on measured checks only and the card says "Jev: not connected" |
| Pinecone | `attic-home` | semantic search, index `attic`, namespaces `demo`, `family-owner` | keyword search (SQLite FTS5) |
| Apify | `attic-home` | `apify/rag-web-browser` format research for the Lab | Lab dossier says no research was available |
| Ollama Cloud | `attic-home`, `attic-lab` | AI-labelled dossier summaries | raw research text only |
| Anthropic | `attic-lab` | Claude Code on the Lab bench (`attic-shelf-general` carries the `attic-lab` label) | Lab stops at `agent_unavailable` |

Grant connectors by **label only**, never "allow all sprites". The workbench label `attic-shelf` gets
no grants. `attic-shelf-general` also carries `attic-lab`, so it receives only the Lab's grants
(Anthropic, TypeSafe, Ollama), and its egress is limited to the gateway.

No Sprites API token is needed: Home drives the workbenches through their bench services with a
door code (see DECISIONS.md). `/proof` reports that credential by path, never by value.
