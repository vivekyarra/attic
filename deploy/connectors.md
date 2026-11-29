# Connector setup

In the Fly dashboard: **Sprites → Connectors → Add connector**, then **Access configuration → Sprite labels**.
ATTIC discovers granted connectors at runtime from `GET https://api.sprites.dev/v1/gateway/list`, so a new grant
switches the matching feature on with no redeploy.

| Connector | Grant to label | What it powers |
|---|---|---|
| Box (OAuth) | `attic-home` | Intake from a Box folder and delivery to `ATTIC — Rescued/` |
| TypeSafe (Jev) | `attic-home`, `attic-lab` | Calibrated triage, fidelity verdicts and Lab scoring |
| Pinecone | `attic-home` | Semantic search (index `attic`; namespaces `demo` and `family-owner`) |
| Apify | `attic-home` | `apify/rag-web-browser` format research for the Unknown Lab |
| Ollama Cloud | `attic-home`, `attic-lab` | Dossier summaries for the Unknown Lab |
| Anthropic | `attic-lab` | Claude Code as the Unknown Lab's decoder-writing agent |

Grant by label for least privilege: `attic-shelf` workbenches receive no grants. `attic-shelf-general` also carries
`attic-lab`, so it receives only the Lab's connectors, and its egress is limited to the gateway.
