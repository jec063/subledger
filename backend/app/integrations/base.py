from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class Identity:
    key: str
    login: str
    kind: str


@dataclass(frozen=True)
class Directory:
    name: str
    accounts: tuple[Identity, ...]


class Provider(Protocol):
    def fetch(self, verify: bool) -> Directory: ...


class Failure(Exception):
    def __init__(self, category: str, retry_at: datetime | None = None):
        self.category = category
        self.retry_at = retry_at
        super().__init__(category)
