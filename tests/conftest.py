import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_approval_service.db")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def client(db_session):
    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def auth_headers(*, user_id: str, workspace_id: str, actions: list[str]) -> dict:
    return {
        "X-User-Id": user_id,
        "X-Workspace-Id": workspace_id,
        "X-Actions": ",".join(actions),
    }


ALL_ACTIONS = ["approval:read", "approval:create", "approval:decide", "approval:cancel"]


@pytest.fixture()
def full_access_headers():
    return auth_headers(user_id="usr_admin", workspace_id="ws_1", actions=ALL_ACTIONS)


SAMPLE_PAYLOAD = {
    "sourceType": "publication",
    "sourceId": "pub_123",
    "title": "Instagram reel draft",
    "description": "Needs final approval",
    "reviewerUserIds": ["usr_1", "usr_2"],
}
