"""Tests for Repository Management APIs using an isolated temporary SQLite database."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db.session import Base, get_db
from app.main import app


@pytest.fixture()
def client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Provide a TestClient backed by an isolated temporary SQLite database."""
    db_file = tmp_path / "test_repositories.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_create_github_repository(client: TestClient) -> None:
    payload = {
        "name": "changeecho-core",
        "source_type": "github",
        "repository_url": "https://github.com/example/changeecho-core",
    }
    response = client.post("/api/v1/repositories/", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "changeecho-core"
    assert data["source_type"] == "github"
    assert data["repository_url"] == "https://github.com/example/changeecho-core"
    assert data["default_branch"] == "main"
    assert "id" in data
    assert "created_at" in data
    assert "updated_at" in data


def test_create_zip_repository(client: TestClient) -> None:
    payload = {
        "name": "legacy-archive",
        "source_type": "zip",
    }
    response = client.post("/api/v1/repositories/", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "legacy-archive"
    assert data["source_type"] == "zip"
    assert data["repository_url"] is None
    assert data["default_branch"] == "main"


def test_reject_invalid_github_url(client: TestClient) -> None:
    response_invalid = client.post(
        "/api/v1/repositories/",
        json={
            "name": "bad-url-repo",
            "source_type": "github",
            "repository_url": "not-a-valid-url",
        },
    )
    assert response_invalid.status_code == 422

    response_missing = client.post(
        "/api/v1/repositories/",
        json={
            "name": "missing-url-repo",
            "source_type": "github",
        },
    )
    assert response_missing.status_code == 422


def test_reject_empty_repository_name(client: TestClient) -> None:
    response = client.post(
        "/api/v1/repositories/",
        json={
            "name": "   ",
            "source_type": "zip",
        },
    )
    assert response.status_code == 422


def test_list_repositories(client: TestClient) -> None:
    client.post(
        "/api/v1/repositories/",
        json={"name": "repo-one", "source_type": "zip"},
    )
    client.post(
        "/api/v1/repositories/",
        json={
            "name": "repo-two",
            "source_type": "github",
            "repository_url": "https://github.com/example/repo-two",
        },
    )

    response = client.get("/api/v1/repositories/")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
    assert len(data["items"]) == 2
    assert [item["name"] for item in data["items"]] == ["repo-one", "repo-two"]


def test_get_repository_by_id(client: TestClient) -> None:
    created = client.post(
        "/api/v1/repositories/",
        json={"name": "repo-lookup", "source_type": "zip"},
    ).json()

    response = client.get(f"/api/v1/repositories/{created['id']}")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == created["id"]
    assert data["name"] == "repo-lookup"


def test_get_nonexistent_repository_returns_404(client: TestClient) -> None:
    response = client.get("/api/v1/repositories/999999")
    assert response.status_code == 404


def test_update_repository(client: TestClient) -> None:
    created = client.post(
        "/api/v1/repositories/",
        json={
            "name": "repo-initial",
            "source_type": "github",
            "repository_url": "https://github.com/example/repo-initial",
            "default_branch": "main",
        },
    ).json()

    response = client.put(
        f"/api/v1/repositories/{created['id']}",
        json={"name": "repo-renamed", "default_branch": "develop"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "repo-renamed"
    assert data["default_branch"] == "develop"
    assert data["repository_url"] == "https://github.com/example/repo-initial"


def test_delete_repository(client: TestClient) -> None:
    created = client.post(
        "/api/v1/repositories/",
        json={"name": "repo-to-delete", "source_type": "zip"},
    ).json()

    delete_resp = client.delete(f"/api/v1/repositories/{created['id']}")
    assert delete_resp.status_code == 204

    get_resp = client.get(f"/api/v1/repositories/{created['id']}")
    assert get_resp.status_code == 404


def test_duplicate_repository_returns_409(client: TestClient) -> None:
    payload = {
        "name": "dup-repo",
        "source_type": "github",
        "repository_url": "https://github.com/example/dup-repo",
    }
    first = client.post("/api/v1/repositories/", json=payload)
    assert first.status_code == 201

    second = client.post("/api/v1/repositories/", json=payload)
    assert second.status_code == 409


def test_openapi_documents_repository_routes(client: TestClient) -> None:
    docs_resp = client.get("/docs")
    assert docs_resp.status_code == 200

    openapi = client.get("/openapi.json").json()
    assert "/api/v1/repositories/" in openapi["paths"]
    assert "/api/v1/repositories/{repository_id}" in openapi["paths"]
    assert "post" in openapi["paths"]["/api/v1/repositories/"]
    assert "get" in openapi["paths"]["/api/v1/repositories/"]
    assert "get" in openapi["paths"]["/api/v1/repositories/{repository_id}"]
    assert "put" in openapi["paths"]["/api/v1/repositories/{repository_id}"]
    assert "delete" in openapi["paths"]["/api/v1/repositories/{repository_id}"]
