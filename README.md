# FindBack: The Lost & Found Detective

> *Lost it on campus? Get it back.*

**PromptWars × NIAT Aurora** · Problem statement: *The Lost & Found Detective*

> Develop an AI-powered Lost & Found platform that intelligently matches lost and found items using
> images, descriptions, timestamps, and locations. The system should autonomously identify potential
> matches, verify ownership through relevant questions, notify users, and facilitate item recovery
> through an agentic workflow.

FindBack does exactly this with **four AI agents** powered by **Google Gemini**.

## How it maps to the problem statement

| Requirement | Where it lives |
|---|---|
| Match using **images** | Describer agent sends the photo to Gemini 3.5 Flash vision → category, colours, brand, features |
| Match using **descriptions** | Gemini Embeddings (`gemini-embedding-001`) + cosine similarity |
| Match using **timestamps** | `time_score` in `app/agents/matcher.py` |
| Match using **locations** | Haversine distance from browser geolocation, or place-name similarity |
| **Autonomously identify** matches | Every new report is matched against all open reports of the opposite kind |
| **Verify ownership** with questions | Verifier agent: Gemini writes 3 questions from the finder's private details, then judges the answers |
| **Notify users** | Notifier agent: in-app alerts on every new match and verification |
| **Facilitate recovery** | After verification, both people get a WhatsApp click-to-chat link |

## Agentic workflow

```
Report (photo + text + place + time)
   │
   ▼
[1 Describer]  Gemini vision → structured ItemProfile (JSON schema)
   │
   ▼
[2 Matcher]    score = 0.60·similarity + 0.25·distance + 0.15·time  (with plain-language reasons)
   │
   ▼
[4 Notifier]   alerts the other side of every match ≥ 55%
   │
"This is mine"
   ▼
[3 Verifier]   Gemini writes 3 questions from the finder's secret details → judges answers
   │           (one attempt per claim: no brute force)
   ▼
[4 Notifier]   both sides notified, WhatsApp link shared only after verification
```

## Google services used

| Service | Use |
|---|---|
| **Gemini 3.5 Flash** (Google AI, `google-genai` SDK) | Image understanding, structured JSON output, question writing, answer judging |
| **Gemini Embeddings** (`gemini-embedding-001`, 256 dims) | Semantic similarity between reports |
| **Google AI Studio** | API key management |

## Security

- API key is read from the `GEMINI_API_KEY` environment variable, never committed (`.env` is git-ignored).
- Every input is validated with Pydantic (lengths, phone format, lat/lng ranges, no future dates).
- Uploads are checked by **file bytes** (JPEG/PNG/WEBP signatures), not names, and capped at 5 MB.
- Secret details, phone numbers and access tokens are **never** returned by public endpoints (`PublicItem`).
- Owner access keys are random 192-bit tokens; only their SHA-256 hash is stored, compared in constant time.
  They are sent in an `X-Item-Token` header, never in URLs.
- Contact details are shared only after the Verifier agent confirms ownership.
- Each claim gets one verification attempt, and the finder is told about failed attempts.
- Prompt-injection guard: user text is wrapped in delimiters and Gemini is told to treat it as data.
- Strict Content-Security-Policy, `nosniff`, `no-referrer`, `frame-ancestors 'none'`.
- Per-IP rate limit on all write requests.
- The front end never uses `innerHTML` with user data (DOM built with `textContent`).

## Efficiency

- Gemini describes and embeds each report **once** and stores the result. Searches reuse stored embeddings.
- Candidates are pre-filtered in SQL by kind, status and category (indexed) before any scoring.
- Photos are resized in the browser (max 1280 px, JPEG 85%) before upload.
- Demo seed data is embedded in a single batched call.
- If Gemini is unavailable, a deterministic fallback keeps the app working.

## Accessibility

Semantic landmarks (`header`, `nav`, `main`, `footer`), skip link, a `<label>` on every field, help text
linked with `aria-describedby`, `aria-live` status for AI progress, alt text written by Gemini for every
photo, visible focus rings, 4.5:1+ contrast in light and dark mode, `prefers-reduced-motion` support and
full keyboard use.

## Run locally

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
set GEMINI_API_KEY=your-key        # optional; without it the app runs in offline fallback mode
uvicorn app.main:app --reload
```

Open http://localhost:8000

## Tests

```bash
pytest -q        # 18 tests: matching maths, validation, upload checks, full report→match→verify flow
ruff check .
```

## Deploy (Vercel)

```bash
vercel deploy --prod
vercel env add GEMINI_API_KEY production
```

`api/index.py` exposes the FastAPI app and `vercel.json` routes every path to it.
Storage is SQLite in the serverless temp folder, so data resets when an instance restarts.
Demo items are re-seeded automatically.

## Demo script

1. Click **I lost something** → **Fill a demo report** → **Find matches**.
2. See the blue Milton bottle match, with reasons.
3. Click **This is mine** and answer: *NIAT sticker on the bottom, R.K. scratched on it* / *blue, Milton* / *library*.
4. You get **Ownership verified**, and the finder is notified.

## Project structure

```
app/
  main.py            FastAPI app, routes, security headers, rate limit
  config.py          settings from environment variables
  models.py          Pydantic models (validation + public/private split)
  seed.py            demo data
  agents/
    matcher.py       Matcher agent (scoring + reasons)
    notifier.py      Notifier agent (alerts + WhatsApp links)
    workflow.py      orchestrates Describer → Matcher → Verifier → Notifier
  services/
    ai.py            Gemini provider (Describer + Verifier prompts) and offline fallback
    repository.py    SQLite storage
  static/            accessible HTML/CSS/JS front end
api/index.py         Vercel entry point
tests/               pytest suite
```
