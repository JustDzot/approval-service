from tests.conftest import SAMPLE_PAYLOAD


def _create(client, headers):
    resp = client.post("/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=headers)
    assert resp.status_code == 201
    return resp.json()


def test_approve_success(client, full_access_headers):
    req = _create(client, full_access_headers)
    resp = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{req['id']}/approve",
        json={"comment": "Approved"},
        headers=full_access_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "approved"
    assert body["decisionNote"] == "Approved"
    assert body["decidedBy"] == "usr_admin"
    assert body["decidedAt"] is not None


def test_approve_without_comment_is_allowed(client, full_access_headers):
    req = _create(client, full_access_headers)
    resp = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{req['id']}/approve",
        json={},
        headers=full_access_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"


def test_reject_requires_reason(client, full_access_headers):
    req = _create(client, full_access_headers)
    resp = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{req['id']}/reject",
        json={},
        headers=full_access_headers,
    )
    assert resp.status_code == 422


def test_reject_success(client, full_access_headers):
    req = _create(client, full_access_headers)
    resp = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{req['id']}/reject",
        json={"reason": "Brand tone is wrong"},
        headers=full_access_headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "rejected"
    assert body["decisionNote"] == "Brand tone is wrong"


def test_cancel_success(client, full_access_headers):
    req = _create(client, full_access_headers)
    resp = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{req['id']}/cancel",
        json={"reason": "Draft was removed"},
        headers=full_access_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"


def test_cannot_transition_out_of_final_state(client, full_access_headers):
    req = _create(client, full_access_headers)
    client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{req['id']}/approve",
        json={"comment": "Approved"},
        headers=full_access_headers,
    )

    for endpoint, payload in [
        ("approve", {"comment": "again"}),
        ("reject", {"reason": "changed my mind"}),
        ("cancel", {"reason": "changed my mind"}),
    ]:
        resp = client.post(
            f"/api/v1/workspaces/ws_1/approval-requests/{req['id']}/{endpoint}",
            json=payload,
            headers=full_access_headers,
        )
        assert resp.status_code == 409, endpoint


def test_decide_on_unknown_request_returns_404(client, full_access_headers):
    resp = client.post(
        "/api/v1/workspaces/ws_1/approval-requests/areq_does_not_exist/approve",
        json={"comment": "x"},
        headers=full_access_headers,
    )
    assert resp.status_code == 404


def test_cancel_requires_cancel_action_not_decide(client, full_access_headers):
    req = _create(client, full_access_headers)
    from tests.conftest import auth_headers

    decide_only = auth_headers(user_id="usr_x", workspace_id="ws_1", actions=["approval:read", "approval:decide"])
    resp = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{req['id']}/cancel",
        json={"reason": "no cancel permission"},
        headers=decide_only,
    )
    assert resp.status_code == 403
