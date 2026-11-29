from app.agents.risk_engine import assess
from app.rag.retriever import PolicyRetriever, reciprocal_rank_fusion


def test_policy_retrieval_cites_relevant_sections():
    r = PolicyRetriever("data/policies")
    cites = [h.chunk.citation for h in r.search("approve my own request", 2)]
    assert cites[0].startswith("PAM-001 §5")
    cites = [h.chunk.citation for h in r.search("VPN login failing", 2)]
    assert cites[0].startswith("IR-002 §2")


def test_rrf_prefers_consensus():
    assert reciprocal_rank_fusion([[0, 1, 2], [1, 0, 2]])[:2] in ([0, 1], [1, 0])
    assert reciprocal_rank_fusion([[2, 1, 0], [1, 2, 0], [1, 0, 2]])[0] == 1


def _risk(**kw):
    base = dict(department="IT", is_active=True, justification="Needed to support the on-call rota", existing=[])
    base.update(kw)
    return assess(**base)


def test_tier0_admin_is_high():
    assert _risk(resource="production-db", requested_role="admin").tier == "high"


def test_department_mismatch_is_at_least_medium():
    r = _risk(resource="finance-db", requested_role="read-only")
    assert r.tier in {"medium", "high"}
    assert any(h["rule"] == "department_mismatch" for h in r.rule_hits)


def test_tier2_read_is_auto_approvable():
    assert _risk(resource="wiki", requested_role="read-only").auto_approvable


def test_weak_justification_blocks_auto_approval():
    assert not _risk(resource="wiki", requested_role="read-only", justification="pls").auto_approvable
