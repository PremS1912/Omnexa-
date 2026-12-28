# OmniRoute — OMNEXA's AI gateway

By design (ADR-0024), OMNEXA routes AI traffic through **OmniRoute**
(<https://github.com/cheaper-inference/OmniRoute>, a fork of
diegosouzapw/OmniRoute; MIT): a free, local-first AI gateway with one
OpenAI-compatible endpoint, smart routing and auto-fallback across
many upstream providers (free tiers, API keys, subscriptions, local
models). It serves chat, embeddings, images, audio, reranking and web
search, plus MCP + A2A.

`AI_PROVIDER` defaults to `omniroute`. Until OmniRoute is running and
reachable, AI endpoints fail closed with 503 — by design, no fake
answers. `/readyz` shows whether OmniRoute is configured and
reachable.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `AI_PROVIDER` | `omniroute` | Provider selection (`omniroute`, `ollama`, `openai_compatible`, `vllm`, `cloud`, empty = none) |
| `OMNIROUTE_BASE_URL` | `http://localhost:20128/api/v1` | OmniRoute OpenAI-compatible endpoint |
| `OMNIROUTE_API_KEY` | _(empty)_ | Gateway API key from the OmniRoute dashboard; empty = local no-auth |
| `OMNIROUTE_MODEL` | `auto` | OmniRoute combo/model id, e.g. `auto/best-coding` |

`AI_BASE_URL` / `AI_API_KEY` / `AI_MODEL`, when set, override the
`OMNIROUTE_*` values. RAG embeddings can also use OmniRoute:
`RAG_EMBEDDING_PROVIDER=gateway`,
`RAG_EMBEDDING_GATEWAY_PROVIDER=omniroute`,
`RAG_EMBEDDING_BASE_URL=http://localhost:20128/api/v1`, plus an embedding
model id that OmniRoute serves.

## Run OmniRoute locally

```bash
npm install -g omniroute
omniroute
```

Dashboard: <http://localhost:20128> · API: `http://localhost:20128/api/v1`

Then in the dashboard:

1. **Set a strong dashboard password immediately** (first-run setup /
   `INITIAL_PASSWORD`). ⚠️ OmniRoute's fallback password when unset is
   well-known — anyone who can reach the dashboard can spend your
   connected provider quota.
2. **Connect a provider** — a free tier works (e.g. Pollinations with
   no key, Groq/Cerebras/NVIDIA NIM free API keys, Gemini CLI OAuth).
3. **Create a gateway API key** (Endpoints page) and set it as
   `OMNIROUTE_API_KEY` for OMNEXA (optional for purely local no-auth
   use, required once the dashboard has a key / the gateway is
   exposed beyond localhost).

Docker alternative (state in a named volume):

```bash
docker run -d --name omniroute --restart unless-stopped --stop-timeout 40 \
  -e INITIAL_PASSWORD='<strong-password>' \
  -p 127.0.0.1:20128:20128 -v omniroute-data:/app/data \
  diegosouzapw/omniroute:3.8.51
```

Or with OMNEXA's Compose stack (optional profile, dashboard on
localhost:20128, state in the `omniroute_data` volume):

```bash
OMNIROUTE_INITIAL_PASSWORD='<strong-password>' \
docker compose -f infra/compose/docker-compose.yml --profile omniroute up -d
```

## On Render

The Blueprint (`render.yaml`) deploys OmniRoute as the
`omnexa-omniroute` service (published image
`diegosouzapw/omniroute`) and points `omnexa-api` at it. Full
post-deploy steps are in `docs/operations/deploy-render.md`. Honest
free-tier limits:

- ⚠️ **The dashboard is publicly reachable.** You are prompted for
  `INITIAL_PASSWORD` when applying the Blueprint — use a strong,
  unique password, immediately.
- **Ephemeral disk:** free services have no persistent disk, so
  OmniRoute's state in `/app/data` (provider connections, API keys,
  dashboard password) is lost on redeploy/restart. Redo the dashboard
  setup after redeploys, or attach a paid persistent disk / run
  OmniRoute locally and point `OMNIROUTE_BASE_URL` at a tunnel.
- **Sleep + small memory:** the service sleeps when idle (first AI
  call wakes it, ~30–60s) and free memory is small
  (`OMNIROUTE_MEMORY_MB=384` heap cap in the Blueprint). If it
  OOM-crashes, upgrade the plan or run OmniRoute locally.
- If Render added a suffix to the service name, update
  `OMNIROUTE_BASE_URL` on `omnexa-api` to the real URL + `/v1`.


## Endpoint path note
`OMNIROUTE_BASE_URL` ends in `/api/v1` for the deployed instance
(dashboard screenshot, 2026-12-19); some OmniRoute installs advertise
`/v1`. The dashboard **Endpoints page is the authority** for your
install — if chat returns 404 from the gateway, flip the suffix to
match it. Image is pinned to `diegosouzapw/omniroute:3.8.51`
(known published tag); upgrade deliberately, never `:latest`.
