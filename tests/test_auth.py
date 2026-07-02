from tests.conftest import SAMPLE_PAYLOAD, auth_headers


def test_missing_auth_headers_returns_401(client):
    resp = client.post("/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD)
    assert resp.status_code == 401


def test_workspace_header_mismatch_returns_403(client):
    headers = auth_headers(user_id="usr_1", workspace_id="ws_2", actions=["approval:create"])
    resp = client.post("/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=headers)
    assert resp.status_code == 403


def test_missing_permission_returns_403(client):
    headers = auth_headers(user_id="usr_1", workspace_id="ws_1", actions=["approval:read"])
    resp = client.post("/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=headers)
    assert resp.status_code == 403


def test_read_only_user_cannot_decide(client, full_access_headers):
    create_resp = client.post(
        "/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=full_access_headers
    )
    req_id = create_resp.json()["id"]

    reader_headers = auth_headers(user_id="usr_reader", workspace_id="ws_1", actions=["approval:read"])
    resp = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{req_id}/approve",
        json={"comment": "lgtm"},
        headers=reader_headers,
    )
    assert resp.status_code == 403
