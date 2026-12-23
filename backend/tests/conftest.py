import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.cache import get_cache
from app.database import Base, get_db
from app.main import create_app


@pytest.fixture()
def test_client_and_session():
    get_cache().reset_memory()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    app = create_app()

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as client:
        yield client, TestingSession

    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    get_cache().reset_memory()


@pytest.fixture()
def client(test_client_and_session):
    return test_client_and_session[0]


@pytest.fixture()
def db_session_factory(test_client_and_session):
    return test_client_and_session[1]


def register_and_get_headers(
    client: TestClient,
    email: str = "ishan@example.com",
    name: str = "Ishan",
) -> dict[str, str]:
    resp = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": "strongpassword123"},
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
