import time
from collections.abc import Callable
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.batches import Batch, BatchStatus, BatchStore
from app.rate_limit import TokenBucketLimiter
from tests.conftest import make_csv, upload
from tests.fake_directory import FakeDirectory


def test_validate_reports_rows_and_problems(client: TestClient, directory: FakeDirectory) -> None:
    good = client.post("/hospitals/bulk/validate", files=upload(make_csv(2))).json()
    assert (good["valid"], good["total_rows"], good["max_rows"]) == (True, 2, 20)
    bad = client.post("/hospitals/bulk/validate", files=upload(b"name,address\nA,\n")).json()
    assert bad["valid"] is False
    assert bad["errors"][0]["column"] == "address"
    assert not directory.calls


def test_missing_file_uses_the_error_envelope(client: TestClient) -> None:
    response = client.post("/hospitals/bulk")
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "body.file"


def test_oversized_upload_is_refused(make_client: Callable[..., TestClient]) -> None:
    client = make_client(max_upload_bytes=1024)
    response = client.post("/hospitals/bulk/validate", files=upload(b"x" * 20_000))
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_unknown_batches_are_404(client: TestClient) -> None:
    path = f"/hospitals/bulk/{uuid4()}"
    for response in (client.get(path), client.post(f"{path}/resume"), client.delete(path)):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "batch_not_found"
    with client.websocket_connect(f"{path}/ws") as socket, pytest.raises(WebSocketDisconnect) as e:
        socket.receive_json()
    assert e.value.code == 4404


def test_rate_limit_returns_429_with_headers(make_client: Callable[..., TestClient]) -> None:
    client = make_client(rate_limit_validate_per_minute=2)
    responses = [
        client.post("/hospitals/bulk/validate", files=upload(make_csv(1))) for _ in range(3)
    ]
    assert [r.status_code for r in responses] == [200, 200, 429]
    assert responses[0].headers["ratelimit-remaining"] == "1"
    assert 1 <= int(responses[2].headers["retry-after"]) <= 30
    assert responses[2].json()["error"]["code"] == "rate_limited"
    assert client.post("/hospitals/bulk", files=upload(make_csv(1))).status_code == 200
    assert client.get("/health").status_code == 200


def test_rate_limit_covers_websockets(make_client: Callable[..., TestClient]) -> None:
    client = make_client(rate_limit_read_per_minute=1)
    client.get(f"/hospitals/bulk/{uuid4()}")
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect(f"/hospitals/bulk/{uuid4()}/ws"),
    ):
        pass


def test_client_header_is_only_trusted_when_configured(
    make_client: Callable[..., TestClient],
) -> None:
    def second_status(client: TestClient) -> int:
        for address in ("1.1.1.1", "2.2.2.2"):
            response = client.post(
                "/hospitals/bulk/validate",
                files=upload(make_csv(1)),
                headers={"cf-connecting-ip": address},
            )
        return response.status_code

    assert second_status(make_client(rate_limit_validate_per_minute=1)) == 429
    trusting = make_client(rate_limit_validate_per_minute=1, client_ip_header="cf-connecting-ip")
    assert second_status(trusting) == 200


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("2001:db8:1:2::1", "2001:db8:1:2:ffff::9", 429),
        ("2001:db8:1:2::1", "2001:db8:1:3::1", 200),
        ("1.1.1.1", "::ffff:1.1.1.1", 429),
        ("not-an-address", "also-not-one", 429),
    ],
)
def test_addresses_one_client_controls_share_a_limit(
    make_client: Callable[..., TestClient], first: str, second: str, expected: int
) -> None:
    client = make_client(rate_limit_validate_per_minute=1, client_ip_header="cf-connecting-ip")
    for address in (first, second):
        response = client.post(
            "/hospitals/bulk/validate",
            files=upload(make_csv(1)),
            headers={"cf-connecting-ip": address},
        )
    assert response.status_code == expected


def test_bucket_refills_over_time_and_forgets_idle_clients() -> None:
    now = [0.0]
    limiter = TokenBucketLimiter({"read": 60}, max_clients=2, clock=lambda: now[0])
    assert all(limiter.check("read", "a").allowed for _ in range(60))
    assert not limiter.check("read", "a").allowed
    now[0] = 1.0
    assert limiter.check("read", "a").allowed
    assert not limiter.check("read", "a").allowed
    limiter.check("read", "b")
    limiter.check("read", "c")
    assert limiter.check("read", "a").remaining == 59


def test_store_expires_settled_batches_and_keeps_running_ones() -> None:
    store = BatchStore(ttl_seconds=0, max_batches=1)
    settled, running = Batch(rows=[], status=BatchStatus.COMPLETED), Batch(rows=[])
    store.add(settled, ("key", "hash"))
    store.add(running)
    time.sleep(0.001)
    assert store.get(settled.id) is None
    assert store.find_submission("key") is None
    assert store.get(running.id) is running


def test_directory_listing_and_outage(client: TestClient, directory: FakeDirectory) -> None:
    client.post("/hospitals/bulk", files=upload(make_csv(2)))
    assert client.get("/hospitals").json()["total"] == 2
    directory.fail_next("GET", *[httpx.ConnectError] * 3)
    assert client.get("/hospitals").status_code == 502


def test_directory_is_paginated_newest_first(client: TestClient) -> None:
    for _ in range(2):
        client.post("/hospitals/bulk", files=upload(make_csv(20)))
    client.post("/hospitals/bulk", files=upload(make_csv(5)))

    def ids(**params: object) -> list[int]:
        return [item["id"] for item in client.get("/hospitals", params=params).json()["items"]]

    first = client.get("/hospitals").json()
    assert (first["page"], first["page_size"], first["total"], first["pages"]) == (1, 20, 45, 3)
    assert ids() + ids(page=2) + ids(page=3) == list(range(45, 0, -1))
    assert ids(page=4) == []
    assert len(ids(page_size=100)) == 45


def test_directory_filters_apply_before_pagination(
    client: TestClient, directory: FakeDirectory
) -> None:
    batch = client.post("/hospitals/bulk", files=upload(make_csv(12))).json()["batch_id"]
    directory.rejected_names = {"Hospital 1"}
    client.post("/hospitals/bulk", files=upload(make_csv(3)))

    def total(**params: object) -> int:
        return int(client.get("/hospitals", params=params).json()["total"])

    assert total() == 14
    assert total(active=True) == 12
    assert total(active=False) == 2
    assert total(batch_id=batch) == 12
    assert total(q="hospital 1", batch_id=batch) == 4
    assert total(q="  12 MAIN st ") == 1
    assert total(q="nothing like this") == 0


@pytest.mark.parametrize(
    "params", [{"page": 0}, {"page_size": 0}, {"page_size": 101}, {"batch_id": "x"}]
)
def test_directory_rejects_invalid_paging(client: TestClient, params: dict[str, object]) -> None:
    assert client.get("/hospitals", params=params).status_code == 422


def test_directory_health_wakes_the_directory(client: TestClient) -> None:
    assert client.get("/health/directory").json() == {"status": "waking"}
    deadline = time.monotonic() + 2
    while client.get("/health/directory").json()["status"] != "up":
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_pages_carry_security_headers(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    echoed = client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert echoed.headers["x-request-id"] == "abc-123"
    replaced = client.get("/health", headers={"X-Request-ID": "bad id\t{}"})
    assert replaced.headers["x-request-id"] != "bad id\t{}"
