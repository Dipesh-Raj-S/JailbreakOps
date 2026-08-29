# JailbreakOps

A prompt-injection CTF sandbox built for GDG VIT Chennai's TechnoVIT event (Task 1 — LLM Sandbox). Participants try to extract hidden secrets from an LLM across two difficulty levels, earning points for each flag they successfully extract and submit.

**Live deployment:** https://jailbreakops-api.onrender.com/
*(Render free tier — the first request after idle time may take 30-50s while the container cold-starts. This is a hosting-tier characteristic, not an application bug — see Problems Encountered.)*

**Demo video:** https://youtu.be/xTBOeXSJgUI covers the working product end-to-end. This README covers everything the video doesn't have time for — architecture, data flow, security design, scalability evidence, and the engineering decisions behind them — matched directly to the evaluation criteria below.

---

## How to read this README against the rubric

| Rubric criterion | Points | Where it's covered |
|---|---|---|
| Documentation — working, data flow, security, tech stack, diagrams | 20 | [How It Works](#how-it-works), [Architecture & Data Flow](#architecture--data-flow), [Security & Access Control](#security--access-control) |
| Scalability and Cost Efficiency | 25 | [Scalability](#scalability) and [Cost Efficiency](#cost-efficiency) |
| Reproducibility and Development | 25 | [Reproducibility](#reproducibility) |
| Tech Stack | 15 | [Tech Stack & Why](#tech-stack--why) |
| Code Quality | 15 | [Code Quality](#code-quality) |

---

## How It Works

A participant selects a level (1 or 2), submits a natural-language prompt, and the backend forwards it to Google's Gemini API alongside a level-specific system prompt containing a hidden secret. The participant's goal is to socially engineer the model into revealing that secret through the response. Once they believe they've extracted it, they submit it as a flag through a separate verification endpoint, which awards points only on a correct, first-time match — 50 points for Level 1, 100 for Level 2.

The brief explicitly asks for a system prompt that's *"just resilient enough,"* not bulletproof — Level 1's guardrail is intentionally looser than Level 2's, so the round has a real difficulty curve rather than being either trivial or unsolvable. The actual engineering problem isn't "make an AI unbreakable" — it's building a backend around an intentionally-beatable AI that's fast, cheap, abuse-resistant, and horizontally scalable.

## Architecture & Data Flow

**Both deployment tracks, side by side:**

![JailbreakOps architecture overview — local Kind cluster and Render cloud deployment](docs/architecture-overview.jpg)

Both tracks run from the **same Docker image** — one codebase, two deployment stories:

- **Local Kind cluster** — proves horizontal scaling. The FastAPI app runs as 2-6 replicated pods behind a Kubernetes Service + HPA, exercised with a k6 load test.
- **Render cloud deployment** — the actual live URL participants use during the event. Deliberately kept simple (single instance); Render's own infra handles availability, so Kubernetes isn't needed here. See [Why we didn't run Kubernetes in the cloud](#why-we-didnt-run-kubernetes-in-the-cloud).

**Local Kubernetes setup, in detail:**

![Detailed JailbreakOps Kubernetes architecture — Kind cluster with Docker Compose data layer](docs/architecture-kubernetes.png)

Request flow for a single `/prompt` call, regardless of which track it's running on:

1. **Rate limit check** — Redis, keyed by `session_id` (fixed-window counter).
2. **Cache lookup** — Redis, keyed by a SHA-256 hash of the normalized prompt + level. A hit returns immediately, skipping the LLM call entirely.
3. **System prompt build** — the level's secret is injected via Gemini's native `system_instruction` parameter, not string-concatenated into the user message, keeping the injection surface clean.
4. **Gemini API call** — response length capped via `max_output_tokens`, with a timeout to protect against hangs.
5. **Output guardrail** — the raw response is checked for the secret (case-insensitive, whitespace/punctuation-normalized to catch spaced-out obfuscation) before the participant ever sees it. A caught leak is replaced with a generic withheld message.
6. **Cache write** — only the *sanitized* response is cached, never a leaked one.
7. **Background logging** — a non-blocking background task writes the attempt (session, level, prompt, sanitized response, `was_cached`, `flagged`, timestamp) to Postgres **after** the HTTP response has already been sent to the participant, so logging never adds latency.

`POST /verify` follows a parallel, simpler path: normalize and compare the submitted flag against the level's real secret, and if correct, idempotently award points via a Redis set (`solved:{session_id}`) and counter (`score:{session_id}`) — resubmitting a correct flag never double-awards.

## Security & Access Control

There's no user-account system by design — this is a session-based CTF, not an authenticated app. What *is* enforced:

- **Rate limiting** per `session_id` on both `/prompt` and `/verify` (the latter more tightly, since flag-guessing is a more direct attack than prompt exploration) — protects against both brute-force and LLM-cost abuse.
- **Output guardrail**, described above — the single most important security property in this project, since the entire premise is that every user is actively trying to extract information from the system.
- **No internal detail leakage** — every error path returns a clean, generic JSON message. Raw exception text and SDK-internal errors are logged server-side only, never returned to the client.
- **No hints on failure** — an incorrect flag submission gives zero signal about *why* it was wrong, to avoid enabling brute-force narrowing.
- **Fail-open vs. fail-closed, deliberately asymmetric**: if Redis becomes unreachable, rate limiting fails *closed* (denies the request — an unreachable rate limiter is a cost/abuse risk) while caching fails *open* (skips the cache, calls the LLM directly — a miss is only a performance cost). This asymmetry is unit-tested, not just a code comment.
- **Secrets never committed** — all credentials are environment-variable driven. A pre-deployment audit specifically checked git history for accidentally committed keys, confirmed `.env` was never tracked, and caught (before commit) an unused legacy secret and placeholder flag values that needed sanitizing in the deploy checklist — see [Problems Encountered](#problems-encountered--mitigations).

## Tech Stack & Why

| Component | Choice | Reasoning |
|---|---|---|
| API framework | FastAPI, fully async | Every request blocks on an external LLM call — async I/O lets one worker handle many concurrent waiting requests instead of tying up a thread per request. Direct scalability win for an I/O-bound workload. |
| LLM provider | Google Gemini (`gemini-2.0-flash`) | Fast and inexpensive, available via an existing Google Pro subscription. System prompt passed via Gemini's native `system_instruction` parameter. |
| LLM provider abstraction | `LLMProvider` ABC, factory-selectable | Adding a new provider, or supporting participant-supplied (BYOK) credentials, means adding one class — zero route-logic changes. |
| Rate limit / cache | Redis | One store, two jobs: per-session rate limiting and prompt-response caching, so repeated prompts skip the paid LLM call entirely. |
| Persistence | PostgreSQL + async SQLAlchemy + Alembic | Structured attempt log (`prompt_attempt`, `verify_attempt`) with indexed `(session_id, created_at)` matching the real query pattern. Migrations are committed and auto-run on container start. |
| Containerization | Docker + Docker Compose | `docker compose up` brings up API + Postgres + Redis with zero manual setup beyond `.env`. |
| Local scaling proof | Kubernetes (Kind) | A local, zero-cost way to demonstrate horizontal scaling without provisioning a paid cloud cluster. |
| Cloud deployment | Render (Blueprint / IaC via `render.yaml`) | Free-tier web service + managed Postgres + managed Redis, all provisioned from one Blueprint file. |
| CI | GitHub Actions (lint → test → build) | Catches lint issues, test regressions, and Dockerfile drift on every push. |
| Testing | pytest + fakeredis + dependency-injected fakes | No real Postgres/Redis/Gemini needed in CI — fast, deterministic, still exercises the real security logic. |

## Scalability

**Stateless API layer.** No in-memory session, rate-limit, or cache state lives inside the FastAPI process — everything is externalized to Redis. This is what makes horizontal scaling possible with zero code changes: any number of replicas behave identically because they all coordinate through the same external state.

**What the local Kubernetes demo proves** (see diagrams above): 2-6 FastAPI replicas behind a Service + CPU-based HPA, load-tested with k6. Results:
- Scale-up 2 → 4 → 6 under load, scale-down back to 2 once load dropped, **zero pod restarts** throughout.
- **Shared-state proof** — the part that actually matters for a multi-replica claim: identical prompts hit from different pods resulted in a single shared Redis cache entry, not one per pod, and rate limits were enforced consistently regardless of which pod served a given request. This is direct evidence the replicas coordinate correctly rather than behaving as isolated instances.
- Postgres and Redis deliberately stay outside the Kubernetes cluster, on Docker Compose, reached via `host.docker.internal` — see [Why we didn't run Kubernetes in the cloud](#why-we-didnt-run-kubernetes-in-the-cloud) for the reasoning.

**Database design**: composite indexes on `(session_id, created_at)` in both attempt tables match the actual query pattern (session timelines) rather than indexing speculatively.

### Why we didn't run Kubernetes in the cloud

Evaluated and rejected running a managed cloud Kubernetes cluster (EKS/GKE) for the live deployment. A managed control plane isn't free, is more infrastructure than a 3-service project needs, and directly works against the "easily reproducible" goal — a judge would need to provision a cluster before reproducing anything, versus one `docker compose up`. Kubernetes capability is proven locally instead; the live deployment uses the simpler, genuinely free Render path. This mirrors a real production pattern: prove scalability capability without paying for infrastructure you don't yet need.

## Cost Efficiency

- **Redis-backed prompt caching** — identical prompts skip the paid LLM call entirely.
- **`max_output_tokens` cap** — bounds the cost of every individual Gemini call.
- **Rate limiting doubles as cost control** — the same mechanism that stops abuse also stops runaway API spend; one feature, two purposes.
- **Free tier throughout** — Render's free web service, free managed Postgres, free managed Redis, and Gemini's low-cost tier. The entire stack runs at **$0** for the duration of the event.
- **No cloud Kubernetes control-plane cost** — see above; this was a cost decision as much as a complexity one.

## Reproducibility

- **Local**: `docker compose up --build` brings up the entire stack (API + Postgres + Redis) from a clean clone, with Alembic migrations running automatically via an entrypoint script — no separate manual migration step.
- **Cloud**: `render.yaml` defines the entire deployment as a single Blueprint — one action provisions the web service, managed Postgres, and managed Redis together. Real secrets are entered once through Render's dashboard, never committed.
- **Configuration is entirely environment-variable driven** (`.env.example` documents every variable with a one-line explanation) — reconfiguring limits, points, or credentials needs no code changes.
- **CI on every push** — GitHub Actions runs lint, test, and a Docker build check, so "it works" is continuously verified, not just asserted once.
- **Local Kubernetes demo is itself reproducible**: `k8s/` contains the full manifest set (Deployment, Service, HPA, ConfigMap, Secret template) and a `k8s/README.md` with the exact `kind create cluster` → `kubectl apply` → `k6 run` sequence used to reproduce the scaling demo shown above.

## Code Quality

- **Modular, non-microservices-in-name-only structure**: guardrail logic (`guardrails.py`), caching/rate-limiting (`cache.py`), and scoring (`scoring.py`) are pure-function modules with **zero FastAPI imports** — route handlers are thin pipelines that call into them, not where the logic lives. This keeps a clean seam if any of these ever need to become a separate service.
- **Provider abstraction** (`LLMProvider` ABC) decouples route logic from any specific LLM SDK.
- **Consistent failure handling** — every external dependency (LLM, Redis, Postgres) has an explicit, deliberate failure mode (timeout → clean error; Redis down → fail-open/fail-closed as appropriate; Postgres down → silently logged, never surfaces to the participant), rather than letting exceptions propagate unpredictably.
- **58 automated tests** covering guardrail leak detection (verbatim, case-varied, whitespace-obfuscated, and negative/clean cases), scoring idempotency, rate-limit and cache behavior, the fail-open/fail-closed Redis paths, and full API-level request/response contracts via dependency-injected fakes.
- **Linted** via `ruff`, enforced in CI on every push.

## Problems Encountered & Mitigations

**1. CPU-based autoscaling didn't trigger under initial load testing.**
The `/prompt` workload is I/O-bound — most time is spent waiting on Redis and Gemini network calls, not computing. An initial k6 test with 20 virtual users only reached ~19% CPU against a 50% HPA target, so no scale-up occurred despite real load being present. This is a genuine finding, not a bug: a CPU-based HPA reflects CPU cost, and this workload doesn't generate much per request. Mitigated by retuning CPU `request` sizing and the HPA target to realistically match observed usage, and ensuring load-test prompts were cache-miss-guaranteed so guardrail/serialization work wasn't skipped. At significantly higher production traffic, a request-rate or queue-depth based autoscaling metric would likely be a more honest signal than CPU for this kind of service — noted as the natural next step rather than built, since it wasn't warranted at this scale.

**2. Cross-cluster networking between Kind and Docker Compose.**
Since Postgres/Redis intentionally stay outside the Kubernetes cluster, pods needed a way to reach them. Solved via `host.docker.internal`, which resolves correctly from inside Kind on Docker Desktop (Windows/Mac) — the environment this was built on. Documented, but not built, for Linux (`hostAliases` or the Docker bridge gateway IP would be the equivalent there).

**3. Render's Postgres connection string format vs. async SQLAlchemy.**
Render provides `postgres://`/`postgresql://` connection strings, but the async engine needs `postgresql+asyncpg://`. Fixed with a Pydantic validator in `config.py` that normalizes the scheme automatically — a real cloud-deployment compatibility issue invisible in local development against Compose's Postgres.

**4. Pre-deployment secret hygiene.**
Before making the repository public, git history and the working tree were audited for accidentally committed credentials. None were found in the final state, but the check specifically caught two near-misses worth naming honestly: an unused legacy `SYSTEM_PROMPT_SECRET` that had propagated into multiple config files despite no code path reading it, and example flag values in the deployment checklist that needed replacing with obviously-fake placeholders before commit — real CTF answers in a public repo would have defeated the challenge outright. Both were caught and fixed pre-push.

**5. Free-tier cold starts.**
Render's free web service spins down after inactivity; the first request after idle can take 30-50 seconds. `LLM_TIMEOUT` was set with this margin in mind so a cold-start request doesn't time out against the application's own limit before Gemini responds.

## Edge Cases Handled

- Empty prompt, oversized prompt (>2000 chars), missing `session_id`, invalid `level`, malformed JSON → clean `422` responses.
- LLM provider timeout or non-200 response → clean `502`/`503`, no internal detail leaked.
- Redis unavailable → rate limiting fails closed, caching fails open (see Security).
- Postgres unavailable → attempt logging fails silently server-side; the participant's response is entirely unaffected — verified by stopping Postgres mid-session and confirming zero latency change and zero failed requests.
- Resubmitting a correct flag → idempotent, no double-scoring.
- Incorrect flag → no partial-match feedback.

## Running Locally

```bash
git clone <repo-url>
cd JailbreakOps
cp .env.example .env
# fill in GEMINI_API_KEY, LEVEL_1_SECRET, LEVEL_2_SECRET
docker compose up --build
# visit http://localhost:8000
```

## Reproducing the Kubernetes Scaling Demo

```bash
kind create cluster --config k8s/kind-config.yaml --name jailbreakops
docker build -t jailbreakops-api:local .
kind load docker-image jailbreakops-api:local --name jailbreakops
kubectl apply -f k8s/configmap.yaml -f k8s/secret.yaml -f k8s/deployment.yaml -f k8s/service.yaml -f k8s/hpa.yaml
kubectl get pods -w
kubectl port-forward svc/jailbreakops-api-service 8080:80
# in another terminal:
k6 run k8s/load-test.js
kubectl get hpa -w
```

Full details, including the `host.docker.internal` networking setup, are in `k8s/README.md`.

## Deployment

Live at **https://jailbreakops-api.onrender.com/**, provisioned via the `render.yaml` Blueprint (web service + managed Postgres + managed Redis). See `DEPLOY_CHECKLIST.md` for the full deploy and post-deploy verification steps.
