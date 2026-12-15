"""Browser check for the CSV create page's URL-based POST.

The filter change must reach the pushed URL before Generate runs. The stored
export must then carry the changed filter, not the filters rendered at first
load.
"""

import re
from datetime import date
from urllib.parse import parse_qs, urlencode, urlparse

import pytest
from django.urls import reverse
from playwright.sync_api import Page
from pytest_django.live_server_helper import LiveServer

from coda.apps.exports.models import FundingRequestCSVExport
from coda.apps.publications.models import LinkType
from tests import modelfactory
from tests.page_objects import filter_ui_selectors


@pytest.fixture
def link_types() -> None:
    """Recreate link types after transactional test truncation."""
    LinkType.objects.get_or_create(name="DOI")
    LinkType.objects.get_or_create(name="ISBN")


@pytest.mark.ui_test
@pytest.mark.django_db(transaction=True)
def test__csv_create__changed_filter_reaches_the_posted_url(
    link_types: None,
    coda_page: Page,
    live_server: LiveServer,
) -> None:
    title = "UI Round Trip Export"
    search_term = "UI Round Trip Publication"
    funding_request = modelfactory.fundingrequest(title=search_term)
    funding_request.request_date = date(2024, 3, 5)
    funding_request.save()

    query = urlencode({"start_date": "2024-01-01", "end_date": "2024-12-31"})
    coda_page.set_viewport_size({"width": 1440, "height": 900})
    coda_page.goto(f"{live_server.url}{reverse('exports:fundingrequests_csv_create')}?{query}")
    coda_page.wait_for_function("() => typeof htmx !== 'undefined'")

    coda_page.locator("#id_title").fill(title)
    coda_page.locator("#id_decimal_separator").select_option(",")

    search = coda_page.locator(filter_ui_selectors.FILTER_SEARCH)
    with coda_page.expect_request(
        lambda request: "fundingrequests-csv/create/region/" in request.url
    ):
        search.press_sequentially(search_term, delay=20)
    coda_page.wait_for_function(filter_ui_selectors.HTMX_IDLE_EXPRESSION)

    pushed = parse_qs(urlparse(coda_page.url).query)
    assert pushed["search_term"] == [search_term]
    assert pushed["start_date"] == ["2024-01-01"]
    assert pushed["end_date"] == ["2024-12-31"]
    assert pushed["title"] == [title]
    assert pushed["decimal_separator"] == [","]

    coda_page.locator("#id_title").press("Enter")
    coda_page.wait_for_url(re.compile(r"/exports/fundingrequests-csv/\d+/"))

    export = FundingRequestCSVExport.objects.get(name=title)
    assert export.filters["search_term"] == search_term
    assert export.filters["start_date"] == "2024-01-01"
    assert export.filters["end_date"] == "2024-12-31"
    assert export.filters["decimal_separator"] == ","
    assert "title" not in export.filters


@pytest.mark.ui_test
@pytest.mark.django_db(transaction=True)
def test__csv_create__changed_period_updates_preview_and_url(
    link_types: None,
    coda_page: Page,
    live_server: LiveServer,
) -> None:
    funding_request = modelfactory.fundingrequest(title="Period Preview Publication")
    funding_request.request_date = date(2024, 3, 5)
    funding_request.save()

    query = urlencode({"start_date": "2024-01-01", "end_date": "2024-12-31"})
    coda_page.set_viewport_size({"width": 1440, "height": 900})
    coda_page.goto(f"{live_server.url}{reverse('exports:fundingrequests_csv_create')}?{query}")
    coda_page.wait_for_function("() => typeof htmx !== 'undefined'")

    assert coda_page.locator("#csv-period-form").count() == 1
    assert coda_page.locator("#filter-sidebar-form #id_start_date").count() == 0

    with coda_page.expect_request(
        lambda request: "fundingrequests-csv/create/region/" in request.url
    ):
        coda_page.locator("#id_start_date").fill("2024-02-01")
    coda_page.wait_for_function(filter_ui_selectors.HTMX_IDLE_EXPRESSION)

    pushed = parse_qs(urlparse(coda_page.url).query)
    assert pushed["start_date"] == ["2024-02-01"]
    assert pushed["end_date"] == ["2024-12-31"]
    assert coda_page.locator("#csv-period-fields #id_start_date").input_value() == "2024-02-01"
    assert coda_page.evaluate("document.activeElement.id") == "id_start_date"
    assert "Period Preview Publication" in coda_page.locator("#csv-create-region").inner_text()


@pytest.mark.ui_test
@pytest.mark.django_db(transaction=True)
def test__csv_create__bottom_submit_button_creates_export(
    link_types: None,
    coda_page: Page,
    live_server: LiveServer,
) -> None:
    funding_request = modelfactory.fundingrequest(title="Bottom Submit Publication")
    funding_request.request_date = date(2024, 3, 5)
    funding_request.save()

    title = "Bottom Submit Export"
    query = urlencode({"start_date": "2024-01-01", "end_date": "2024-12-31"})
    coda_page.goto(f"{live_server.url}{reverse('exports:fundingrequests_csv_create')}?{query}")
    coda_page.wait_for_function("() => typeof htmx !== 'undefined'")

    coda_page.locator("#id_title").fill(title)
    coda_page.locator("#csv-export-submit").click()
    coda_page.wait_for_url(re.compile(r"/exports/fundingrequests-csv/\d+/"))

    export = FundingRequestCSVExport.objects.get(name=title)
    assert export.filters["start_date"] == "2024-01-01"
    assert export.filters["end_date"] == "2024-12-31"
