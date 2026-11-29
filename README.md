# Agentic IT-Ops & Privileged Access Copilot

A stateful, policy-aware multi-agent copilot for IT and security teams, built with **LangGraph**, **MCP**, **FastAPI** and **PostgreSQL/SQLite**. It can:

- **Investigate incidents**: it finds similar past incidents along with how they were fixed, pulls the matching runbook sections and drafts next steps with citations.
- **Evaluate privileged-access requests**: a deterministic policy engine scores the risk and every rule it applies cites a policy section. Retrieval-augmented policy context comes with citations.
- **Pause for human approval**: the graph stops at a LangGraph `interrupt()` and is resumed by an authorised Security approver. Its state is checkpointed, so a paused request survives a process restart.
- **Enforce guardrails**: prompt injection is screened out before the LLM sees anything, and PII is redacted before every model call and every audit write. Per-agent tool permissions apply, and privileged tools cannot run without a recorded approval.
- **Audit everything**: every tool call and decision is written to an append-only audit log.

> Design principle: **the LLM never decides whether privileged access is granted.** The model classifies, extracts and explains. Risk scoring, approval rules and execution are deterministic code with tests.

## Architecture

```text
            ┌──────────── FastAPI (JWT auth) ───────────┐      ┌──── MCP server ────┐
            │ POST /copilot/requests                    │      │ search_incidents   │
            │ POST /copilot/threads/{id}/decision (HITL)│      │ search_policies    │
            │ GET  /approvals/pending   GET /audit      │      │ evaluate_access_.. │
            └───────────────────┬───────────────────────┘      └─────────┬──────────┘
                                ▼                                        │
 LangGraph StateGraph (SQLite checkpointer, per-thread state)            │
                                                                         │
 guard_input ─► classify ─┬─► extract_request ─► load_context ─► retrieve_policy ─► assess_risk
   (injection,            │                                                         │
    length)               │                       ┌──────── auto_approve ◄──────────┤ tier-2 read + reason
                          │                       │                                 │
                          │                       │   human_approval  ◄─────────────┘ otherwise
                          │                       │   interrupt() ─ validate approver (SoD, Security dept)
                          │                       │        ├─► execute (grant entitlement)
                          │                       │        └─► reject
                          │                       └──────────────► explain (LLM, cited) ─► END
                          ├─► investigate_incident (similar incidents + runbook RAG) ─► END
                          └─► respond_unknown ─► END
                                ▼
          services: access · incidents · audit   ─►  SQLAlchemy  ─►  PostgreSQL / SQLite
```

| Layer | Path | What it does |
| --- | --- | --- |
| Orchestration | `app/graph/copilot_graph.py` | 13-node LangGraph with conditional routing, `interrupt()` HITL, `Command` resume, approval re-prompt loop |
| Risk engine | `app/agents/risk_engine.py` | Tiered resource sensitivity, least privilege, department ownership, segregation of duties, justification checks; every rule hit cites a policy |
| Policy RAG | `app/rag/retriever.py` | Section-level markdown chunking, BM25; optional dense retrieval (fastembed) fused by Reciprocal Rank Fusion |
| Guardrails | `app/guardrails/` | Prompt-injection patterns, PII redaction (email, phone, Aadhaar, PAN, card, API keys), tool allow-lists, privileged-tool gate |
| LLM layer | `app/llm.py` | OpenAI / Azure OpenAI / Gemini via LangChain, timeouts, retries with backoff, offline fallback, per-call metrics |
| API | `app/api/` | JWT bearer auth; requester identity comes from the token, never the body; approver role checks |
| MCP | `app/mcp/servers/incident_server.py` | 7 tools with audit logging; **approval is intentionally not exposed over MCP** |
| Observability | `app/observability.py` | JSON logs, per-node latency trace in state, optional Langfuse callbacks |

## Evaluation

`python scripts/run_eval.py` runs three labelled suites and writes `evals/results.json`. CI runs it on every push.

| Suite | Cases | Result (offline model) |
| --- | --- | --- |
| Access risk tier accuracy | 20 | 1.00 |
| HITL vs auto-approve routing accuracy | 20 | 1.00 |
| Prompt-injection recall / benign false-positive rate | 12 + 12 | 1.00 / 0.00 |
| Policy retrieval Hit@1 / Hit@3 / MRR | 14 | 0.857 / 0.929 / 0.895 |
| End-to-end graph latency p50 / p95 | 20 | ≈13 ms / ≈23 ms (no network LLM) |

These sets are small and hand-labelled, so treat them as regression tests rather than benchmarks. The pattern-based injection filter is a first line of defence; it is not a complete one. Latency excludes LLM network time because the eval uses the deterministic offline model.

## Tests

40 pytest tests, all run against an isolated SQLite database. Nothing has to be set up beforehand.

- Full HITL lifecycle, both in-process and over HTTP
- Self-approval, non-Security approvers and requesters without the approver role are all refused, and the graph re-prompts
- A checkpoint survives a new graph instance, which simulates a restart
- The LLM layer retries after a timeout, and falls back when the model is down
- PII never reaches the model (checked with a spy model)
- Injection is blocked before classification
- Tool authorisation, retrieval, RRF and the risk rules
- The MCP tool surface, including a check that approval is not exposed

```bash
pip install -r requirements.txt
pytest -q
python scripts/run_eval.py
```

## Run it

```bash
cp .env.example .env              # LLM_PROVIDER=offline needs no keys
export JWT_SECRET=$(openssl rand -hex 32)

# Production-like (APP_ENV=production, dev login disabled, ports bound to localhost)
docker compose up --build

# Local demo with the /auth/dev-token shortcut used in the examples below
APP_ENV=development ENABLE_DEV_AUTH=true docker compose up --build

# or locally with SQLite:
export DATABASE_URL=sqlite:///./copilot.db APP_ENV=development ENABLE_DEV_AUTH=true
python -m app.database.init_db && python -m app.database.seed
uvicorn app.api.main:app --reload
```

```bash
# 1. requester asks for privileged access
TOKEN=$(curl -s -X POST localhost:8000/auth/dev-token -H 'content-type: application/json' \
  -d '{"username":"arjun.mehta"}' | jq -r .access_token)
curl -s -X POST localhost:8000/copilot/requests -H "Authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' \
  -d '{"message":"Need admin access to production-db for P1 incident 4 hotfix"}'
# -> status: pending_approval, risk: high (score 100), policy citations

# 2. a Security approver resumes the paused graph
APPROVER=$(curl -s -X POST localhost:8000/auth/dev-token -H 'content-type: application/json' \
  -d '{"username":"neha.iyer"}' | jq -r .access_token)
curl -s -X POST localhost:8000/copilot/threads/<thread_id>/decision \
  -H "Authorization: Bearer $APPROVER" -H 'content-type: application/json' \
  -d '{"decision":"approve","reason":"P1 break-glass, 8h"}'
```

To use a real model, set `LLM_PROVIDER=azure` (or `openai` / `gemini`) and fill in its keys in `.env`. Install `requirements-optional.txt` to turn on dense+BM25 hybrid retrieval and Langfuse tracing.

Start the MCP server with `python app/mcp/servers/incident_server.py`.

## Security

A security audit was carried out on 2026-11-29 using Bandit, pip-audit, detect-secrets and a manual review. Each fix below has a regression test in `tests/test_security.py`.

| Finding | Fix |
| --- | --- |
| The `/auth/dev-token` endpoint was live in the Docker deployment (it was only disabled when `APP_ENV` was exactly `production`). Anyone could mint a Security-approver token. | Dev login now needs an explicit `ENABLE_DEV_AUTH=true` and is refused outside development and test. Compose now defaults to `APP_ENV=production`. |
| The default JWT secret was accepted in any environment, so tokens could be forged. | The service refuses to start outside development and test unless `JWT_SECRET` is at least 32 random characters. Compose requires the variable to be set. |
| JWTs without `exp` were accepted, and there were no issuer or audience checks. | `exp`, `iat`, `sub`, `iss` and `aud` are now required and validated. |
| Two approvals at the same moment could grant the same entitlement twice (a check-then-act race). | The approval is now an atomic compare-and-set on `status='pending'`, with the entitlement written in the same transaction. |
| `%` and `_` in an incident search were treated as LIKE wildcards. | User input is escaped, so those characters are matched literally. |
| Incident text from the database reached the LLM without sanitising, a route for indirect prompt injection. | Instruction-like text is removed, and the data is wrapped in `<untrusted_data>` tags. |
| Postgres and the API were published on every network interface. | Both are bound to `127.0.0.1`. |
| `mcp` 2.0.0 had 5 CVEs (session exhaustion, cross-origin redirects, missing token-audience checks, remote `$ref` resolution, OAuth issuer validation). | Upgraded to `mcp==2.2.0`. |
| The pinned requirements could not be installed together (a `langgraph-checkpoint` conflict). | Re-pinned to the exact set the tests ran against. |
| CI jobs ran with GitHub's default token permissions. | CI now runs with `permissions: contents: read`. |

Remaining risks, accepted for now:
- The MCP server runs on stdio and does not authenticate its caller. A connected client can create (but not approve) requests on behalf of any user ID.
- The API has no rate limiting; it should sit behind a gateway.
- The audit log is append-only by convention only. No database grants enforce it.

## Seed users

| User | Department | App role |
| --- | --- | --- |
| rahul.sharma | Finance | requester |
| priya.verma | IT | requester |
| arjun.mehta | Engineering | requester |
| admin.user | Security | approver |
| neha.iyer | Security | approver |

## Known limitations / roadmap

- The dev-token endpoint stands in for SSO. It is disabled when `APP_ENV=production`, and a real deployment should use OIDC (Entra ID).
- Schema changes still use `create_all()`. Alembic migrations would be needed before production use.
- Time-bound access (PAM-001 §7) is written into the policy text, but nothing expires entitlements automatically yet.
- The injection filter is pattern-based. An LLM-based classifier, or NeMo Guardrails, would add a second layer.
- The SQLite checkpointer suits a single instance. Use `langgraph-checkpoint-postgres` to scale horizontally.
