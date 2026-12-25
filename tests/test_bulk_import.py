import time
from collections.abc import Callable
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.conftest import make_csv, upload
from tests.fake_directory import LATE_DUPLICATE, LOST_REPLY, FakeDirectory


def test_imports_and_activates_every_hospital(client: TestClient, directory: FakeDirectory) -> None:
    response = client.post("/hospitals/bulk", files=upload(make_csv(20)))
    body = response.json()
    assert response.status_code == 200
    assert str(UUID(body["batch_id"])) == body["batch_id"]
    assert (body["total_hospitals"], body["processed_hospitals"], body["failed_hospitals"]) == (
        20,
        20,
        0,
    )
    assert body["batch_activated"] is True
    assert body["processing_time_seconds"] >= 0
    assert [row["row"] for row in body["hospitals"]] == list(range(1, 21))
    assert {row["status"] for row in body["hospitals"]} == {"created_and_activated"}
    records = directory.in_batch(body["batch_id"])
    assert len(records) == 20 and all(record["active"] for record in records)
    by_id = {record["id"]: record["name"] for record in records}
    assert all(by_id[row["hospital_id"]] == row["name"] for row in body["hospitals"])


def test_creates_run_in_parallel_within_the_limit(
    make_client: Callable[..., TestClient], directory: FakeDirectory
) -> None:
    directory.latency = 0.05
    client = make_client(directory_max_concurrency=5)
    body = client.post("/hospitals/bulk", files=upload(make_csv(20))).json()
    assert directory.max_in_flight == 5
    assert 0.2 <= body["processing_time_seconds"] < 0.8


def test_invalid_file_creates_nothing(client: TestClient, directory: FakeDirectory) -> None:
    response = client.post("/hospitals/bulk", files=upload(b"name,address\nA,B\n,C\n"))
    error = response.json()["error"]
    assert response.status_code == 422
    assert error["code"] == "invalid_csv"
    assert (error["details"][0]["row"], error["details"][0]["column"]) == (2, "name")
    assert error["request_id"] == response.headers["x-request-id"]
    assert directory.calls["POST"] == 0


@pytest.mark.parametrize("fault", [503, 429, httpx.ConnectError])
def test_retries_when_the_directory_did_not_accept_the_request(
    client: TestClient, directory: FakeDirectory, fault: int
) -> None:
    directory.fail_next("POST", fault, fault)
    body = client.post("/hospitals/bulk", files=upload(make_csv(3))).json()
    assert body["batch_activated"] is True
    assert len(directory.hospitals) == 3


@pytest.mark.parametrize("fault", [LOST_REPLY, 500, 502, httpx.ReadTimeout])
def test_unconfirmed_creates_never_leave_duplicates(
    client: TestClient, directory: FakeDirectory, fault: str
) -> None:
    directory.fail_next("POST", fault, fault)
    body = client.post("/hospitals/bulk", files=upload(make_csv(5))).json()
    assert body["batch_activated"] is True
    assert len(directory.hospitals) == 5
    assert len({row["hospital_id"] for row in body["hospitals"]}) == 5


def test_identical_rows_with_lost_replies_get_their_own_records(
    client: TestClient, directory: FakeDirectory
) -> None:
    directory.fail_next("POST", LOST_REPLY, LOST_REPLY)
    body = client.post("/hospitals/bulk", files=upload(b"name,address\nA,B\nA,B\nA,B\n")).json()
    assert body["batch_activated"] is True
    assert sorted(row["hospital_id"] for row in body["hospitals"]) == sorted(directory.hospitals)
    assert len(directory.hospitals) == 3


def test_duplicates_that_arrive_late_are_removed_before_activation(
    client: TestClient, directory: FakeDirectory
) -> None:
    directory.fail_next("POST", LATE_DUPLICATE)
    body = client.post("/hospitals/bulk", files=upload(make_csv(3))).json()
    assert body["batch_activated"] is True
    assert sorted(row["hospital_id"] for row in body["hospitals"]) == sorted(directory.hospitals)


def test_a_crash_leaves_the_batch_resumable(
    client: TestClient, directory: FakeDirectory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FakeDirectory, "in_batch", lambda *_: [{"unexpected": True}])
    body = client.post("/hospitals/bulk", files=upload(make_csv(2))).json()
    assert (body["status"], body["resumable"]) == ("failed", True)
    monkeypatch.undo()
    resumed = client.post(f"/hospitals/bulk/{body['batch_id']}/resume").json()
    assert resumed["batch_activated"] is True
    assert len(directory.hospitals) == 2


def test_partial_failure_is_not_activated_and_can_be_resumed(
    client: TestClient, directory: FakeDirectory
) -> None:
    directory.rejected_names = {"Hospital 2"}
    body = client.post("/hospitals/bulk", files=upload(make_csv(3))).json()
    assert (body["status"], body["resumable"], body["batch_activated"]) == ("failed", True, False)
    assert (body["processed_hospitals"], body["failed_hospitals"]) == (2, 1)
    assert not any(record["active"] for record in directory.hospitals.values())
    assert body["hospitals"][1]["error"]

    directory.rejected_names = set()
    creates = directory.calls["POST"]
    resumed = client.post(f"/hospitals/bulk/{body['batch_id']}/resume").json()
    assert resumed["batch_activated"] is True
    assert directory.calls["POST"] == creates + 1
    assert len(directory.hospitals) == 3
    assert client.post(f"/hospitals/bulk/{body['batch_id']}/resume").status_code == 409


def test_resume_recreates_records_the_directory_lost(
    client: TestClient, directory: FakeDirectory
) -> None:
    directory.fail_next("PATCH", 500, 500, 500)
    body = client.post("/hospitals/bulk", files=upload(make_csv(4))).json()
    assert (body["status"], body["processed_hospitals"]) == ("failed", 4)
    directory.hospitals.clear()
    resumed = client.post(f"/hospitals/bulk/{body['batch_id']}/resume").json()
    assert resumed["batch_activated"] is True
    assert len(directory.hospitals) == 4


def test_activation_with_a_lost_reply_still_counts(
    client: TestClient, directory: FakeDirectory
) -> None:
    directory.fail_next("PATCH", LOST_REPLY)
    body = client.post("/hospitals/bulk", files=upload(make_csv(2))).json()
    assert body["batch_activated"] is True


def test_directory_outage_fails_the_batch_without_creating(
    client: TestClient, directory: FakeDirectory
) -> None:
    directory.fail_next("GET", *[httpx.ConnectError] * 500)
    body = client.post("/hospitals/bulk", files=upload(make_csv(2))).json()
    assert (body["status"], body["failed_hospitals"]) == ("failed", 2)
    assert directory.calls["POST"] == 0


def test_discard_removes_created_hospitals(client: TestClient, directory: FakeDirectory) -> None:
    directory.rejected_names = {"Hospital 1"}
    batch_id = client.post("/hospitals/bulk", files=upload(make_csv(3))).json()["batch_id"]
    assert len(directory.hospitals) == 2
    assert client.delete(f"/hospitals/bulk/{batch_id}").json()["status"] == "discarded"
    assert directory.hospitals == {}
    assert client.delete(f"/hospitals/bulk/{batch_id}").status_code == 409


def test_failed_discard_leaves_the_batch_resumable(
    client: TestClient, directory: FakeDirectory
) -> None:
    directory.rejected_names = {"Hospital 1"}
    batch_id = client.post("/hospitals/bulk", files=upload(make_csv(2))).json()["batch_id"]
    directory.fail_next("DELETE", 500, 500, 500)
    assert client.delete(f"/hospitals/bulk/{batch_id}").status_code == 502
    assert client.get(f"/hospitals/bulk/{batch_id}").json()["resumable"] is True


def test_completed_batches_cannot_be_discarded(client: TestClient) -> None:
    batch_id = client.post("/hospitals/bulk", files=upload(make_csv(1))).json()["batch_id"]
    assert client.delete(f"/hospitals/bulk/{batch_id}").status_code == 409


def test_async_import_can_be_polled(client: TestClient, directory: FakeDirectory) -> None:
    directory.latency = 0.05
    response = client.post("/hospitals/bulk?wait=false", files=upload(make_csv(3)))
    assert response.status_code == 202
    location = response.headers["location"]
    deadline = time.monotonic() + 5
    while not (body := client.get(location).json())["batch_activated"]:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert body["status"] == "completed"


def test_slow_sync_import_hands_over_to_polling(
    make_client: Callable[..., TestClient], directory: FakeDirectory
) -> None:
    directory.latency = 0.3
    client = make_client(sync_wait_seconds=0.02)
    response = client.post("/hospitals/bulk", files=upload(make_csv(1)))
    assert response.status_code == 202
    assert response.json()["batch_activated"] is False


def test_websocket_streams_progress_until_done(
    client: TestClient, directory: FakeDirectory
) -> None:
    directory.latency = 0.05
    location = client.post("/hospitals/bulk?wait=false", files=upload(make_csv(3))).headers[
        "location"
    ]
    updates = []
    with client.websocket_connect(f"{location}/ws") as socket:
        while not updates or updates[-1]["status"] != "completed":
            updates.append(socket.receive_json())
    assert len(updates) > 1
    assert [u["processed_hospitals"] for u in updates] == sorted(
        u["processed_hospitals"] for u in updates
    )


def test_repeating_an_idempotency_key_returns_the_same_batch(
    client: TestClient, directory: FakeDirectory
) -> None:
    headers = {"Idempotency-Key": "key-12345"}
    first = client.post("/hospitals/bulk", files=upload(make_csv(2)), headers=headers).json()
    second = client.post("/hospitals/bulk", files=upload(make_csv(2)), headers=headers).json()
    assert first["batch_id"] == second["batch_id"]
    assert len(directory.hospitals) == 2
    clash = client.post("/hospitals/bulk", files=upload(make_csv(3)), headers=headers)
    assert (clash.status_code, clash.json()["error"]["code"]) == (422, "idempotency_mismatch")


def test_refuses_new_batches_at_capacity(
    make_client: Callable[..., TestClient], directory: FakeDirectory
) -> None:
    directory.latency = 0.3
    client = make_client(max_active_batches=1)
    client.post("/hospitals/bulk?wait=false", files=upload(make_csv(1)))
    response = client.post("/hospitals/bulk?wait=false", files=upload(make_csv(1)))
    assert (response.status_code, response.headers["retry-after"]) == (503, "10")
