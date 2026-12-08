from datetime import date

import pytest

from coda.apps.exports.services.fundingrequest_csv import filters as csv_filters
from coda.apps.exports.services.fundingrequest_csv.export_service import (
    export_fundingrequests_to_csv,
)
from coda.apps.exports.services.fundingrequest_csv.filters import normalize_stored_filters
from coda.apps.exports.views.fundingrequest_csv_views import _generate_csv_from_filters
from coda.apps.invoices import funding_source_repository
from coda.contexts.exports.dto.filters import ExportFiltersDto
from coda.contexts.finance.services import invoice_service
from coda.domain.finance.funding_sources import Budget
from coda.domain.finance.invoice import CreditorId
from coda.domain.money import Currency
from coda.domain.publication.publication import PublicationId
from tests import domainfactory, modelfactory


def test__normalize_stored_filters__legacy_row__maps_to_form_vocabulary() -> None:
    normalized = normalize_stored_filters(
        {
            "period_start": "2024-01-01",
            "period_end": "2024-12-31",
            "processing_status": ["approved"],
            "payment_status": "paid,unpaid",
            "labels": [1, 2],
            "exclude_labels": "3,4",
            "entity_type": "article",
            "contract_name": 7,
            "funding_source": 11,
            "search_term": "term,with,commas",
            "decimal_separator": ",",
        }
    )

    assert normalized["start_date"] == "2024-01-01"
    assert normalized["end_date"] == "2024-12-31"
    assert "period_start" not in normalized
    assert "period_end" not in normalized
    assert normalized.getlist("processing_status") == ["approved"]
    assert normalized.getlist("payment_status") == ["paid", "unpaid"]
    assert normalized.getlist("labels") == ["1", "2"]
    assert normalized.getlist("exclude_labels") == ["3", "4"]
    assert normalized["publication_type"] == "article"
    assert normalized["contract_name"] == "7"
    assert normalized.getlist("funding_source") == ["11"]
    assert normalized["search_term"] == "term,with,commas"
    assert normalized["decimal_separator"] == ","
    assert all(isinstance(value, str) for value in normalized.values())


def test__normalize_stored_filters__legacy_row_without_separator__does_not_stamp_default() -> None:
    normalized = normalize_stored_filters(
        {"period_start": "2024-01-01", "period_end": "2024-12-31"}
    )

    assert "decimal_separator" not in normalized


@pytest.mark.parametrize(
    "filters",
    [
        {
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "search_term": "mixed row",
            "institution": ["1", "2"],
            "publisher": ["3"],
            "subject_area": ["00000000-0000-0000-0000-000000000001"],
            "invalid_contract_years": "on",
            "decimal_separator": ",",
        },
        {
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "search_term": "mixed row",
            "institution": [1, 2],
            "publisher": [3],
            "subject_area": ["00000000-0000-0000-0000-000000000001"],
            "invalid_contract_years": "on",
            "decimal_separator": ",",
        },
    ],
    ids=["string-list-values", "json-list-values"],
)
def test__normalize_stored_filters__mixed_row__preserves_new_only_facets(
    filters: dict[str, object],
) -> None:
    normalized = normalize_stored_filters(filters)

    assert normalized["start_date"] == "2024-01-01"
    assert normalized["end_date"] == "2024-12-31"
    assert normalized["search_term"] == "mixed row"
    assert normalized.getlist("institution") == ["1", "2"]
    assert normalized.getlist("publisher") == ["3"]
    assert normalized.getlist("subject_area") == ["00000000-0000-0000-0000-000000000001"]
    assert normalized["invalid_contract_years"] == "on"
    assert normalized["decimal_separator"] == ","


def test__normalize_stored_filters__mixed_row__never_routes_through_legacy_dto(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ExplodingDto:
        @classmethod
        def model_validate(cls, value: object) -> None:
            raise AssertionError("mixed-vocabulary rows must not reach ExportFiltersDto")

    monkeypatch.setattr(csv_filters, "ExportFiltersDto", ExplodingDto)

    normalized = normalize_stored_filters(
        {
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "institution": [1],
        }
    )

    assert normalized.getlist("institution") == ["1"]


def test__normalize_stored_filters__empty_row__returns_empty_query() -> None:
    normalized = normalize_stored_filters({})

    assert not normalized
    assert dict(normalized) == {}


def test__normalize_stored_filters__mixed_row__drops_none_values() -> None:
    normalized = normalize_stored_filters({"start_date": "2024-01-01", "search_term": None})

    assert "search_term" not in normalized


@pytest.mark.django_db
@pytest.mark.parametrize(
    "legacy_filters",
    [
        {
            "period_start": "2026-01-01",
            "period_end": "2026-12-31",
            "funding_source": "FUNDING_SOURCE",
            "decimal_separator": ",",
        },
        {
            "period_start": "2026-01-01",
            "period_end": "2026-12-31",
            "funding_source": "FUNDING_SOURCE",
        },
    ],
    ids=["with-separator", "without-separator"],
)
def test__legacy_filters__regenerated_csv__is_byte_identical_to_dto_path(
    legacy_filters: dict[str, object],
) -> None:
    funding_request = modelfactory.fundingrequest(title="Legacy Regen Publication")
    funding_request.request_date = date(2026, 5, 1)
    funding_request.save()

    funding_source = Budget.new("Legacy Filter Budget")
    funding_source.id = funding_source_repository.create(funding_source)
    position = domainfactory.publication_position(
        PublicationId(funding_request.publication.id), currency=Currency.EUR
    )
    position.assign_funding(funding_source, position.cost.amount)
    invoice = domainfactory.invoice(
        creditor=CreditorId(modelfactory.creditor().pk), positions=[position]
    )
    invoice_service.save(invoice)

    stored = {
        **legacy_filters,
        "funding_source": funding_source.id,
    }

    dto = ExportFiltersDto.model_validate(stored)
    expected = export_fundingrequests_to_csv(
        dto.to_params(), decimal_separator=dto.decimal_separator
    )
    actual = _generate_csv_from_filters(stored)

    assert actual.content == expected.content
    assert actual.row_count == expected.row_count
