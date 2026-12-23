# KAIROS (v5 — Landing Page & Motion UI)

**Multi-provider AI task assistant, creative studio, and hybrid ML/LLM agent** built with **FastAPI (native SSE)**, **React (Vite)**, **PostgreSQL (Neon)**, **Redis (Upstash)**, **Google Gemini / Groq / OpenRouter / Local Ollama**, **custom from-scratch scikit-learn ML models**, **Pyodide WebAssembly**, **Alembic**, **Docker**, and **GitHub Actions CI**.

## Architecture

```mermaid
flowchart LR
  UI["React (Vite) UI\nChat · Studio (Pyodide) · Calendar · Notes · Insights"] -->|Bearer JWT + POST SSE| API["FastAPI 0.135+\n(fastapi.sse)"]
  API --> ML["From-Scratch Local ML (<1 ms, 0 tokens)\nIntent Router + Injection Guard (pure-Python JSON)"]
  API --> RL["CacheService\nUpstash Redis / In-Memory Fallback"]
  API --> AG["Multi-Provider Agent Loop\nAuto-Failover: Gemini -> Groq -> OpenRouter (+ Ollama)"]
  AG --> VAL["Pydantic Strict Validation\n(extra='forbid')"]
  VAL --> SAFE["Safe Tools\nweb_search (cached + ML-scanned) · Notes · Calendar · Artifacts"]
  VAL --> GATE["HITL Approval Gate\ndelete_note · delete_calendar_event"]
  API --> DB[("PostgreSQL (Neon)\n9 tables + Alembic 0001-0003")]
```

## Key Features

- **Multi-Provider Model Switcher + Cross-Provider Failover:** Choose **Auto**, **Google Gemini** (`gemini-3.8-flash`, `gemini-3.5-flash-lite`), **Groq** (`openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`), **OpenRouter** (`openrouter/free`, `nvidia/nemotron-3.5-super-vl:free`), or **Local Ollama** (`http://localhost:11434/v1`). Uses `httpx` directly against OpenAI-compatible SSE endpoints (zero extra heavy SDK). Vision attachments automatically filter failover to vision-capable models.
- **From-Scratch Local ML Models (No Pretrained Weights):** Trained with `scikit-learn` (`TfidfVectorizer` + `LogisticRegression`) in `ml/train.py`, evaluated with 5-fold Stratified Cross-Validation, and **exported to pure-Python JSON weights** (`backend/app/ml_models/*.json`, ~276 KB total!) so FastAPI serves intent & prompt-injection scores in <1 ms on Render's 512 MB free tier with zero numpy/scipy runtime bloat. Also scans untrusted `web_search` snippets for indirect prompt injection.
- **Word-by-Word Native FastAPI SSE Streaming:** Streams both Gemini (`generate_content_stream`) and OpenAI-compatible (`/chat/completions` SSE) token deltas live over `POST /api/chat/stream`, resetting preamble drafts cleanly before tool calls.
- **Code & Text Studio + In-Browser Python (Pyodide 3.14):** Generate Python/C++/JS/SQL code, Markdown docs, or live interactive **HTML/CSS/JS widgets** (`<iframe sandbox="allow-scripts">`). Execute Python artifacts straight inside the browser using a lazy-loaded module Web Worker (`frontend/public/pyodide-worker.js`) with a hard **Stop** button.
- **Multimodal Screenshot Upload:** Attach or paste (`Ctrl+V`) PNG/JPEG/WebP screenshots (up to 4 MB) for vision-capable models (automatically disabled on text-only models).
- **Redis Caching, Rate Limiting & Idempotency:** Upstash Redis (`rediss://...`) TTL caching for `web_search` (`CACHE HIT` badges), sliding-window rate limits, and 120s `Idempotency-Key` deduplication with clean in-memory fallback.
- **HITL Approval Gate & Observability:** Pauses `delete_note`/`delete_calendar_event` for explicit user approval in chat. `Insights & Logs` shows KPIs, p50/p95 latency, provider failover stats, estimated cost per 1K runs (including the Jan 1, 2027 `gemini-3.8-flash` rate step-up), and live Local ML CV metrics.
- **One-Click Recruiter Demo Workspace:** Seeds a working sample account with a live Pomodoro widget, runnable Pyodide Python demo, Redis `CACHE HIT`, validation-error recovery trace, and Groq failover log.

## From-Scratch Local ML Evaluation (5-Fold Stratified CV)

Trained locally with `python ml/train.py` (parity against scikit-learn `predict_proba` verified `< 5e-5` max difference):

| Model | Samples | Features | Model Size | Accuracy | Key Metrics |
| --- | --- | --- | --- | --- | --- |
| **Intent Router** (7-class) | 216 | 2374 | 217.8 KB | **89.35%** | Macro P `0.901` / R `0.892` / F1 `0.894` |
| **Prompt-Injection Guard** (binary) | 124 | 1678 | 58.5 KB | **93.55%** | P `0.981` / R `0.879` / F1 `0.927` / ROC-AUC **`0.986`** |

Retrain any time after editing `ml/intent_dataset.csv` or `ml/injection_dataset.csv`:

```bash
python ml/train.py
```

## Free Multi-Provider Rate-Limit Notes (Late 2026)

| Provider | Free Allowance Notes | Vision |
| --- | --- | --- |
| **Google Gemini** | Free tier on `gemini-3.8-flash` & Flash-Lite (no card); prompts may be used to improve Google products | Yes |
| **Groq** | Updated Dec 14, 2026: 10 RPM / 100 RPD / 8K TPM / 200K TPD on `gpt-oss-120b`, `gpt-oss-20b`, `qwen3.8-27b` | No (text/tools) |
| **OpenRouter** | `openrouter/free` auto-router & `:free` variants: 20 RPM / 50 RPD (1,000 RPD after $10 credit) | Model-dependent |
| **Ollama (Local)** | Unlimited offline on your hardware (`http://localhost:11434/v1`); plug in any pulled or QLoRA/GGUF fine-tune | Model-dependent |

## Production Issues Caught & Fixed

1. **`503 UNAVAILABLE` high-demand spikes:** Solved with exponential backoff + jitter, ordered Gemini fallbacks, and cross-provider failover (`Gemini -> Groq -> OpenRouter`).
2. **`400 INVALID_ARGUMENT: Role 'tool' is not supported`:** Fixed Gemini multi-turn function responses to use `role="user"` while preserving OpenAI-spec `role="tool"` exclusively in the Groq/OpenRouter/Ollama adapter, backed by pytest regression guards.
3. **Groq OpenAI-compat rejections:** Omitted unsupported `logprobs`, `logit_bias`, `top_logprobs`, and `messages[].name` fields, kept `n=1`, and ensured `temperature > 0`.
4. **Render 512 MB RAM & pickle fragility:** Exported scikit-learn TF-IDF + LogisticRegression weights to compact JSON for zero-dependency pure-Python inference.

## Quick Local Run (Windows Command Prompt)

```cmd
cd backend
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -v
python ..\evals\run_eval.py --mode mock
python ..\ml\train.py --check
copy .env.example .env
python -m uvicorn app.main:app --reload
```

Second Command Prompt window:

```cmd
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

## Using a Local / Custom Fine-Tuned Model (Ollama)

1. Install Ollama from `https://ollama.com` and pull a tool-capable model sized for your PC RAM/VRAM (e.g., `ollama pull lfm3:1.7b` for 8 GB laptops or `ollama pull qwen3.5:9b` for 16 GB RAM).
2. In `backend/.env`, set `OLLAMA_ENABLED=true` and `OLLAMA_MODEL=qwen3.5:9b` (or your custom `Modelfile` tag exported from Unsloth/QLoRA GGUF).
3. Restart the backend and select **Local Ollama** in the Chat or Studio dropdown.
*(On hosted Render Free, `OLLAMA_ENABLED` stays `false` because Render's 512 MB container cannot host a 3B–9B LLM or reach your PC's `localhost`.)*

## Free Git-Backed Deployment (Neon + Upstash Redis + Render)

1. **GitHub:** Push to a public repo named `kairos` (GitHub Actions CI runs `ruff`, `ml/train.py --check`, `pytest`, offline evals, and Vite build).
2. **Neon Postgres (`https://neon.com`):** Create a free project and copy its `postgresql://...` connection string.
3. **Upstash Redis (`https://upstash.com`, optional):** Create a free Redis DB (250 MB / 500K commands/mo) and copy its `rediss://...` TLS URL.
4. **Free LLM Keys:** Fresh `GEMINI_API_KEY` (`aistudio.google.com/apikey`), optional `GROQ_API_KEY` (`console.groq.com/keys`), optional `OPENROUTER_API_KEY` (`openrouter.ai/keys`).
5. **Render Blueprint:** Open **Render Dashboard -> New -> Blueprint**, select your repo, paste env vars, and after `kairos-web` deploys, update `CORS_ORIGINS` on `kairos-api` to your exact frontend URL (no trailing slash).

## v5 Frontend Revamp & Fixes

- **Animated Obsidian-Violet Landing Page (`LandingPage.jsx`):** Floating glass pill navbar, hero with glowing gradient headline and animated Border-Beam live preview, 6-card cursor-tracking Spotlight Bento grid, animated hybrid ML/LLM pipeline beam, 3-column Stack Tiers (`$0` Local Dev / Cloud Free Stack / Private Ollama), live `/health` telemetry + Quick Prompt launcher leading seamlessly into Sign Up / Demo Workspace.
- **Dark Animated Background (`AmbientBackground.jsx`):** GPU-drifting aurora nebula orbs, radial-masked perspective grid, animated SVG light beams, and a subtle interactive neural starfield canvas honoring `prefers-reduced-motion`.
- **Motion for React (`motion` v15, `motion/react`):** Wrapped in `<MotionConfig reducedMotion="user">` with spring `layoutId` tab indicators, smooth `AnimatePresence` transitions, and animated Insights KPI bars.
- **Bundled Fixes from v4 Local Testing:** Fixed raw string literals in `backend/tests/test_v4_ml_and_providers.py`, made `numpy`/`sklearn` imports lazy in `ml/train.py` (so `python ml/train.py --check` works without ML packages installed), and fixed two escaped `\n` string literals in `StudioPanel.jsx`.
