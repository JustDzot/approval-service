from tests.conftest import SAMPLE_PAYLOAD


def _create(client, headers, **overrides):
    payload = {**SAMPLE_PAYLOAD, **overrides}
    resp = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=headers)
    assert resp.status_code == 201
    return resp.json()


def test_get_single_request(client, full_access_headers):
    created = _create(client, full_access_headers)
    resp = client.get(f"/api/v1/workspaces/ws_1/approval-requests/{created['id']}", headers=full_access_headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == created["id"]


def test_get_unknown_request_returns_404(client, full_access_headers):
    resp = client.get("/api/v1/workspaces/ws_1/approval-requests/areq_does_not_exist", headers=full_access_headers)
    assert resp.status_code == 404


def test_list_returns_all_requests_in_workspace(client, full_access_headers):
    _create(client, full_access_headers, sourceId="pub_1")
    _create(client, full_access_headers, sourceId="pub_2")

    resp = client.get("/api/v1/workspaces/ws_1/approval-requests", headers=full_access_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2
    assert len(body["items"]) == 2


def test_list_filters_by_status(client, full_access_headers):
    a = _create(client, full_access_headers, sourceId="pub_1")
    _create(client, full_access_headers, sourceId="pub_2")

    client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{a['id']}/approve",
        json={"comment": "ok"},
        headers=full_access_headers,
    )

    resp = client.get("/api/v1/workspaces/ws_1/approval-requests?status=approved", headers=full_access_headers)
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == a["id"]

    resp_pending = client.get("/api/v1/workspaces/ws_1/approval-requests?status=pending", headers=full_access_headers)
    assert resp_pending.json()["total"] == 1


def test_list_pagination(client, full_access_headers):
    for i in range(5):
        _create(client, full_access_headers, sourceId=f"pub_{i}")

    resp = client.get("/api/v1/workspaces/ws_1/approval-requests?limit=2&offset=0", headers=full_access_headers)
    body = resp.json()
    assert body["total"] == 5
    assert len(body["items"]) == 2
    assert body["limit"] == 2
    assert body["offset"] == 0
