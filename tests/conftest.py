from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.fake_directory import FakeDirectory

FAST: dict[str, Any] = {
    "directory_backoff_base_seconds": 0.001,
    "directory_backoff_max_seconds": 0.002,
    "directory_wake_timeout_seconds": 0.05,
    "directory_cache_seconds": 0,
    "reconcile_settle_seconds": 0.001,
    "shutdown_grace_seconds": 1,
    "rate_limit_import_per_minute": 1000,
    "rate_limit_validate_per_minute": 1000,
    "rate_limit_read_per_minute": 10000,
}


def make_csv(count: int) -> bytes:
    lines = [f"Hospital {n},{n} Main St,555-{n:04}" for n in range(1, count + 1)]
    return "\n".join(["name,address,phone", *lines]).encode()


def upload(content: bytes, filename: str = "hospitals.csv") -> dict[str, Any]:
    return {"file": (filename, content, "text/csv")}


@pytest.fixture
def directory() -> FakeDirectory:
    return FakeDirectory()


@pytest.fixture
def make_client(directory: FakeDirectory) -> Iterator[Callable[..., TestClient]]:
    clients: list[TestClient] = []

    def build(**overrides: Any) -> TestClient:
        client = TestClient(create_app(Settings(**{**FAST, **overrides}), directory))
        client.__enter__()
        clients.append(client)
        return client

    yield build
    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client()
