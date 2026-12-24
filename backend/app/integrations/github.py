"""Only the installation token exchange uses POST. Never follow external URLs."""

import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import httpx
import jwt
from pydantic import BaseModel, Field, SecretStr, TypeAdapter, ValidationError

from app.integrations.base import Directory, Failure, Identity

API = "https://api.github.com"
VERSION = "2026-03-10"
Positive = Annotated[int, Field(strict=True, gt=0)]
Login = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.\[\]-]{0,99}$")]


@dataclass(frozen=True)
class Binding:
    app: int
    installation: int
    org: int
    key: Path


def settings(tenant: UUID) -> Binding:
    try:
        if UUID(os.environ["SL_GITHUB_TENANT"]) != tenant:
            raise Failure("CONFIGURATION")
        ids = [
            int(os.environ["SL_GITHUB_" + field])
            for field in ("APP_ID", "INSTALLATION_ID", "ORG_ID")
        ]
        path = Path(os.environ["SL_GITHUB_KEY_FILE"])
        if min(ids) <= 0 or not path.is_absolute():
            raise ValueError
        return Binding(ids[0], ids[1], ids[2], path)
    except (KeyError, ValueError):
        raise Failure("CONFIGURATION") from None


def sign(binding: Binding) -> str:
    now = int(time.time())
    try:
        return jwt.encode(
            {"iss": str(binding.app), "iat": now - 60, "exp": now + 480},
            binding.key.read_bytes(),
            algorithm="RS256",
        )
    except (OSError, ValueError, TypeError, jwt.PyJWTError):
        raise Failure("CONFIGURATION") from None


class Organization(BaseModel):
    id: Positive
    login: Login
    type: Literal["Organization"]


class Installation(BaseModel):
    id: Positive
    app_id: Positive
    target_id: Positive
    target_type: Literal["Organization"]
    account: Organization
    suspended_at: datetime | None
    permissions: dict[str, str]


class Access(BaseModel):
    token: SecretStr
    expires_at: datetime
    permissions: dict[str, str]


class Member(BaseModel):
    id: Positive
    login: Login
    type: Literal["User", "Bot", "Organization", "Mannequin"]


def check_permissions(permissions: dict[str, str]) -> None:
    if permissions.get("members") != "read" or any(
        k != "metadata" or v != "read" for k, v in permissions.items() if k != "members"
    ):
        raise Failure("PERMISSIONS")


def cooldown(response: httpx.Response) -> datetime:
    now = datetime.now(UTC)
    waits = [60]
    for key in ("retry-after", "x-ratelimit-reset"):
        raw = response.headers.get(key, "")
        if raw.isascii() and raw.isdigit() and len(raw) <= 11:
            waits.append(
                int(raw) - (int(now.timestamp()) if key.startswith("x-") else 0)
            )
    return now + timedelta(seconds=max(waits) + 1)


class GitHub:
    def __init__(self, binding: Binding, transport: httpx.BaseTransport | None = None):
        self.binding = binding
        self.transport = transport

    def request(
        self, http: httpx.Client, path: str, token: str, *, exchange: bool = False
    ) -> httpx.Response:
        for attempt in range(3):
            if time.monotonic() > self.deadline:
                raise Failure("TIMEOUT")
            try:
                response = http.request(
                    "POST" if exchange else "GET",
                    API + path,
                    headers={"Authorization": "Bearer " + token},
                    json={"permissions": {"members": "read"}} if exchange else None,
                )
            except httpx.TransportError as exc:
                category = (
                    "TIMEOUT"
                    if isinstance(exc, httpx.TimeoutException)
                    else "UNAVAILABLE"
                )
            else:
                code = response.status_code
                if code == (201 if exchange else 200):
                    return response
                if code == 429 or (
                    code == 403
                    and (
                        "retry-after" in response.headers
                        or response.headers.get("x-ratelimit-remaining") == "0"
                        or b"rate limit" in response.content.lower()
                    )
                ):
                    raise Failure("RATE_LIMIT", cooldown(response))
                if code not in (500, 502, 503, 504):
                    raise Failure(
                        {401: "CREDENTIALS", 403: "PERMISSIONS", 404: "NOT_FOUND"}.get(
                            code, "INVALID_RESPONSE"
                        )
                    )
                if "retry-after" in response.headers:
                    raise Failure("UNAVAILABLE", cooldown(response))
                category = "UNAVAILABLE"
            if attempt == 2 or exchange:
                raise Failure(category)
            time.sleep(0.5 * 2**attempt)
        raise AssertionError

    def installation(self, http: httpx.Client, token: str) -> str:
        b = self.binding
        data = Installation.model_validate_json(
            self.request(http, f"/app/installations/{b.installation}", token).content
        )
        if (data.id, data.app_id, data.target_id, data.account.id) != (
            b.installation,
            b.app,
            b.org,
            b.org,
        ):
            raise Failure("BINDING")
        if data.suspended_at:
            raise Failure("SUSPENDED")
        check_permissions(data.permissions)
        return data.account.login

    def members(
        self, http: httpx.Client, token: str, name: str, verify: bool
    ) -> tuple[Identity, ...]:
        path = f"/orgs/{name}/members"
        seen: dict[int, Identity] = {}
        total_pages = None
        for page in range(1, 201):
            response = self.request(http, f"{path}?per_page=100&page={page}", token)
            batch = TypeAdapter(list[Member]).validate_json(response.content)
            if len(batch) > 100 or (page > 1 and not batch):
                raise Failure("PAGINATION")
            for user in batch:
                if user.id in seen:
                    raise Failure("DUPLICATE")
                seen[user.id] = Identity(str(user.id), user.login, user.type)
            if verify:
                return ()
            links = response.links
            if "link" in response.headers and (
                not links
                or any(k not in {"prev", "first", "last", "next"} for k in links)
            ):
                raise Failure("PAGINATION")
            for rel in ("next", "last"):
                if rel not in links:
                    continue
                url = urlsplit(links[rel]["url"])
                params = parse_qs(url.query, strict_parsing=True)
                number = int(params["page"][0])
                if (
                    (url.scheme, url.netloc) != ("https", "api.github.com")
                    or url.path
                    not in (path, f"/organizations/{self.binding.org}/members")
                    or url.fragment
                    or params != {"per_page": ["100"], "page": [str(number)]}
                ):
                    raise Failure("PAGINATION")
                if rel == "last":
                    if total_pages not in (None, number) or number < page:
                        raise Failure("PAGINATION")
                    total_pages = number
                elif number != page + 1:
                    raise Failure("PAGINATION")
            if "next" not in links:
                if total_pages not in (None, page):
                    raise Failure("PAGINATION")
                # A full terminal page without a last link may be truncated.
                if len(batch) == 100 and total_pages is None:
                    probe = self.request(
                        http, f"{path}?per_page=100&page={page + 1}", token
                    )
                    if probe.json() != [] or "next" in probe.links:
                        raise Failure("PAGINATION")
                return tuple(seen.values())
            if not batch or total_pages == page:
                raise Failure("PAGINATION")
        raise Failure("PAGINATION")

    def fetch(self, verify: bool) -> Directory:
        self.deadline = time.monotonic() + 90
        app_token = sign(self.binding)
        try:
            with httpx.Client(
                transport=self.transport,
                trust_env=False,
                timeout=10,
                headers={
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": VERSION,
                    "User-Agent": "SubLedger",
                },
            ) as http:
                name = self.installation(http, app_token)
                response = self.request(
                    http,
                    f"/app/installations/{self.binding.installation}/access_tokens",
                    app_token,
                    exchange=True,
                )
                access = Access.model_validate_json(response.content)
                check_permissions(access.permissions)
                token = access.token.get_secret_value()
                if (
                    not token
                    or not token.isascii()
                    or not token.isprintable()
                    or not access.expires_at.tzinfo
                    or access.expires_at <= datetime.now(UTC)
                ):
                    raise Failure("CREDENTIALS")
                users = self.members(http, token, name, verify)
                if self.installation(http, app_token) != name:
                    raise Failure("BINDING")
                return Directory(name, users)
        except (ValidationError, ValueError, KeyError, IndexError, httpx.HTTPError):
            raise Failure("INVALID_RESPONSE") from None
