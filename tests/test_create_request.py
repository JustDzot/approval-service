from tests.conftest import SAMPLE_PAYLOAD


def test_create_approval_request_success(client, full_access_headers):
    resp = client.post(
        "/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=full_access_headers
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["sourceType"] == "publication"
    assert body["sourceId"] == "pub_123"
    assert body["title"] == "Instagram reel draft"
    assert body["reviewerUserIds"] == ["usr_1", "usr_2"]
    assert body["status"] == "pending"
    assert body["workspaceId"] == "ws_1"
    assert body["createdBy"] == "usr_admin"
    assert body["id"].startswith("areq_")
    assert body["decidedBy"] is None


def test_create_rejects_invalid_source_type(client, full_access_headers):
    payload = {**SAMPLE_PAYLOAD, "sourceType": "not_a_real_type"}
    resp = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=full_access_headers)
    assert resp.status_code == 422


def test_create_requires_title(client, full_access_headers):
    payload = {**SAMPLE_PAYLOAD}
    del payload["title"]
    resp = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=full_access_headers)
    assert resp.status_code == 422


def test_create_defaults_empty_reviewer_list(client, full_access_headers):
    payload = {**SAMPLE_PAYLOAD}
    del payload["reviewerUserIds"]
    resp = client.post("/api/v1/workspaces/ws_1/approval-requests", json=payload, headers=full_access_headers)
    assert resp.status_code == 201
    assert resp.json()["reviewerUserIds"] == []
