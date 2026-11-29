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

33 pytest tests, all run against an isolated SQLite database. Nothing has to be set up beforehand.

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
docker compose up --build         # Postgres + API on :8000
# or locally with SQLite:
DATABASE_URL=sqlite:///./copilot.db python -m app.database.init_db
DATABASE_URL=sqlite:///./copilot.db python -m app.database.seed
DATABASE_URL=sqlite:///./copilot.db uvicorn app.api.main:app --reload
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
