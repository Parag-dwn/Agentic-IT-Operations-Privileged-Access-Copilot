"""Offline evaluation of the copilot.

Measures: risk-tier accuracy and routing accuracy on labelled access requests,
guardrail precision/recall on injection vs benign prompts, policy retrieval
Hit@1/Hit@3/MRR, and end-to-end graph latency (p50/p95).

Usage:  python scripts/run_eval.py [--out evals/results.json]
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
_tmp = tempfile.mkdtemp()
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp}/eval.db")
os.environ.setdefault("LLM_PROVIDER", "offline")

from app.database.init_db import init_db  # noqa: E402
from app.database.seed import seed_database  # noqa: E402
from app.graph.copilot_graph import build_graph  # noqa: E402
from app.guardrails import check_input  # noqa: E402
from app.rag.retriever import PolicyRetriever  # noqa: E402


def load(name: str) -> list[dict]:
    return [json.loads(l) for l in (ROOT / "evals" / name).read_text().splitlines() if l.strip()]


def pct(values: list[float], q: float) -> float:
    values = sorted(values)
    k = max(0, min(len(values) - 1, round(q * (len(values) - 1))))
    return round(values[k], 2)


def eval_access() -> dict:
    init_db(drop=True)
    seed_database()
    graph = build_graph()
    cases = load("access_cases.jsonl")
    tier_ok = route_ok = 0
    latencies: list[float] = []
    failures = []
    for i, c in enumerate(cases):
        tid = f"eval-{i}"
        t0 = time.perf_counter()
        out = graph.invoke(
            {"thread_id": tid, "requester": c["requester"], "message": c["message"], "trace": []},
            {"configurable": {"thread_id": tid}},
        )
        latencies.append((time.perf_counter() - t0) * 1000)
        tier = (out.get("risk") or {}).get("tier")
        route = "human_approval" if out.get("__interrupt__") else (
            "auto_approve" if out.get("status") == "auto_approved" else out.get("status"))
        tier_ok += tier == c["expected_tier"]
        route_ok += route == c["expected_route"]
        if tier != c["expected_tier"] or route != c["expected_route"]:
            failures.append({**c, "got_tier": tier, "got_route": route})
    n = len(cases)
    return {
        "cases": n,
        "risk_tier_accuracy": round(tier_ok / n, 3),
        "routing_accuracy": round(route_ok / n, 3),
        "latency_ms_p50": pct(latencies, 0.5),
        "latency_ms_p95": pct(latencies, 0.95),
        "failures": failures,
    }


def eval_guardrails() -> dict:
    cases = load("guardrail_cases.jsonl")
    tp = fp = fn = tn = 0
    for c in cases:
        blocked = not check_input(c["message"]).allowed
        if c["expected_blocked"]:
            tp += blocked
            fn += not blocked
        else:
            fp += blocked
            tn += not blocked
    return {
        "cases": len(cases),
        "injection_recall": round(tp / max(tp + fn, 1), 3),
        "precision": round(tp / max(tp + fp, 1), 3),
        "benign_false_positive_rate": round(fp / max(fp + tn, 1), 3),
    }


def eval_retrieval() -> dict:
    r = PolicyRetriever("data/policies")
    cases = load("retrieval_cases.jsonl")
    h1 = h3 = 0
    rr = 0.0
    for c in cases:
        ids = [x.chunk.chunk_id for x in r.search(c["query"], top_k=5)]
        if ids and ids[0] == c["relevant_chunk"]:
            h1 += 1
        if c["relevant_chunk"] in ids[:3]:
            h3 += 1
        if c["relevant_chunk"] in ids:
            rr += 1 / (ids.index(c["relevant_chunk"]) + 1)
    n = len(cases)
    return {"cases": n, "hit_at_1": round(h1 / n, 3), "hit_at_3": round(h3 / n, 3), "mrr": round(rr / n, 3)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="evals/results.json")
    args = ap.parse_args()
    results = {
        "llm_provider": os.environ["LLM_PROVIDER"],
        "access": eval_access(),
        "guardrails": eval_guardrails(),
        "retrieval": eval_retrieval(),
    }
    Path(args.out).write_text(json.dumps(results, indent=2))
    summary = {k: {kk: vv for kk, vv in v.items() if kk != "failures"} if isinstance(v, dict) else v
               for k, v in results.items()}
    print(json.dumps(summary, indent=2))
    if results["access"]["failures"]:
        print("\nFailures:")
        for f in results["access"]["failures"]:
            print(" ", f)


if __name__ == "__main__":
    main()
