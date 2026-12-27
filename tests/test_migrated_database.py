from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from test_migrations import _run_alembic

from job_tracker.db import get_db
from job_tracker.main import app


def test_application_flow_on_migrated_database(tmp_path):
    """Use the Alembic schema, not create_all, so schema drift is caught."""
    database_url = f"sqlite:///{tmp_path / 'migrated.db'}"
    upgrade = _run_alembic("upgrade", "head", database_url=database_url)
    assert upgrade.returncode == 0, upgrade.stderr

    engine = create_engine(database_url, connect_args={"check_same_thread": False})
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        with session_factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            credentials = {"email": "migrated@example.com", "password": "strong-password"}
            assert client.post("/auth/register", json=credentials).status_code == 201
            login = client.post(
                "/auth/login",
                data={
                    "username": credentials["email"],
                    "password": credentials["password"],
                },
            )
            assert login.status_code == 200
            client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

            created = client.post("/applications", json={"company": "Acme", "role": "Dev"})
            assert created.status_code == 201
            assert created.json()["created_at"]
            assert created.json()["updated_at"]

            application_url = f"/applications/{created.json()['id']}"
            updated = client.patch(application_url, json={"status": "interview"})
            assert updated.status_code == 200
            assert len(client.get(f"{application_url}/history").json()) == 2
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
