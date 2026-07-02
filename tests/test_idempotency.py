from tests.conftest import SAMPLE_PAYLOAD


def test_repeated_create_with_same_key_and_body_returns_same_resource(client, full_access_headers):
    headers = {**full_access_headers, "Idempotency-Key": "create-key-1"}

    first = client.post("/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=headers)
    second = client.post("/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json() == second.json()

    # only one row should actually exist
    listed = client.get("/api/v1/workspaces/ws_1/approval-requests", headers=full_access_headers)
    assert listed.json()["total"] == 1


def test_same_key_different_body_is_conflict(client, full_access_headers):
    headers = {**full_access_headers, "Idempotency-Key": "create-key-2"}

    first = client.post("/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=headers)
    assert first.status_code == 201

    different_payload = {**SAMPLE_PAYLOAD, "title": "A completely different title"}
    second = client.post("/api/v1/workspaces/ws_1/approval-requests", json=different_payload, headers=headers)
    assert second.status_code == 409


def test_without_idempotency_key_repeated_calls_create_duplicates(client, full_access_headers):
    # Documents expected behavior: idempotency is opt-in via the header.
    client.post("/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=full_access_headers)
    client.post("/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=full_access_headers)

    listed = client.get("/api/v1/workspaces/ws_1/approval-requests", headers=full_access_headers)
    assert listed.json()["total"] == 2


def test_idempotent_decision_does_not_double_finalize(client, full_access_headers):
    create_resp = client.post(
        "/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=full_access_headers
    )
    req_id = create_resp.json()["id"]

    decide_headers = {**full_access_headers, "Idempotency-Key": "approve-key-1"}
    first = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{req_id}/approve",
        json={"comment": "Approved"},
        headers=decide_headers,
    )
    second = client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{req_id}/approve",
        json={"comment": "Approved"},
        headers=decide_headers,
    )

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()

    final = client.get(f"/api/v1/workspaces/ws_1/approval-requests/{req_id}", headers=full_access_headers)
    assert final.json()["status"] == "approved"
