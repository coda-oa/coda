"""Reuse: a stored export row reopens the create page with the same filters.

Reuse is a plain link. The detail page URL contains the stored filters and no
title, so the new export gets a new name. The create page binds the shared
filter form to that query string. A reuse click proves that the stored
vocabulary and the sidebar vocabulary agree.
"""

from urllib.parse import parse_qs, urlparse

import pytest
from django.test import Client
from django.urls import reverse
from django.utils.html import escape

from coda.apps.exports.models import FundingRequestCSVExport
from tests import modelfactory

CSV_HEADER = "request_id;publication_title;doi;contract_name;invoice_number;position_amount\n"


def _reuse_url(client: Client, filters: dict[str, object]) -> str:
    if not any(key in filters for key in ("period_start", "period_end", "start_date", "end_date")):
        filters = {
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
            **filters,
        }
    export = FundingRequestCSVExport.objects.create(
        name="Reusable Export",
        filters=filters,
        record_count=0,
        csv_content=CSV_HEADER,
    )
    response = client.get(reverse("exports:fundingrequests_csv_detail", args=[export.id]))

    assert response.status_code == 200
    reuse_url = response.context["reuse_url"]
    assert isinstance(reuse_url, str)
    return reuse_url


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__reuse_link__carries_the_stored_filters_without_the_title(client: Client) -> None:
    reuse_url = _reuse_url(
        client,
        {"period_start": "2024-01-01", "period_end": "2024-12-31", "decimal_separator": ","},
    )
    parsed = urlparse(reuse_url)

    assert parsed.path == reverse("exports:fundingrequests_csv_create")
    assert parse_qs(parsed.query) == {
        "start_date": ["2024-01-01"],
        "end_date": ["2024-12-31"],
        "decimal_separator": [","],
    }


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__detail_page__renders_the_reuse_link_with_normalized_sidebar_keys(
    client: Client,
) -> None:
    export = FundingRequestCSVExport.objects.create(
        name="Reusable Export",
        filters={
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
            "processing_status": "open,approved",
        },
        record_count=0,
        csv_content=CSV_HEADER,
    )

    response = client.get(reverse("exports:fundingrequests_csv_detail", args=[export.id]))

    reuse_url = str(response.context["reuse_url"])

    assert f'href="{escape(reuse_url)}">Reuse Filters For New Export</a>' in (
        response.content.decode()
    )
    assert parse_qs(urlparse(reuse_url).query) == {
        "start_date": ["2024-01-01"],
        "end_date": ["2024-12-31"],
        "processing_status": ["open", "approved"],
    }


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__reuse_link__reopens_the_create_page_with_both_period_bounds(client: Client) -> None:
    reuse_url = _reuse_url(client, {"start_date": "2024-01-01", "end_date": "2024-12-31"})

    response = client.get(reuse_url)

    assert response.status_code == 200
    assert response.context is not None
    assert response.context["preview_state"] == "count"


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({"processing_status": "open,approved"}, ["open", "approved"]),
        ({"publication_states": ["Published"]}, ["Published"]),
        ({"publication_type": "article"}, ["Article"]),
        ({"payment_methods": ["direct", "reimbursement"]}, ["direct", "reimbursement"]),
        ({"open_access_type": "Gold,Hybrid"}, ["Gold", "Hybrid"]),
        ({"payment_status": "paid,unpaid"}, ["Paid", "Unpaid"]),
    ],
    ids=[
        "processing-status",
        "publication-states",
        "publication-type",
        "payment-methods",
        "open-access-type",
        "payment-status",
    ],
)
@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__reuse_link__shows_the_stored_filter_as_a_chip(
    client: Client,
    filters: dict[str, object],
    expected: list[str],
) -> None:
    reuse_url = _reuse_url(client, filters)

    response = client.get(reuse_url)
    content = response.content.decode()

    for value in expected:
        assert f"<span>{value}</span>" in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__reuse_link__names_the_stored_contract_and_funding_source(
    client: Client,
) -> None:
    contract = modelfactory.contract()
    contract.name = "Reuse Contract"
    contract.save()
    budget = modelfactory.budget(name="Reuse Budget")

    reuse_url = _reuse_url(
        client,
        {"contract_name": str(contract.pk), "funding_source": str(budget.pk)},
    )

    content = client.get(reuse_url).content.decode()

    assert "<span>Reuse Contract</span>" in content
    assert "<span>Reuse Budget</span>" in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__reuse_link__prefills_the_decimal_separator(client: Client) -> None:
    reuse_url = _reuse_url(client, {"decimal_separator": ","})

    content = client.get(reuse_url).content.decode()

    assert '<option value="," selected>' in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__reuse_link__transfers_the_stored_search_term_into_the_search_box(
    client: Client,
) -> None:
    """The search term is the toolbar input's own value, not a chip (the shared
    rail shows it where it was typed), so it transfers separately."""
    reuse_url = _reuse_url(client, {"search_term": "apc"})

    content = client.get(reuse_url).content.decode()

    assert 'name="search_term"' in content
    assert 'value="apc"' in content
