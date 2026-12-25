import os
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Browser, Page, expect, sync_playwright

from app.config import Settings
from app.main import create_app
from tests.fake_directory import FakeDirectory

pytestmark = pytest.mark.e2e
SAMPLES = Path(__file__).parents[2] / "samples"


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.getenv("E2E_BROWSER_CHANNEL"))
        yield browser
        browser.close()


@pytest.fixture
def directory() -> FakeDirectory:
    return FakeDirectory(latency=0.2)


@pytest.fixture(params=[(1280, 800), (390, 844)], ids=["desktop", "mobile"])
def page(
    request: pytest.FixtureRequest, browser: Browser, directory: FakeDirectory
) -> Iterator[Page]:
    config = uvicorn.Config(create_app(Settings(), directory), port=0, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    width, height = request.param
    origin = f"http://127.0.0.1:{port}"
    seen = {"origin": origin, "localStorage": [{"name": "admit.tour", "value": "done"}]}
    context = browser.new_context(
        base_url=origin,
        viewport={"width": width, "height": height},
        storage_state={"cookies": [], "origins": [seen]},
    )
    context.set_default_timeout(8000)
    page = context.new_page()
    problems: list[str] = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.goto("/")
    yield page
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert problems == []
    context.close()
    server.should_exit = True
    thread.join(timeout=5)


def test_sample_import_goes_live(page: Page, directory: FakeDirectory) -> None:
    page.get_by_role("button", name="Use sample data").click()
    page.get_by_role("button", name="Import 12 hospitals").click()
    expect(page.get_by_role("heading", name="12 hospitals are live")).to_be_visible()
    page.get_by_role("link", name="View in the directory").click()
    expect(page.get_by_role("row")).to_have_count(13)
    assert all(hospital["active"] for hospital in directory.hospitals.values())


def test_problems_can_be_fixed_in_place(page: Page) -> None:
    page.set_input_files("#file", SAMPLES / "hospitals-with-errors.csv")
    expect(page.get_by_text("3 rows need fixing")).to_be_visible()
    page.get_by_role("button", name="Go to the first problem").click()
    page.keyboard.type("Riverside Hospital")
    page.get_by_label("Address for row 3").fill("7 Abbey Ln, Fairview")
    page.get_by_label("Phone for row 3").fill("555-0103")
    page.get_by_label("Phone for row 4").fill("")
    page.get_by_role("button", name="Remove row 5").click()
    page.get_by_role("button", name="Import 4 hospitals").click()
    expect(page.get_by_role("heading", name="4 hospitals are live")).to_be_visible()


def test_failed_import_can_be_resumed(page: Page, directory: FakeDirectory) -> None:
    directory.rejected_names = {"Harbour View Clinic"}
    page.get_by_role("button", name="Use sample data").click()
    page.get_by_role("button", name="Import 12 hospitals").click()
    expect(page.get_by_role("heading", name="1 hospital not created")).to_be_visible()
    directory.rejected_names = set()
    page.get_by_role("button", name="Resume import").click()
    expect(page.get_by_role("heading", name="12 hospitals are live")).to_be_visible()
    assert len(directory.hospitals) == 12


def test_failed_import_can_be_discarded(page: Page, directory: FakeDirectory) -> None:
    directory.rejected_names = {"Harbour View Clinic"}
    page.get_by_role("button", name="Use sample data").click()
    page.get_by_role("button", name="Import 12 hospitals").click()
    page.get_by_role("button", name="Discard batch").click()
    page.get_by_role("dialog").get_by_role("button", name="Discard batch").click()
    expect(page.get_by_role("heading", name="Batch discarded")).to_be_visible()
    assert directory.hospitals == {}


def test_unreadable_file_explains_itself(page: Page, tmp_path: Path) -> None:
    workbook = tmp_path / "hospitals.csv"
    workbook.write_bytes(b"PK\x03\x04binary")
    page.set_input_files("#file", workbook)
    expect(page.get_by_role("alert")).to_contain_text("Excel workbook")


def test_template_can_be_downloaded_and_imported(page: Page, tmp_path: Path) -> None:
    with page.expect_download() as download:
        page.get_by_role("link", name="Download the template").click()
    template = tmp_path / "hospitals-template.csv"
    download.value.save_as(template)
    page.set_input_files("#file", template)
    expect(page.get_by_text("Everything checks out.")).to_be_visible()


def test_source_code_is_linked(page: Page) -> None:
    link = page.get_by_role("banner").get_by_role("link", name="Source code on GitHub")
    expect(link).to_have_attribute("href", "https://github.com/geekyshubham/admit")
    expect(link).to_have_attribute("rel", "noopener noreferrer")
    expect(page.get_by_role("contentinfo").get_by_role("link", name="Source code")).to_be_visible()


def test_theme_follows_the_system_until_changed(page: Page) -> None:
    root = page.locator("html")
    page.emulate_media(color_scheme="dark")
    page.reload()
    expect(root).to_have_attribute("data-theme", "dark")
    page.get_by_role("button", name="Switch to light theme").click()
    expect(root).to_have_attribute("data-theme", "light")
    page.reload()
    expect(root).to_have_attribute("data-theme", "light")


def test_api_reference_can_send_requests(page: Page, directory: FakeDirectory) -> None:
    page.goto("/docs")
    expect(page.get_by_role("heading", name="API reference")).to_be_visible()
    validate = page.locator("#validate-a-csv")
    validate.get_by_label("Response status").select_option("429")
    expect(validate.get_by_label("Response", exact=True)).to_contain_text("rate_limited")
    validate.get_by_role("button", name="Try it").click()
    validate.get_by_role("button", name="Use sample data").click()
    expect(validate.get_by_text("sample.csv")).to_be_visible()
    validate.get_by_role("button", name="Send request").click()
    expect(validate.get_by_label("Live response", exact=True)).to_contain_text('"total_rows": 12')
    assert directory.hospitals == {}


def test_api_reference_links_to_a_section(page: Page) -> None:
    page.goto("/#/api/limits")
    expect(page.get_by_role("heading", name="Limits", exact=True)).to_be_in_viewport()


def test_tour_plays_on_the_first_visit_only(page: Page, directory: FakeDirectory) -> None:
    page.evaluate("localStorage.removeItem('admit.tour')")
    page.reload()
    tour = page.get_by_role("dialog")
    expect(tour.get_by_role("heading", name="Drop in a CSV")).to_be_focused()
    expect(tour.get_by_role("heading", name="Fix mistakes on the spot")).to_be_visible(timeout=9000)
    page.keyboard.press("Escape")
    expect(tour).to_be_hidden()
    expect(page.get_by_role("button", name="How it works")).to_be_focused()
    page.reload()
    page.wait_for_timeout(1600)
    expect(tour).to_be_hidden()
    assert directory.hospitals == {}


def test_tour_can_be_replayed_and_ends_with_the_sample(page: Page) -> None:
    page.get_by_role("button", name="How it works").click()
    tour = page.get_by_role("dialog")
    for title in ("Fix mistakes", "Import them", "Watch them", "Find them"):
        tour.get_by_role("button", name="Next").click()
        expect(tour.get_by_role("heading", name=title)).to_be_in_viewport()
    tour.get_by_role("button", name="Try sample data").click()
    expect(page.get_by_role("button", name="Import 12 hospitals")).to_be_enabled()


def test_directory_pages_can_be_browsed(page: Page, directory: FakeDirectory) -> None:
    for number in range(1, 46):
        directory.hospitals[number] = {
            "id": number,
            "name": f"Hospital {number}",
            "address": f"{number} Main St",
            "phone": None,
            "creation_batch_id": None,
            "active": number % 9 != 0,
        }
    page.get_by_role("link", name="Directory", exact=True).click()
    expect(page.get_by_text("Showing 1 to 20 of 45 hospitals")).to_be_visible()
    page.get_by_role("button", name="Next").click()
    page.get_by_role("button", name="Next").click()
    expect(page.get_by_text("Showing 41 to 45 of 45 hospitals")).to_be_visible()
    page.reload()
    expect(page.get_by_text("Showing 41 to 45 of 45 hospitals")).to_be_visible()
    page.get_by_role("radio", name="Inactive").check()
    expect(page.get_by_text("Showing 1 to 5 of 5 hospitals")).to_be_visible()
    page.get_by_role("link", name="Directory", exact=True).click()
    expect(page.get_by_text("Showing 1 to 20 of 45 hospitals")).to_be_visible()
    page.get_by_label("Rows per page").select_option("50")
    expect(page.get_by_role("row")).to_have_count(46)
    page.get_by_label("Search hospitals").fill("hospital 45")
    expect(page.get_by_role("row")).to_have_count(2)
