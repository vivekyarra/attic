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
| Anthropic | `attic-lab` | Claude Code on the Lab Sprite (via `deploy/lab_agent_sprite.sh`) | Lab stops at `agent_unavailable` |

Workbenches (`attic-shelf`) get **no** connector grants.

Also create a **Sprites API token scoped to the `attic-` name prefix with a creation cap of 12**
and store it only at `~/.attic/sprites_token` (mode 0600) on `attic-home`. `/proof` reports its path
and scope, never its value.
