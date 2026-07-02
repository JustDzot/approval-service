from tests.conftest import SAMPLE_PAYLOAD, auth_headers, full_access_headers


def test_request_from_one_workspace_not_visible_in_another(client, full_access_headers):
    created = client.post(
        "/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=full_access_headers
    ).json()

    ws2_headers = auth_headers(
        user_id="usr_admin", workspace_id="ws_2", actions=["approval:read", "approval:create"]
    )

    get_resp = client.get(f"/api/v1/workspaces/ws_2/approval-requests/{created['id']}", headers=ws2_headers)
    assert get_resp.status_code == 404

    list_resp = client.get("/api/v1/workspaces/ws_2/approval-requests", headers=ws2_headers)
    assert list_resp.json()["total"] == 0


def test_same_source_id_isolated_per_workspace(client):
    ws1_headers = auth_headers(user_id="u1", workspace_id="ws_1", actions=["approval:create", "approval:read"])
    ws2_headers = auth_headers(user_id="u2", workspace_id="ws_2", actions=["approval:create", "approval:read"])

    client.post("/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=ws1_headers)
    client.post("/api/v1/workspaces/ws_2/approval-requests", json=SAMPLE_PAYLOAD, headers=ws2_headers)

    ws1_list = client.get("/api/v1/workspaces/ws_1/approval-requests", headers=ws1_headers).json()
    ws2_list = client.get("/api/v1/workspaces/ws_2/approval-requests", headers=ws2_headers).json()

    assert ws1_list["total"] == 1
    assert ws2_list["total"] == 1
    assert ws1_list["items"][0]["id"] != ws2_list["items"][0]["id"]


def test_audit_trail_records_actor_and_transitions(client, db_session, full_access_headers):
    from app.models import AuditLogEntry

    created = client.post(
        "/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=full_access_headers
    ).json()
    client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{created['id']}/approve",
        json={"comment": "Approved"},
        headers=full_access_headers,
    )

    entries = (
        db_session.query(AuditLogEntry)
        .filter_by(request_id=created["id"])
        .order_by(AuditLogEntry.created_at)
        .all()
    )
    assert [e.action.value for e in entries] == ["created", "approved"]
    assert entries[0].actor_user_id == "usr_admin"
    assert entries[1].actor_user_id == "usr_admin"
    assert entries[1].from_status == "pending"
    assert entries[1].to_status == "approved"


def test_outbox_events_written_for_lifecycle(client, db_session, full_access_headers):
    from app.models import OutboxEvent

    created = client.post(
        "/api/v1/workspaces/ws_1/approval-requests", json=SAMPLE_PAYLOAD, headers=full_access_headers
    ).json()
    client.post(
        f"/api/v1/workspaces/ws_1/approval-requests/{created['id']}/reject",
        json={"reason": "no"},
        headers=full_access_headers,
    )

    events = (
        db_session.query(OutboxEvent)
        .filter_by(request_id=created["id"])
        .order_by(OutboxEvent.created_at)
        .all()
    )
    types = [e.event_type for e in events]
    assert types == ["approval_request.created", "approval_request.rejected"]
