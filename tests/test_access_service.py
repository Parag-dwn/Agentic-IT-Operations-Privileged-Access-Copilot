import pytest

from app.services.access_service import (
    approve_access_request,
    create_access_request,
    get_access_request,
    get_user_context,
    reject_access_request,
)
from tests.conftest import uid


def test_access_request_lifecycle_grants_entitlement():
    user_id = uid("rahul.sharma")
    request = create_access_request(user_id, "wiki", "reader", "low", justification="docs")
    assert request["status"] == "pending"
    assert get_access_request(request["id"])["status"] == "pending"

    approved = approve_access_request(request["id"], "admin.user")
    assert approved["status"] == "approved"
    assert {"resource": "wiki", "role": "reader"} in get_user_context(user_id)["entitlements"]

    with pytest.raises(ValueError, match="already approved"):
        approve_access_request(request["id"], "neha.iyer")


def test_rejects_invalid_risk():
    with pytest.raises(ValueError, match="Invalid risk"):
        create_access_request(uid("rahul.sharma"), "wiki", "reader", "critical")


def test_self_approval_is_blocked():
    req = create_access_request(uid("admin.user"), "iam-admin", "admin", "high")
    with pytest.raises(PermissionError, match="Segregation of duties"):
        approve_access_request(req["id"], "admin.user")


def test_reject_does_not_grant():
    user_id = uid("arjun.mehta")
    req = create_access_request(user_id, "production-db", "admin", "high")
    out = reject_access_request(req["id"], "neha.iyer", "No incident reference")
    assert out["status"] == "rejected"
    ents = get_user_context(user_id)["entitlements"]
    assert {"resource": "production-db", "role": "admin"} not in ents
