from datetime import datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.queries import scoped
from app.db.session import session
from app.main import app
from app.models import Department, Vendor

ROOT = "/api/v1/organizations"


def create(client: TestClient, path: str, **body: str) -> str:
    response = client.post(path, json=body)
    assert response.status_code == 201, response.text
    return str(UUID(response.json()["id"]))


def test_health_and_docs(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}
    assert client.get("/docs").status_code == 200
    assert ROOT in client.get("/openapi.json").json()["paths"]


def test_offline(client: TestClient) -> None:
    offline = create_engine(
        "postgresql+psycopg://127.0.0.1:1/offline", connect_args={"connect_timeout": 2}
    )
    with Session(offline) as broken:
        app.dependency_overrides[session] = lambda: broken
        assert client.get("/health").status_code == 200
        for path in ("/ready", ROOT):
            response = client.get(path)
            assert response.status_code == 503
            assert response.json() == {"detail": "Database unavailable"}
            broken.rollback()


def test_organization(client: TestClient) -> None:
    oid = create(client, ROOT, name="  Harbour  ", slug="harbour")
    path = f"{ROOT}/{oid}"
    row = client.get(path).json()
    assert row == {
        "id": oid,
        "name": "Harbour",
        "slug": "harbour",
        "timezone": "Australia/Sydney",
        "default_currency": "AUD",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    assert datetime.fromisoformat(row["created_at"]).tzinfo
    assert client.get(ROOT).json() == [row]
    assert (
        client.post(ROOT, json={"name": "Other", "slug": "harbour"}).status_code == 409
    )
    change = client.patch(
        path, json={"default_currency": "NZD", "timezone": "Pacific/Auckland"}
    )
    assert change.status_code == 200
    assert change.json()["name"] == "Harbour"
    assert client.get(path).json()["default_currency"] == "NZD"
    assert client.patch(path, json={"slug": None}).status_code == 422
    assert client.patch(path, json={}).status_code == 422


@pytest.mark.parametrize(
    "invalid",
    [
        {"slug": "bad slug"},
        {"name": " "},
        {"default_currency": "ZZZ"},
        {"timezone": "Mars/Base"},
        {"name": "a\x00b"},
    ],
)
def test_invalid_org(client: TestClient, invalid: dict[str, str]) -> None:
    response = client.post(ROOT, json={"name": "X", "slug": "x", **invalid})
    assert response.status_code == 422
    assert "detail" in response.json()
    assert not client.get(ROOT).json()


def test_missing_parent(client: TestClient) -> None:
    path = f"{ROOT}/{uuid4()}"
    assert client.get(path).status_code == 404
    assert client.patch(path, json={"name": "X"}).status_code == 404
    for kind in ("departments", "vendors"):
        assert client.get(f"{path}/{kind}").status_code == 404
        assert client.post(f"{path}/{kind}", json={"name": "X"}).status_code == 404


@pytest.mark.parametrize(
    ("kind", "field", "value"),
    [
        ("departments", "description", "Delivery"),
        ("vendors", "website", "https://vendor.example/"),
    ],
)
def test_directory(client: TestClient, kind: str, field: str, value: str) -> None:
    oid = create(client, ROOT, name="One", slug="one")
    path = f"{ROOT}/{oid}/{kind}"
    rid = create(client, path, name="Alpha", **{field: value})
    item = f"{path}/{rid}"
    row = client.get(item).json()
    assert row[field] == value and row["organization_id"] == oid
    assert client.post(path, json={"name": " ALPHA "}).status_code == 409
    other = create(client, path, name="Beta")
    assert client.patch(item, json={"name": "beta"}).status_code == 409
    assert client.get(item).json() == row
    changed = client.patch(item, json={field: None, "name": "Zed"})
    assert changed.status_code == 200 and changed.json()[field] is None
    assert client.get(item).json()["name"] == "Zed"
    assert client.get(path + "?limit=1").json()[0]["id"] == other
    assert client.get(path + "?limit=1&offset=1").json() == [changed.json()]
    assert client.get(f"{path}/{uuid4()}").status_code == 404


@pytest.mark.parametrize(
    ("kind", "model"), [("departments", Department), ("vendors", Vendor)]
)
def test_tenant_scope(
    client: TestClient, db: Session, kind: str, model: type[Department] | type[Vendor]
) -> None:
    a, b = [create(client, ROOT, name=x, slug=x) for x in ("first", "second")]
    left, right = [f"{ROOT}/{oid}/{kind}" for oid in (a, b)]
    rid = create(client, left, name="Shared")
    own = create(client, right, name="Shared")
    assert [str(r.id) for r in db.scalars(scoped(model, UUID(b)))] == [own]
    assert [r["id"] for r in client.get(right).json()] == [own]
    wrong = f"{right}/{rid}"
    assert client.get(wrong).status_code == 404
    assert client.patch(wrong, json={"name": "Hijacked"}).status_code == 404
    assert client.patch(f"{left}/{rid}", json={"organization_id": b}).status_code == 422
    assert client.get(f"{left}/{rid}").json()["name"] == "Shared"


def test_invalid_vendor(client: TestClient) -> None:
    oid = create(client, ROOT, name="One", slug="one")
    for url in ("no url", "ftp://test.example", "https://user:secret@test.example"):
        assert (
            client.post(
                f"{ROOT}/{oid}/vendors", json={"name": "Tool", "website": url}
            ).status_code
            == 422
        )


def test_stable_pages(client: TestClient) -> None:
    ids = [create(client, ROOT, name="Same", slug=s) for s in ("z", "y", "x")]
    for i, rid in enumerate(sorted(ids)):
        assert client.get(f"{ROOT}?limit=1&offset={i}").json()[0]["id"] == rid
    for query in ("limit=101", "limit=0", "offset=-1"):
        assert client.get(f"{ROOT}?{query}").status_code == 422
