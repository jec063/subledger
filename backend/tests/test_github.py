import json
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    load_pem_private_key,
)
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api import integrations as api
from app.integrations import github as gh
from app.integrations import service
from app.integrations.base import Failure, Identity
from app.seed import seed
from tests.test_licences import DAY, ROOT, login

USER = {"id": 101, "login": "sample", "type": "User"}
NEXT = '<https://api.github.com/orgs/example/members?per_page=100&page=2>; rel="next"'
PERMS = {"members": "read"}
INSTALL = {
    "id": 2,
    "app_id": 1,
    "target_id": 3,
    "target_type": "Organization",
    "account": {"id": 3, "type": "Organization", "login": "example"},
    "permissions": PERMS,
    "suspended_at": None,
}


@pytest.fixture
def binding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[gh.Binding]:
    monkeypatch.setattr(time, "sleep", lambda _: None)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path = tmp_path / "temporary"
    path.write_bytes(
        key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    )
    try:
        yield gh.Binding(1, 2, 3, path)
    finally:
        path.unlink(missing_ok=True)


def adapter(
    binding: gh.Binding,
    members: Callable[[int], httpx.Response],
    installation: dict[str, object] = INSTALL,
    expires: int = 3600,
) -> gh.GitHub:
    def respond(req: httpx.Request) -> httpx.Response:
        assert (
            req.url.host == "api.github.com"
            and req.headers["X-GitHub-Api-Version"] == "2026-03-10"
        )
        if req.url.path.startswith("/app/"):
            key = load_pem_private_key(binding.key.read_bytes(), None)
            assert isinstance(key, rsa.RSAPrivateKey)
            claims = jwt.decode(
                req.headers["authorization"][7:], key.public_key(), algorithms=["RS256"]
            )
            assert claims["iss"] == "1" and claims["exp"] - claims["iat"] <= 600
            if req.method == "POST":
                assert (
                    req.url.path == "/app/installations/2/access_tokens"
                    and json.loads(req.content) == {"permissions": PERMS}
                )
                return httpx.Response(
                    201,
                    json={
                        "permissions": PERMS,
                        "token": "fixture",
                        "expires_at": (
                            datetime.now(UTC) + timedelta(seconds=expires)
                        ).isoformat(),
                    },
                )
            assert req.url.path == "/app/installations/2"
            return httpx.Response(200, json=installation)
        assert (
            req.method == "GET"
            and req.url.path == "/orgs/example/members"
            and req.headers["authorization"] == "Bearer fixture"
        )
        return members(int(req.url.params["page"]))

    return gh.GitHub(binding, httpx.MockTransport(respond))


def first() -> httpx.Response:
    return httpx.Response(200, json=[USER], headers={"link": NEXT})


def test_complete_directory(binding: gh.Binding) -> None:
    def page(i: int) -> httpx.Response:
        return (
            first()
            if i == 1
            else httpx.Response(200, json=[dict(USER, id=102, login="other")])
        )

    assert adapter(binding, page).fetch(False).accounts == (
        Identity("101", "sample", "User"),
        Identity("102", "other", "User"),
    )
    assert (
        adapter(binding, lambda _: httpx.Response(200, json=[])).fetch(False).accounts
        == ()
    )


def test_installation_guards(binding: gh.Binding) -> None:
    cases: list[tuple[dict[str, object], str]] = [
        ({"target_id": 4}, "BINDING"),
        ({"app_id": 9}, "BINDING"),
        ({"suspended_at": "2026-01-01T00:00:00Z"}, "SUSPENDED"),
        ({"permissions": {}}, "PERMISSIONS"),
        ({"permissions": {"members": "write"}}, "PERMISSIONS"),
    ]
    for changes, err in cases:
        with pytest.raises(Failure, match=err):
            adapter(binding, lambda _: first(), {**INSTALL, **changes}).fetch(False)
    with pytest.raises(Failure, match="CREDENTIALS"):
        adapter(binding, lambda _: first(), expires=-5).fetch(True)


def test_failed_pages_and_visibility(binding: gh.Binding) -> None:
    for code, err in [
        (401, "CREDENTIALS"),
        (403, "PERMISSIONS"),
        (404, "NOT_FOUND"),
        (429, "RATE_LIMIT"),
        (502, "UNAVAILABLE"),
        (206, "INVALID_RESPONSE"),
    ]:

        def page(i: int, status: int = code) -> httpx.Response:
            return first() if i == 1 else httpx.Response(status, text="never disclose")

        with pytest.raises(Failure, match=err) as exc:
            adapter(binding, page).fetch(False)
        assert "never disclose" not in str(exc.value)
    with pytest.raises(Failure, match="RATE_LIMIT") as exc:
        adapter(
            binding, lambda _: httpx.Response(403, headers={"Retry-After": "120"})
        ).fetch(False)
    assert exc.value.retry_at and exc.value.retry_at > datetime.now(UTC) + timedelta(
        seconds=115
    )


def test_rejects_duplicates_malformed_and_untrusted_links(binding: gh.Binding) -> None:
    for response, err in [
        (httpx.Response(200, json=[USER, USER]), "DUPLICATE"),
        (httpx.Response(200, json=[{"id": 1}]), "INVALID_RESPONSE"),
        (
            httpx.Response(
                200,
                json=[USER],
                headers={"link": NEXT.replace("api.github.com", "invalid.example")},
            ),
            "PAGINATION",
        ),
        (
            httpx.Response(
                200, json=[USER], headers={"link": NEXT.replace("next", "last")}
            ),
            "PAGINATION",
        ),
    ]:
        with pytest.raises(Failure, match=err):

            def respond(_: int, r: httpx.Response = response) -> httpx.Response:
                return r

            adapter(binding, respond).fetch(False)


def test_timeout_and_recovery(binding: gh.Binding) -> None:
    calls = []

    def directory(_: int) -> httpx.Response:
        calls.append(1)
        if len(calls) < 4:
            raise httpx.ReadTimeout("hidden")
        return httpx.Response(200, json=[USER])

    with pytest.raises(Failure, match="TIMEOUT"):
        adapter(binding, directory).fetch(False)
    assert len(calls) == 3
    calls.pop()
    assert (
        len(adapter(binding, directory).fetch(False).accounts) == 1 and len(calls) == 4
    )


def test_partial_http_import_keeps_prior_identities(
    binding: gh.Binding, db: Session, http: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(db, reference=DAY)
    login(db, http, "owner")
    monkeypatch.setattr(api, "settings", lambda org: binding)
    monkeypatch.setattr(service, "settings", lambda org: binding)

    def transport_page(page: int) -> httpx.Response:
        if mode == "partial":
            return (
                first()
                if page == 1
                else httpx.Response(403, text="private provider response")
            )
        if mode == "complete":
            return httpx.Response(200, json=[dict(USER, login="new-name")])
        return httpx.Response(200, json=[USER, dict(USER, id=202, login="second")])

    monkeypatch.setattr(
        service, "GitHub", lambda config: adapter(config, transport_page)
    )
    base = ROOT + "/integrations"
    mode = "initial"
    path = (
        base
        + "/"
        + http.post(base + "/github", json={"source": "GITHUB_MEMBERSHIP"}).json()["id"]
    )
    assert http.post(path + "/sync").json()["added"] == 2
    before = http.get(path + "/accounts")
    row = before.json()["items"][0]
    mode = "partial"
    assert http.post(path + "/sync").json()["error"] == "PERMISSIONS"
    assert http.get(path + "/accounts").text == before.text
    assert "private provider response" not in http.get(path + "/sync-runs").text
    mode = "complete"
    final = http.post(path + "/sync").json()
    assert final["updated"] == final["missing"] == 1
    renamed = http.get(path + "/accounts?search=new-name").json()["items"][0]
    assert renamed["id"] == row["id"] and renamed["change"] == "RENAMED"
