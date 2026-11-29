from fastapi.testclient import TestClient

from app.api import main
from app.graph.copilot_graph import build_graph


def client():
    main.set_graph(build_graph())
    return TestClient(main.app)


def token(c, user):
    return {"Authorization": "Bearer " + c.post("/auth/dev-token", json={"username": user}).json()["access_token"]}


def test_end_to_end_hitl_over_http():
    c = client()
    r = c.post("/copilot/requests", json={"message": "Need admin access to production-db for incident 4"},
               headers=token(c, "arjun.mehta"))
    body = r.json()
    assert r.status_code == 200 and body["status"] == "pending_approval"
    tid = body["thread_id"]

    # requester cannot approve: lacks approver role
    assert c.post(f"/copilot/threads/{tid}/decision", json={"decision": "approve"},
                  headers=token(c, "arjun.mehta")).status_code == 403

    assert len(c.get("/approvals/pending", headers=token(c, "neha.iyer")).json()) == 1
    r = c.post(f"/copilot/threads/{tid}/decision", json={"decision": "approve", "reason": "P1"},
               headers=token(c, "neha.iyer"))
    assert r.status_code == 200 and r.json()["status"] == "approved"
    audit = c.get(f"/audit?thread_id={tid}", headers=token(c, "neha.iyer")).json()
    assert {"grant_entitlement", "evaluate_access_risk"} <= {a["tool"] for a in audit}


def test_requires_auth():
    c = client()
    assert c.post("/copilot/requests", json={"message": "hi"}).status_code == 401
    assert c.post("/copilot/requests", json={"message": "hi"},
                  headers={"Authorization": "Bearer nope"}).status_code == 401


def test_requester_cannot_read_audit():
    c = client()
    assert c.get("/audit", headers=token(c, "rahul.sharma")).status_code == 403
