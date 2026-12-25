import asyncio
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.csv_parser import parse_csv
from app.middleware import BodyLimitMiddleware
from app.static_files import asset_version
from tests.conftest import make_csv, upload
from tests.fake_directory import FakeDirectory


@pytest.mark.parametrize(
    ("row", "code"),
    [
        ('"=HYPERLINK(""http://x"")",1 Main St,', "unsafe_start"),
        ("A,@SUM(1),", "unsafe_start"),
        ("+A,1 Main St,", "unsafe_start"),
        ("\uff1dcmd,1 Main St,", "unsafe_start"),
        ("A\u202egnp.exe,1 Main St,", "invalid_characters"),
        ("\u200b,1 Main St,", "invalid_characters"),
        ("A,1 Main\ufeff St,", "invalid_characters"),
        ("???,1 Main St,", "required"),
        ("A,1 Main St,\u0663\u0663\u0663\u0663", "invalid_phone"),
    ],
)
def test_unsafe_text_is_rejected(row: str, code: str) -> None:
    parsed = parse_csv(f"name,address,phone\n{row}\n".encode(), 20)
    assert [issue.code for issue in parsed.errors] == [code]


@pytest.mark.parametrize(
    "name", ["Hôpital Saint-Louis", "北京医院", "بیمارستان می\u200cخواهم", "3M"]
)
def test_international_names_are_accepted(name: str) -> None:
    assert parse_csv(f"name,address\n{name},1 Main St\n".encode(), 20).valid


@pytest.mark.parametrize(
    "origin", ["https://evil.example", "null", "http://testserver.evil.example"]
)
def test_other_websites_cannot_change_data(
    client: TestClient, directory: FakeDirectory, origin: str
) -> None:
    response = client.post("/hospitals/bulk", files=upload(make_csv(1)), headers={"Origin": origin})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "cross_site_request"
    assert not directory.hospitals


def test_own_pages_can_import(client: TestClient) -> None:
    headers = {"Origin": "http://testserver"}
    response = client.post("/hospitals/bulk", files=upload(make_csv(1)), headers=headers)
    assert response.status_code == 200


def test_one_client_cannot_take_every_slot(
    make_client: Callable[..., TestClient], directory: FakeDirectory
) -> None:
    directory.latency = 0.3
    client = make_client(max_active_batches_per_client=2, client_ip_header="x-client")

    def start(address: str) -> httpx.Response:
        return client.post(
            "/hospitals/bulk?wait=false",
            files=upload(make_csv(1)),
            headers={"x-client": address},
        )

    assert [start("1.1.1.1").status_code for _ in range(3)] == [202, 202, 429]
    assert start("1.1.1.1").json()["error"]["code"] == "too_many_running"
    assert start("2.2.2.2").status_code == 202


async def _slow_upload(timeout: float) -> list[Any]:
    async def reads_body(scope: Any, receive: Any, send: Any) -> None:
        while (await receive()).get("more_body"):
            pass

    async def never_finishes() -> Any:
        await asyncio.sleep(0.01)
        return {"type": "http.request", "body": b"x", "more_body": True}

    sent: list[Any] = []
    middleware = BodyLimitMiddleware(reads_body, max_bytes=10**9, timeout_seconds=timeout)
    await middleware({"type": "http"}, never_finishes, sent.append)  # type: ignore[arg-type]
    return sent


def test_slow_uploads_are_cut_off() -> None:
    with pytest.raises(Exception, match="took too long"):
        asyncio.run(asyncio.wait_for(_slow_upload(0.05), 2))


def test_oversized_directory_replies_are_refused(
    make_client: Callable[..., TestClient], directory: FakeDirectory
) -> None:
    client = make_client(directory_max_response_bytes=2000)
    directory.hospitals[1] = {"id": 1, "name": "x" * 5000, "address": "y", "active": True}
    response = client.get("/hospitals")
    assert response.status_code == 502
    assert "too large" in response.json()["error"]["message"]
    assert directory.calls["GET"] == 1


def test_unreadable_directory_records_are_skipped(
    client: TestClient, directory: FakeDirectory
) -> None:
    directory.hospitals[1] = {"name": "No ID"}
    directory.hospitals[2] = {"id": 2, "name": "Fine", "address": "1 Main St"}
    assert [item["id"] for item in client.get("/hospitals").json()["items"]] == [2]


def test_unexpected_errors_are_contained(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(*_: object) -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setattr("app.routes.find_hospitals", explode)
    response = client.get("/hospitals")
    assert response.status_code == 500
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]
    assert "content-security-policy" in response.headers
    assert "secret detail" not in response.text


def test_api_responses_are_private_and_assets_are_cached(client: TestClient) -> None:
    api = client.get("/hospitals")
    assert api.headers["cache-control"] == "no-store"
    assert api.headers["cross-origin-resource-policy"] == "same-origin"
    page = client.get("/").text
    current = f"/static/{asset_version()}/styles.css"
    assert current in page
    assert "http" not in page.replace("http-equiv", "")
    assert "immutable" in client.get(current).headers["cache-control"]
    assert client.get("/static/old/styles.css").headers["cache-control"] == "no-cache"
    assert client.get("/static/x/../../config.py").status_code == 404
    assert client.get("/static/x/%2e%2e/%2e%2e/config.py").status_code == 404


def test_every_operation_is_documented(client: TestClient) -> None:
    spec = client.get("/openapi.json").json()
    for path, methods in spec["paths"].items():
        for method, operation in methods.items():
            assert operation.get("summary") and operation.get("description"), (method, path)
    assert {error["code"] for error in spec["x-errors"]} >= {"rate_limited", "invalid_csv"}
    assert client.get("/docs", follow_redirects=False).headers["location"] == "/#/api"
