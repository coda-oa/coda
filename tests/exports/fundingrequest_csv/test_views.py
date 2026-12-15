import re
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.contrib.messages import get_messages
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from coda.apps.exports.models import FundingRequestCSVExport
from coda.apps.fundingrequests.models import Label
from coda.contexts.finance.services import invoice_service
from coda.domain.finance import invoice_positions
from coda.domain.finance.costtypes import PublicationCostType
from coda.domain.finance.invoice import CreditorId
from coda.domain.finance.invoice_positions import PublicationItem
from coda.domain.finance.taxrate import TaxRate
from coda.domain.money import Currency, Money
from coda.domain.publication.publication import PublicationId
from tests import domainfactory, modelfactory
from tests.exports.fundingrequest_csv.helpers import create_invoice_with_funding_assignments


def _create_url(query: str) -> str:
    """Build the create URL with the filter state in the query string."""
    return f"{reverse('exports:fundingrequests_csv_create')}?{query}"


def _toolbar_form(content: str) -> str:
    match = re.search(r'<form id="filter-toolbar-form"[^>]*>', content)
    assert match is not None
    return match.group(0)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__filter_toolbar__novalidate_only_on_csv_create(client: Client) -> None:
    create = client.get(reverse("exports:fundingrequests_csv_create"))
    list_page = client.get(reverse("fundingrequests:list"))
    reporting = client.get(
        reverse("reporting:stats_fundingrequests"),
        {"start_date": "2024-01-01", "end_date": "2024-12-31"},
    )

    assert "novalidate" in _toolbar_form(create.content.decode())
    assert "novalidate" not in _toolbar_form(list_page.content.decode())
    assert "novalidate" not in _toolbar_form(reporting.content.decode())


PREVIEW_COLUMNS = [
    "request_id",
    "publication_title",
    "doi",
    "contract_name",
    "invoice_number",
    "position_amount",
]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__fundingrequest_csv_empty_export_detail_page__is_opened__context_contains_export_details(
    client: Client,
) -> None:
    csv_content = "request_id;publication_title;doi;contract_name;invoice_number;position_amount\n"

    export = FundingRequestCSVExport.objects.create(
        name="Test Export",
        filters={
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
        },
        record_count=0,
        csv_content=csv_content,
    )

    response = client.get(reverse("exports:fundingrequests_csv_detail", args=[export.id]))

    assert response.status_code == 200
    assert "export" in response.context
    assert response.context["export"] == export
    assert "preview_rows" in response.context
    assert "preview_columns" in response.context
    assert response.context["preview_rows"] == []
    assert response.context["preview_columns"] == PREVIEW_COLUMNS


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__fundingrequest_csv_export_detail_page_with_data__is_opened__context_contains_export_details_and_preview_data(
    client: Client,
) -> None:
    export = FundingRequestCSVExport.objects.create(
        name="Test Export with Data",
        filters={
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
        },
        record_count=100,
        csv_content=(
            "request_id;publication_title;doi;contract_name;invoice_number;position_amount\n"
            "REQ-1;Test Publication;;;INV-1;100.00\n"
            "REQ-2;Another Publication;;;INV-2;200.00\n"
        ),
    )

    response = client.get(reverse("exports:fundingrequests_csv_detail", args=[export.id]))

    assert response.status_code == 200
    assert "export" in response.context
    assert response.context["export"] == export
    assert "preview_rows" in response.context
    assert "preview_columns" in response.context
    assert len(response.context["preview_rows"]) <= 50
    assert response.context["preview_columns"] == PREVIEW_COLUMNS


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test_fundingrequest_csv_export_create_view__is_opened__creates_export_and_redirects_to_detail_page(
    client: Client,
) -> None:
    fundingrequest = modelfactory.fundingrequest(title="Export Creation Test Publication")
    fundingrequest.request_date = date(2024, 3, 5)
    fundingrequest.save()

    position = domainfactory.publication_position(PublicationId(fundingrequest.publication.id))
    creditor = modelfactory.creditor()
    invoice = domainfactory.invoice(creditor=CreditorId(creditor.pk), positions=[position])
    invoice_service.save(invoice)

    title = "Funding Request Export Test"

    response = client.post(
        _create_url("start_date=2024-01-01&end_date=2024-12-31"),
        data={"title": title},
    )

    assert response.status_code == 302
    export = FundingRequestCSVExport.objects.get(name=title)
    assert export is not None
    assert response["Location"] == reverse("exports:fundingrequests_csv_detail", args=[export.id])
    assert [str(m) for m in get_messages(response.wsgi_request)] == [
        f"CSV export '{title}' created successfully."
    ]
    assert export.filters["start_date"] == "2024-01-01"
    assert export.filters["end_date"] == "2024-12-31"
    assert export.record_count == 1


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test_fundingrequest_csv_export_create_view__split_funding_assignments__record_count_counts_csv_rows(
    client: Client,
) -> None:
    """A position with two funding assignments flattens to two CSV rows;
    record_count must reflect the serialised rows, not the request count."""
    fundingrequest = modelfactory.fundingrequest(title="Split Funding Publication")
    fundingrequest.request_date = date(2024, 3, 5)
    fundingrequest.save()

    create_invoice_with_funding_assignments(fundingrequest)

    response = client.post(
        _create_url("start_date=2024-01-01&end_date=2024-12-31"),
        data={"title": "Split Funding Export"},
    )

    assert response.status_code == 302
    export = FundingRequestCSVExport.objects.get(name="Split Funding Export")
    export.refresh_from_db()
    data_rows = len(export.csv_content.splitlines()) - 1  # minus header
    assert export.record_count == data_rows == 2


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test_fundingrequest_csv_export_create_view__is_opened__form_offers_decimal_separator_choices(
    client: Client,
) -> None:
    response = client.get(reverse("exports:fundingrequests_csv_create"))

    assert response.status_code == 200
    content = response.content.decode()
    assert 'name="decimal_separator"' in content
    assert ". (English/ISO)" in content
    assert ", (e.g. German)" in content
    assert '<option value="," selected>' in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test_fundingrequest_csv_export_create_view__decimal_separator_comma__is_stored_in_export_filters(
    client: Client,
) -> None:
    response = client.post(
        _create_url("start_date=2024-01-01&end_date=2024-12-31"),
        data={"title": "Comma Separator Export", "decimal_separator": ","},
    )

    assert response.status_code == 302
    export = FundingRequestCSVExport.objects.get(name="Comma Separator Export")
    assert export.filters["decimal_separator"] == ","


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test_fundingrequest_csv_export_download__is_called__starts_with_utf8_bom(
    client: Client,
) -> None:
    response = client.post(
        _create_url("start_date=2024-01-01&end_date=2024-12-31"),
        data={"title": "Encoding Test Export"},
    )

    assert response.status_code == 302
    export = FundingRequestCSVExport.objects.get(name="Encoding Test Export")
    assert not export.csv_content.startswith("\ufeff")

    response = client.get(reverse("exports:fundingrequests_csv_download", args=[export.id]))

    # b"\xef\xbb\xbf" is the UTF-8 byte order mark (BOM). Excel needs it to
    # detect the file as UTF-8; without it Excel assumes Windows-1252 and
    # garbles umlauts (ä -> Ã¤).
    assert response.status_code == 200
    assert response.content[:3] == b"\xef\xbb\xbf"


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test_fundingrequest_csv_export_delete_view__is_called__deletes_export_and_returns_success_response(
    client: Client,
) -> None:
    export = FundingRequestCSVExport.objects.create(
        name="Export to Delete",
        filters={
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
        },
        record_count=0,
        csv_content="request_id;publication_title;doi;contract_name;invoice_number;position_amount\n",
    )

    response = client.post(reverse("exports:fundingrequests_csv_delete", args=[export.id]))

    assert response.status_code == 200
    with pytest.raises(FundingRequestCSVExport.DoesNotExist):
        FundingRequestCSVExport.objects.get(id=export.id)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__fundingrequest_csv_detail_page__renders_preview_from_stored_csv_snapshot(
    client: Client,
) -> None:
    export = FundingRequestCSVExport.objects.create(
        name="Stored CSV Export",
        filters={
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
        },
        record_count=1,
        csv_content=(
            "request_id;publication_title;doi;contract_name;invoice_number;position_amount\n"
            "REQ-1;Stored Publication;;;INV-1;100.00\n"
        ),
    )

    response = client.get(reverse("exports:fundingrequests_csv_detail", args=[export.id]))

    assert response.status_code == 200
    assert response.context is not None
    assert len(response.context["preview_rows"]) == 1

    preview_rows = response.context["preview_rows"]

    row = preview_rows[0]

    assert row[0] == "REQ-1"
    assert row[1] == "Stored Publication"
    assert row[4] == "INV-1"
    assert row[5] == pytest.approx(100.00)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test_fundingrequest_csv_export_create_view__publication_type_filter__is_stored(
    client: Client,
) -> None:
    title = "Funding Request Export With Publication Type"

    response = client.post(
        _create_url("start_date=2024-01-01&end_date=2024-12-31&publication_type=article"),
        data={"title": title},
    )

    assert response.status_code == 302
    export = FundingRequestCSVExport.objects.get(name=title)
    assert export.filters["publication_type"] == "article"


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test_fundingrequest_csv_export_create_view__contract_filter__is_stored(
    client: Client,
) -> None:
    contract = modelfactory.contract()
    title = "Funding Request Export With Contract"

    response = client.post(
        _create_url(f"start_date=2024-01-01&end_date=2024-12-31&contract_name={contract.id}"),
        data={"title": title},
    )

    assert response.status_code == 302
    export = FundingRequestCSVExport.objects.get(name=title)
    assert export.filters["contract_name"] == str(contract.id)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__fundingrequest_csv_detail_page__content_missing__shows_metadata_and_content_missing_flag(
    client: Client,
) -> None:
    export = FundingRequestCSVExport.objects.create(
        name="Missing Content Export",
        filters={
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
        },
        record_count=42,
    )

    response = client.get(reverse("exports:fundingrequests_csv_detail", args=[export.id]))

    assert response.status_code == 200
    assert response.context["content_missing"] is True
    assert response.context["export"] == export


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__fundingrequest_csv_detail_page__content_missing__provides_regen_url(
    client: Client,
) -> None:
    export = FundingRequestCSVExport.objects.create(
        name="Missing Content Export",
        filters={
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
        },
        record_count=42,
    )

    response = client.get(reverse("exports:fundingrequests_csv_detail", args=[export.id]))

    assert response.status_code == 200
    assert "regen_url" in response.context
    assert response.context["regen_url"] == reverse(
        "exports:fundingrequests_csv_regen", args=[export.id]
    )


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__fundingrequest_csv_download__content_missing__returns_correct_404_error(
    client: Client,
) -> None:
    export = FundingRequestCSVExport.objects.create(
        name="Missing Download",
        filters={
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
        },
        record_count=0,
    )

    response = client.get(reverse("exports:fundingrequests_csv_download", args=[export.id]))

    assert response.status_code == 404


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__fundingrequest_csv_download__content_present__returns_csv_with_filename(
    client: Client,
) -> None:
    export = FundingRequestCSVExport.objects.create(
        name="Download Export",
        filters={
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
        },
        record_count=1,
        csv_content=(
            "request_id;publication_title;doi;contract_name;invoice_number;position_amount\n"
            "REQ-1;Downloaded Publication;;;INV-1;100.00\n"
        ),
    )

    response = client.get(reverse("exports:fundingrequests_csv_download", args=[export.id]))

    assert response.status_code == 200
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    assert f'filename="download-export-{export.id}.csv"' in response["Content-Disposition"]
    content = response.content.decode("utf-8-sig")
    assert content.splitlines()[0].startswith("request_id;publication_title")
    assert "Downloaded Publication" in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(
    "filters",
    [
        {"period_start": "2024-01-01", "period_end": "2024-12-31"},
        {"start_date": "2024-01-01", "end_date": "2024-12-31"},
    ],
    ids=["legacy", "mixed"],
)
def test__fundingrequest_csv_regen__called_with_existing_export__regenerates_csv_using_stored_filters(
    client: Client,
    filters: dict[str, str],
) -> None:
    fundingrequest = modelfactory.fundingrequest(title="Regen Test Publication")
    fundingrequest.request_date = date(2024, 3, 5)
    fundingrequest.save()

    position = domainfactory.publication_position(PublicationId(fundingrequest.publication.id))
    creditor = modelfactory.creditor()
    invoice = domainfactory.invoice(creditor=CreditorId(creditor.pk), positions=[position])
    invoice_service.save(invoice)

    export = FundingRequestCSVExport.objects.create(
        name="Regen Export",
        filters=filters,
        record_count=0,
        csv_content=(
            "request_id;publication_title;doi;contract_name;invoice_number;position_amount\n"
            "REQ-1;Old;;;INV-1;100.00\n"
        ),
    )

    response = client.post(reverse("exports:fundingrequests_csv_regen", args=[export.id]))

    assert response.status_code == 302
    assert response["Location"] == reverse("exports:fundingrequests_csv_detail", args=[export.id])
    assert [str(m) for m in get_messages(response.wsgi_request)] == [
        "CSV export 'Regen Export' regenerated successfully."
    ]
    export.refresh_from_db()
    assert "Regen Test Publication" in export.csv_content
    assert export.record_count == 1


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__fundingrequest_csv_regen__legacy_and_mixed_rows__produce_same_content(
    client: Client,
) -> None:
    fundingrequest = modelfactory.fundingrequest(title="Regen Equality Publication")
    fundingrequest.request_date = date(2024, 3, 5)
    fundingrequest.save()

    position = invoice_positions.create(
        item=PublicationItem(
            PublicationId(fundingrequest.publication.id),
            cost_type=PublicationCostType("gold-oa"),
        ),
        cost=Money(Decimal("1500.00"), Currency.EUR),
        tax_rate=TaxRate.from_percentage(19),
    )
    invoice = domainfactory.invoice(
        creditor=CreditorId(modelfactory.creditor().pk), positions=[position]
    )
    invoice_service.save(invoice)

    contents: list[str] = []
    for filters in (
        {
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
            "decimal_separator": ",",
        },
        {
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "decimal_separator": ",",
        },
    ):
        export = FundingRequestCSVExport.objects.create(
            name="Regen Equality Export",
            filters=filters,
            record_count=0,
            csv_content="",
        )
        response = client.post(reverse("exports:fundingrequests_csv_regen", args=[export.id]))
        assert response.status_code == 302
        export.refresh_from_db()
        contents.append(export.csv_content)

    assert contents[0] == contents[1]
    assert "Regen Equality Publication" in contents[0]
    assert "1500,00" in contents[0]


def test__download_filename__empty_slug__uses_the_export_fallback() -> None:
    export = FundingRequestCSVExport(name="###")
    export.id = 42

    assert export.download_filename == "export-42.csv"


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        ({}, ""),
        ({"period_start": "2024-01-01"}, "2024-01-01"),
        ({"start_date": "2024-01-01"}, "2024-01-01"),
        ({"period_end": "2024-12-31"}, "2024-12-31"),
        ({"start_date": "", "period_start": "2024-01-01"}, ""),
        (
            {"period_start": "2024-01-01", "period_end": "2024-12-31"},
            "2024-01-01 to 2024-12-31",
        ),
    ],
    ids=["empty", "legacy-start-only", "mixed-start-only", "end-only", "empty-new-key", "full"],
)
def test__period_text__partial_or_empty_filters__renders_available_bounds(
    filters: dict[str, str],
    expected: str,
) -> None:
    assert FundingRequestCSVExport(filters=filters).period_text == expected


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(
    "filters",
    [
        {"period_start": "2024-01-01", "period_end": "2024-12-31"},
        {"start_date": "2024-01-01", "end_date": "2024-12-31"},
    ],
    ids=["legacy", "mixed"],
)
def test__export_list__period_text__renders_both_vocabularies(
    client: Client,
    filters: dict[str, str],
) -> None:
    FundingRequestCSVExport.objects.create(
        name="Period Row Export",
        filters=filters,
        record_count=0,
    )

    response = client.get(reverse("exports:fundingrequests_csv_list"))

    assert response.status_code == 200
    assert "2024-01-01 to 2024-12-31" in response.content.decode()


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__export_list__is_ordered_by_created_at_descending(client: Client) -> None:
    now = timezone.now()
    older = FundingRequestCSVExport.objects.create(
        name="a_old.csv",
        filters={},
        record_count=0,
    )
    older.created_at = now - timedelta(days=2)
    older.save()
    newer = FundingRequestCSVExport.objects.create(
        name="b_new.csv",
        filters={},
        record_count=0,
    )
    newer.created_at = now
    newer.save()

    response = client.get(reverse("exports:fundingrequests_csv_list"))

    assert response.status_code == 200
    assert [e.name for e in response.context["entities"]] == ["b_new.csv", "a_old.csv"]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__invalid_processing_status_in_url__creating_export__runs_unfiltered_but_stores_the_chip(
    client: Client,
) -> None:
    """Only the title and the period are hard rules.

    A rejected filter value drops out of the criteria. The export runs without
    that criterion. The raw value stays stored, so the detail page shows a
    removable chip.
    """
    response = client.post(
        _create_url("start_date=2024-01-01&end_date=2024-12-31&processing_status=bogus"),
        data={"title": "Dropped Criterion Export"},
    )

    assert response.status_code == 302
    export = FundingRequestCSVExport.objects.get(name="Dropped Criterion Export")
    assert export.filters["processing_status"] == ["bogus"]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__inverted_period_dates__creating_export__renders_the_date_error_without_creating(
    client: Client,
) -> None:
    response = client.post(
        _create_url("start_date=2024-12-31&end_date=2024-01-01"),
        data={"title": "Bad Period Export"},
    )

    assert response.status_code == 200
    content = response.content.decode()
    assert "Start date 2024-12-31 must be before end date 2024-01-01" in content
    assert 'aria-invalid="true"' in content
    assert 'aria-describedby="date-range-error"' in content
    assert FundingRequestCSVExport.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_region__inverted_period__swaps_the_date_error_out_of_band(
    client: Client,
) -> None:
    response = client.get(
        reverse("exports:fundingrequests_csv_create_region"),
        {"start_date": "2024-12-31", "end_date": "2024-01-01"},
        headers={"HX-Request": "true"},
    )
    content = response.content.decode()

    assert response.status_code == 200
    assert "Start date 2024-12-31 must be before end date 2024-01-01" in content
    assert 'hx-swap-oob="innerHTML:#csv-period-fields"' in content
    assert 'aria-invalid="true"' in content
    assert 'aria-describedby="date-range-error"' in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__malformed_date_in_create_post__creating_export__keeps_the_rejected_value(
    client: Client,
) -> None:
    """The POST is authoritative for the panel, the URL for the rail: both keep
    what the user entered so nothing has to be typed twice."""
    response = client.post(
        _create_url("start_date=01.01.2024&end_date=2024-12-31"),
        data={"title": "Keep Me"},
    )

    content = response.content.decode()
    assert 'value="Keep Me"' in content
    assert 'value="01.01.2024"' in content
    assert FundingRequestCSVExport.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__missing_period_end_in_create_post__creating_export__requires_both_bounds(
    client: Client,
) -> None:
    response = client.post(_create_url("start_date=2024-01-01"), data={"title": "No End Date"})

    assert response.status_code == 200
    assert "This field is required" in response.content.decode()
    assert FundingRequestCSVExport.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__blank_title_in_create_post__creating_export__re_renders_the_panel_error(
    client: Client,
) -> None:
    response = client.post(
        _create_url("start_date=2024-01-01&end_date=2024-12-31"),
        data={"title": "   "},
    )

    assert response.status_code == 200
    assert "This field is required" in response.content.decode()
    assert FundingRequestCSVExport.objects.count() == 0


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_post__posted_title_wins_over_the_url_copy(client: Client) -> None:
    response = client.post(
        _create_url("start_date=2024-01-01&end_date=2024-12-31&title=Stale&decimal_separator=."),
        data={"title": "Fresh", "decimal_separator": ","},
    )

    assert response.status_code == 302
    export = FundingRequestCSVExport.objects.get(name="Fresh")
    assert "title" not in export.filters
    assert export.filters["decimal_separator"] == ","


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_post__display_state_never_reaches_the_stored_filters(
    client: Client,
) -> None:
    response = client.post(
        _create_url(
            "start_date=2024-01-01&end_date=2024-12-31&search_term=apc"
            "&sort_by=date_asc&page=3&per_page=50&compare=1&tab=publication&resolution=monthly"
        ),
        data={"title": "Whitelist Export"},
    )

    assert response.status_code == 302
    export = FundingRequestCSVExport.objects.get(name="Whitelist Export")

    assert set(export.filters) == {"start_date", "end_date", "search_term"}


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_page_get__renders_the_shared_rail_and_the_export_panel(
    client: Client,
) -> None:
    response = client.get(reverse("exports:fundingrequests_csv_create"))
    content = response.content.decode()

    assert response.status_code == 200
    # The shared rail, not a page-local copy of the fields.
    assert 'id="filter-sidebar-form"' in content
    assert 'name="search_term"' in content
    assert 'name="processing_status"' in content
    # No Apply button: the region request is the sidebar's own change event.
    assert "Apply" not in content
    # The POST form carries no action, so the live document URL supplies the
    # filters.
    panel_form = re.search(r'<form id="csv-export-form"[^>]*>', content)
    assert panel_form is not None
    assert "action" not in panel_form.group(0)
    assert "Generate CSV Export" in content
    assert 'name="decimal_separator"' in content
    assert 'placeholder="Search requests by title, author, journal, publisher or ID"' in content
    assert 'aria-label="Search funding requests"' in content
    assert content.index("Export Parameters") < content.index('id="filter-sidebar-form"')
    assert 'id="csv-period-form"' in content
    assert 'name="start_date"' in content
    assert 'name="end_date"' in content
    assert 'for="id_start_date">Start Date*' in content
    assert 'for="id_end_date">End Date*' in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_page_get__offers_every_label_to_an_export(
    client: Client,
) -> None:
    """The CSV pages offer all labels. The live list page offers only used labels."""
    label = Label.objects.create(name="Zero Request Label", hexcolor="#FF0000")

    response = client.get(reverse("exports:fundingrequests_csv_create"))
    content = response.content.decode()

    assert '<search-select-multi id="labels"' in content
    assert f'value="{label.id}"' in content
    assert ">Zero Request Label</option>" in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_page_get__prefills_title_and_separator_from_the_url(
    client: Client,
) -> None:
    response = client.get(_create_url("title=Draft&decimal_separator=,"))
    content = response.content.decode()

    assert 'value="Draft"' in content
    assert '<option value="," selected>' in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_page_get__one_sided_period__withholds_the_preview_count(
    client: Client,
) -> None:
    response = client.get(f"{reverse('exports:fundingrequests_csv_create')}?start_date=2024-01-01")

    assert response.status_code == 200
    assert response.context is not None
    assert response.context["preview_state"] == "period"
    assert response.context["preview_count"] is None


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_page_get__countable_filters__shows_the_exportable_count(
    client: Client,
) -> None:
    fundingrequest = modelfactory.fundingrequest(title="Preview Count Publication")
    fundingrequest.request_date = date(2024, 3, 5)
    fundingrequest.save()

    response = client.get(
        f"{reverse('exports:fundingrequests_csv_create')}?start_date=2024-01-01&end_date=2024-12-31"
    )

    assert response.context is not None
    assert response.context["preview_state"] == "count"
    assert response.context["preview_count"] == 1
    assert len(response.context["preview_rows"]) == 1
    content = response.content.decode()
    assert fundingrequest.request_id in content
    assert fundingrequest.publication.title in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_page_get__more_than_ten_matches__caps_preview_rows(
    client: Client,
) -> None:
    for index in range(11):
        fundingrequest = modelfactory.fundingrequest(title=f"Preview Cap Publication {index}")
        fundingrequest.request_date = date(2024, 3, 5)
        fundingrequest.save()

    response = client.get(
        f"{reverse('exports:fundingrequests_csv_create')}?start_date=2024-01-01&end_date=2024-12-31"
    )

    assert response.context is not None
    assert response.context["preview_count"] == 11
    assert len(response.context["preview_rows"]) == 10
    content = response.content.decode()
    assert "<table" in content
    assert "Showing the first 10 requests." in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_region__filter_change__swaps_sidebar_chips_and_preview_count(
    client: Client,
) -> None:
    fundingrequest = modelfactory.fundingrequest(title="Region Swap Publication")
    fundingrequest.request_date = date(2024, 3, 5)
    fundingrequest.save()

    response = client.get(
        reverse("exports:fundingrequests_csv_create_region"),
        {"search_term": "Region", "start_date": "2024-01-01", "end_date": "2024-12-31"},
        headers={"HX-Request": "true"},
    )
    content = response.content.decode()

    assert response.status_code == 200
    assert 'hx-swap-oob="innerHTML:#filter-sidebar-form"' in content
    assert "Matching Requests" in content
    assert "<strong>1</strong>" in content
    assert "<table" in content
    assert response.context is not None
    assert response.context["preview_state"] == "count"
    assert response.context["preview_count"] == 1
    assert len(response.context["preview_rows"]) == 1
    assert fundingrequest.request_id in content
    assert fundingrequest.publication.title in content
    assert response.context["filter_count"] == 2  # search term + period start/end chips
    assert response["HX-Push-Url"] == reverse("exports:fundingrequests_csv_create") + (
        "?end_date=2024-12-31&search_term=Region&start_date=2024-01-01"
    )


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_region__pushed_url_drops_display_state(client: Client) -> None:
    response = client.get(
        reverse("exports:fundingrequests_csv_create_region"),
        {
            "search_term": "apc",
            "sort_by": "date_asc",
            "page": "2",
            "per_page": "50",
            "compare": "1",
            "journal_q": "nature",
        },
        headers={"HX-Request": "true"},
    )

    assert response["HX-Push-Url"] == (
        f"{reverse('exports:fundingrequests_csv_create')}?search_term=apc"
    )


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_region__without_period__badge_counts_chips_while_preview_stays_empty(
    client: Client,
) -> None:
    """The chip badge counts live filters. The preview count is exportable-only."""
    response = client.get(
        reverse("exports:fundingrequests_csv_create_region"),
        {"search_term": "apc"},
        headers={"HX-Request": "true"},
    )

    assert response.context is not None
    assert response.context["filter_count"] == 0
    assert response.context["preview_state"] == "period"
    assert response.context["preview_count"] is None


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(
    "stored_filters",
    [
        {
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
            "processing_status": ["approved"],
            "search_term": "apc",
        },
        {
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "processing_status": ["approved"],
            "search_term": "apc",
        },
    ],
    ids=["legacy-row", "form-vocabulary-row"],
)
def test__detail_page__renders_stored_filters_as_rows(
    client: Client, stored_filters: dict[str, object]
) -> None:
    export = FundingRequestCSVExport.objects.create(
        name="Row Filter Export",
        filters=stored_filters,
        record_count=0,
        csv_content="request_id;publication_title;doi;contract_name;invoice_number;position_amount\n",
    )

    response = client.get(reverse("exports:fundingrequests_csv_detail", args=[export.id]))
    content = response.content.decode()

    assert '<div class="active-filters"' not in content
    assert "<strong>Start Date:</strong> 2024-01-01" in content
    assert "<strong>End Date:</strong> 2024-12-31" in content
    assert "<strong>Processing Status:</strong> approved" in content
    assert "<strong>Search term:</strong> apc" in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__detail_page__resolves_filter_values_to_display_names(client: Client) -> None:
    label = Label.objects.create(name="Detail Label", hexcolor="#123456")
    contract = modelfactory.contract()
    contract.name = "Detail Contract"
    contract.save()
    budget = modelfactory.budget(name="Detail Budget")
    export = FundingRequestCSVExport.objects.create(
        name="Named Filter Export",
        filters={
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "labels": [str(label.pk)],
            "contract_name": str(contract.pk),
            "funding_source": [str(budget.pk)],
        },
        record_count=0,
        csv_content="request_id;publication_title;doi;contract_name;invoice_number;position_amount\n",
    )

    response = client.get(reverse("exports:fundingrequests_csv_detail", args=[export.id]))
    content = response.content.decode()

    assert "<strong>Labels:</strong> Detail Label" in content
    assert "<strong>Contract:</strong> Detail Contract" in content
    assert "<strong>Funding source:</strong> Detail Budget" in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__detail_page__does_not_render_active_filter_chips(client: Client) -> None:
    export = FundingRequestCSVExport.objects.create(
        name="No Chip Export",
        filters={"start_date": "2024-01-01", "end_date": "2024-12-31"},
        record_count=0,
        csv_content="request_id;publication_title;doi;contract_name;invoice_number;position_amount\n",
    )

    response = client.get(reverse("exports:fundingrequests_csv_detail", args=[export.id]))
    content = response.content.decode()

    assert "active-filter-remove" not in content
    assert "<strong>Start Date:</strong> 2024-01-01" in content
