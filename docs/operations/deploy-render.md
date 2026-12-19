# Deploy OMNEXA online on Render (free tier) + install on iPhone

This guide puts OMNEXA on the internet with Render's one-click Blueprint
(`render.yaml` in the repo root), then installs it on an iPhone home
screen as an app (PWA). No server knowledge needed. Total time: about
15–20 minutes, mostly waiting for builds.

What gets created, all on Render's free tier:

| Piece | Name | URL |
|---|---|---|
| PostgreSQL database | `omnexa-db` | (internal only) |
| API (FastAPI) | `omnexa-api` | https://omnexa-api.onrender.com |
| Web app (Next.js PWA) | `omnexa-web` | https://omnexa-web.onrender.com |
| OmniRoute AI gateway | `omnexa-omniroute` | https://omnexa-omniroute.onrender.com |

The background **worker is not created**: background workers are a paid
service type on Render. The app and API work without it; scheduled
background jobs simply do not run until a worker is added (see
"Upgrade path"). Browser automation (P15) and fine-tuning (P27) also
stay off online — no Chromium runner / GPU on the free tier.

## Step 1 — Create a Render account

1. Go to https://render.com and click **Get Started**.
2. Sign up **with GitHub** (same account that owns this repo) and allow
   Render access to the `Omnexa-` repository when asked.

## Step 2 — Create the Blueprint

1. In the Render dashboard, click **New +** → **Blueprint**.
2. Connect/select the `Omnexa-` repository and the `main` branch.
3. Render reads `render.yaml` and shows the database + three services.
   Click **Apply** / **Create**.

## Step 3 — Secrets: one password to type

The Blueprint generates the two required OMNEXA secrets automatically
(`AUTH_ACCESS_TOKEN_SECRET`, `INTEGRATION_ENCRYPTION_KEY` —
`generateValue: true`) and wires `DATABASE_URL` from the database.

You **are** prompted for two values (`sync: false`):

- `INITIAL_PASSWORD` (omnexa-omniroute): ⚠️ **set a strong, unique
  password.** The OmniRoute dashboard is publicly reachable at the
  service URL, and OmniRoute's fallback password when unset is
  well-known — anyone who can sign in can spend your connected
  provider quota.
- `OMNIROUTE_API_KEY` (omnexa-api): leave blank on first apply — you
  create this key in the OmniRoute dashboard in Step 6 and paste it
  in afterwards.

Optional, later, only if you use those features (add under each
service's **Environment** tab; names are from `.env.example`):

- AI route: OMNEXA's designated AI gateway is **OmniRoute**
  (ADR-0024, `docs/operations/omniroute.md`), deployed as
  `omnexa-omniroute` and wired via `AI_PROVIDER=omniroute` +
  `OMNIROUTE_BASE_URL` on `omnexa-api`. Until Step 6 is done, AI
  endpoints fail closed with 503 — by design, no fake answers.
- OAuth integrations (GitHub / Slack / Salesforce / Certinia / Google):
  `GITHUB_CLIENT_ID` + `GITHUB_CLIENT_SECRET`, `SLACK_*`,
  `SALESFORCE_*`, `CERTINIA_*`, `GOOGLE_SEARCH_CONSOLE_*`,
  `GOOGLE_ANALYTICS_*`, with redirect URIs pointing at
  `https://omnexa-api.onrender.com/api/v1/integrations/oauth/callback`.

## Step 4 — Wait for the first deploy

1. Open the **omnexa-api** service. First build takes several minutes.
   On start it runs database migrations (`alembic upgrade head`)
   automatically, then starts the API.
2. Check it is alive: open https://omnexa-api.onrender.com/healthz —
   you should see a healthy JSON response. `/readyz` also checks the
   database connection.
3. Open the **omnexa-web** service logs and wait until it is "Live",
   then open https://omnexa-web.onrender.com — the OMNEXA app should
   load. Register your account and log in.

## Step 5 — If Render changed your service names

Service names are unique across all of Render. If `omnexa-api` or
`omnexa-web` was taken, Render adds a suffix (e.g.
`omnexa-web-x7k2.onrender.com`). Then three values must be corrected,
because the web app has the API address baked in at build time and the
API only answers to its configured hostname:

1. **omnexa-web → Environment**: set `NEXT_PUBLIC_API_URL` to the real
   API URL (e.g. `https://omnexa-api-x7k2.onrender.com`).
2. **omnexa-api → Environment**: set `CORS_ORIGINS` to the real web URL
   as a JSON list, e.g. `["https://omnexa-web-x7k2.onrender.com"]`, and
   `TRUSTED_HOSTS` to the real API hostname as a JSON list, e.g.
   `["omnexa-api-x7k2.onrender.com"]`. (Until `TRUSTED_HOSTS` matches,
   `/healthz` still answers — it is exempt — but API routes return
   HTTP 400 "Invalid host header".)
3. Redeploy **both** services (**Manual Deploy → Deploy latest commit**;
   for the web service choose **Clear build cache & deploy** so the new
   API URL is baked in).

## Step 6 — Install OMNEXA on your iPhone

1. On the iPhone, open the web URL (https://omnexa-web.onrender.com or
   your suffixed URL) in **Safari** (must be Safari for install).
2. Log in once so the app is ready.
3. Tap the **Share** button (square with arrow) → **Add to Home
   Screen** → **Add**.
4. OMNEXA now sits on the home screen with its own icon and opens
   full-screen like a normal app. (The in-app "Install Omnexa" button
   shows these same steps.)

## Free-tier limits — read this honestly

Render's free tier is for trying things out. Check current limits at
https://render.com/pricing — at the time of writing:

- **Free web services sleep** after ~15 minutes without traffic. The
  next visit wakes them, which takes ~30–60 seconds. The first load
  after a break will feel slow; that is normal, not a bug.
- **Free PostgreSQL expires**: free databases are deleted after a
  limited period (30 days at the time of writing, with a short grace
  period). **Your data will be lost unless you upgrade the database
  or back it up.** Do not keep the only copy of important data there.
- Free services have small CPU/RAM and a monthly usage cap; builds and
  the app will be slower than on your own machine.
- No free background worker (see above), no custom domain SSL issues —
  `*.onrender.com` URLs already have HTTPS, which the iPhone install
  requires.

## Step 6 — Set up OmniRoute (AI gateway) after deploy

1. Open the **omnexa-omniroute** service URL
   (https://omnexa-omniroute.onrender.com — note any suffix Render
   added; if there is one, also update `OMNIROUTE_BASE_URL` on
   `omnexa-api` to that URL + `/v1`).
2. Sign in to the dashboard with the `INITIAL_PASSWORD` you set in
   Step 3. ⚠️ If you skipped it, set a strong password **now** —
   the dashboard is public and the fallback password is well-known.
3. **Connect a free provider** (Providers page) — e.g. Pollinations
   (no key), or a free Groq / Cerebras / NVIDIA NIM API key, or
   Gemini CLI OAuth.
4. **Create a gateway API key** (Endpoints page) and copy it.
5. In Render, open **omnexa-api → Environment**, paste the key as
   `OMNIROUTE_API_KEY`, save, and redeploy `omnexa-api`.
6. Verify: `https://omnexa-api-723h.onrender.com/readyz` (your API
   URL) should report OmniRoute configured and reachable; then try
   Chat / an agent run in the web app.

⚠️ **Free-tier warning:** Render free services have an **ephemeral
disk** — OmniRoute's state (provider connections, API keys, dashboard
password) in `/app/data` is **lost on every redeploy/restart**. Expect
to redo steps 2–5 after redeploys, or attach a paid persistent disk,
or run OmniRoute locally and point `OMNIROUTE_BASE_URL` at a tunnel
(see `docs/operations/omniroute.md`). The service also sleeps when
idle, so the first AI call can take 30–60s to wake it.

## Upgrade path (when OMNEXA is used daily)

1. **Database first**: upgrade `omnexa-db` to a paid plan before the
   free expiry — this keeps your data permanently.
2. **API + Web**: move both to the cheapest paid instance type to stop
   sleeping (instant loads on the phone).
3. **Worker**: uncomment the worker block in `render.yaml` (paid
   `starter` plan) and re-apply the Blueprint to enable background
   jobs.
4. Optionally add a custom domain in each service's **Settings**.

## Troubleshooting

- **Web loads but login fails / network errors**: the API URL baked
  into the web build is wrong — redo Step 5 and clear the build cache.
- **API deploy fails at migrations**: check the omnexa-api logs; the
  database must be "Available" first. Redeploy the API after the
  database is ready.
- **First visit very slow / blank for a minute**: free services were
  asleep (see limits). Wait and refresh.
- **"Add to Home Screen" missing**: you are not in Safari, or the page
  is not loaded over HTTPS. Open the `https://…onrender.com` URL in
  Safari directly.
