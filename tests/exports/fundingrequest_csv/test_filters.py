from datetime import date
from typing import Any
from urllib.parse import urlencode

import pytest
from django.http import QueryDict

from coda.apps.exports.services.fundingrequest_csv import filters as csv_filters
from coda.apps.exports.services.fundingrequest_csv.export_service import (
    export_fundingrequests_to_csv,
)
from coda.apps.exports.services.fundingrequest_csv.filters import (
    normalize_stored_filters,
    persisted_filter_params,
)
from coda.apps.exports.views.fundingrequest_csv_views import _generate_csv_from_filters
from coda.apps.fundingrequests.forms import FundingRequestListFilterForm
from coda.apps.fundingrequests.models import Label
from coda.apps.invoices import funding_source_repository
from coda.apps.widgets import DateRangeWidget
from coda.contexts.exports.dto.filters import ExportFiltersDto
from coda.contexts.finance.services import invoice_service
from coda.domain.finance.funding_sources import Budget
from coda.domain.finance.invoice import CreditorId
from coda.domain.fundingrequest.review import ReviewResult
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


def _query_dict(values: dict[str, str | list[str]]) -> QueryDict:
    return QueryDict(urlencode(values, doseq=True))


def test__persisted_filter_params__mixed_url__stores_scalars_and_lists() -> None:
    persisted = persisted_filter_params(
        _query_dict(
            {
                "start_date": "2024-01-01",
                "end_date": "2024-12-31",
                "search_term": "apc",
                "contract_name": "7",
                "contract_year": "2024",
                "publication_type": "article",
                "invalid_contract_years": "on",
                "labels": ["1", "2"],
                "exclude_labels": ["3"],
                "processing_status": ["approved"],
                "payment_status": ["paid", "unpaid"],
                "payment_methods": ["direct"],
                "open_access_type": ["Gold"],
                "publication_states": ["Published"],
                "subject_area": ["00000000-0000-0000-0000-000000000001"],
                "license": ["CC-BY-4.0"],
                "institution": ["4", "5"],
                "funding_source": ["11"],
            }
        ),
        decimal_separator=None,
    )

    for key in csv_filters.SINGLE_VALUE_FILTER_PARAMS:
        assert isinstance(persisted[key], str), key
    for key in csv_filters.MULTI_VALUE_FILTER_PARAMS & set(persisted):
        assert isinstance(persisted[key], list), key
    assert persisted["search_term"] == "apc"
    assert persisted["labels"] == ["1", "2"]
    assert persisted["institution"] == ["4", "5"]


def test__persisted_filter_params__decimal_separator_from_post__is_a_scalar() -> None:
    persisted = persisted_filter_params(QueryDict("search_term=apc"), decimal_separator=",")

    assert persisted["decimal_separator"] == ","
    assert persisted["search_term"] == "apc"


def test__persisted_filter_params__url_copy_of_export_params__is_never_stored() -> None:
    # The URL carries title and decimal_separator for prefill. Storage keeps
    # only the POST separator. The title belongs to the name column.
    persisted = persisted_filter_params(
        QueryDict("title=Stale&decimal_separator=.&start_date=2024-01-01"),
        decimal_separator=None,
    )

    assert "title" not in persisted
    assert "decimal_separator" not in persisted
    assert persisted["start_date"] == "2024-01-01"


def test__persisted_filter_params__display_and_helper_keys__are_dropped() -> None:
    persisted = persisted_filter_params(
        _query_dict(
            {
                "start_date": "2024-01-01",
                "page": "3",
                "sort_by": "date_asc",
                "per_page": "50",
                "compare": "1",
                "compare_start_date": "2023-01-01",
                "compare_end_date": "2023-12-31",
                "tab": "publication",
                "resolution": "monthly",
                "journal_q": "nature",
                "publisher_q": "elsevier",
            }
        ),
        decimal_separator=None,
    )

    assert set(persisted) == {"start_date"}


def test__persisted_filter_params__empty_values__are_omitted() -> None:
    persisted = persisted_filter_params(
        _query_dict(
            {
                "search_term": "   ",
                "labels": ["", "2"],
                "contract_year": "",
                "publication_type": "",
            }
        ),
        decimal_separator=None,
    )

    assert persisted == {"labels": ["2"]}


def test__persisted_filter_params__rejected_values__are_preserved_for_their_chips() -> None:
    persisted = persisted_filter_params(
        _query_dict({"processing_status": ["bogus"], "contract_year": ["not-a-year"]}),
        decimal_separator=None,
    )

    assert persisted["processing_status"] == ["bogus"]
    assert persisted["contract_year"] == "not-a-year"


def test__persisted_filter_params__output__normalizes_back_onto_the_same_vocabulary() -> None:
    source = _query_dict(
        {"start_date": "2024-01-01", "end_date": "2024-12-31", "labels": ["1"], "journal": ["9"]}
    )

    normalized = normalize_stored_filters(persisted_filter_params(source, decimal_separator=","))

    assert normalized["start_date"] == "2024-01-01"
    assert normalized.getlist("labels") == ["1"]
    assert normalized.getlist("journal") == ["9"]
    assert normalized["decimal_separator"] == ","


@pytest.mark.django_db
def test__persisted_filter_params__round_trips_through_the_filter_form() -> None:
    label = Label.objects.create(name="Round Trip Label", hexcolor="#123456")
    contract = modelfactory.contract()
    source = _query_dict(
        {
            "start_date": "2024-01-01",
            "end_date": "2024-12-31",
            "search_term": "apc",
            "labels": [str(label.pk)],
            "processing_status": ["approved"],
            "contract_name": [str(contract.pk)],
            "contract_year": ["2024"],
        }
    )

    normalized = normalize_stored_filters(persisted_filter_params(source, decimal_separator=","))
    form = FundingRequestListFilterForm(
        normalized,
        labels=[label],
        contracts=[contract],
    )

    assert form.is_valid(), form.errors
    cleaned = form.cleaned_data
    assert cleaned["date_range"].start == date(2024, 1, 1)
    assert cleaned["date_range"].end == date(2024, 12, 31)
    assert cleaned["search_term"] == "apc"
    assert [str(item) for item in cleaned["labels"]] == [str(label.pk)]
    assert cleaned["processing_status"] == [ReviewResult.Approved]
    assert cleaned["contract_name"] == contract.pk
    assert cleaned["contract_year"] == 2024


#: Display and URL state that is not a filter. Neither the storage whitelist
#: nor the pushed URL may carry these keys.
_NON_FILTER_PARAMS: frozenset[str] = frozenset(
    {
        "sort_by",
        "compare_range",
        "compare_start_date",
        "compare_end_date",
        "compare",
        "page",
        "per_page",
        "tab",
        "resolution",
    }
)


def test__filter_form_fields__every_filter_is_declared_once() -> None:
    """Check that each form field appears once in the vocabulary.

    Without this guard, a field missing from the storage whitelist or the pushed
    URL is dropped silently. The export then runs unfiltered, and the stored row
    lacks the criterion the user selected.
    """
    declared = {
        parameter
        for field_name, field in FundingRequestListFilterForm.base_fields.items()
        for parameter in _url_parameters(field_name, field)
    } - _NON_FILTER_PARAMS

    assert declared == csv_filters.FILTER_PARAMS


@pytest.mark.parametrize(
    ("field_name", "expected_multi"),
    [("start_date", False), ("labels", True), ("journal", True), ("contract_year", False)],
)
def test__filter_vocabulary__cardinality_matches_the_form_field(
    field_name: str, expected_multi: bool
) -> None:
    multi = field_name in csv_filters.MULTI_VALUE_FILTER_PARAMS

    assert multi is expected_multi
    assert (field_name in csv_filters.SINGLE_VALUE_FILTER_PARAMS) is not multi


def _url_parameters(field_name: str, field: Any) -> list[str]:
    """The GET parameter names one form field owns (a MultiValueField names its
    widget's inputs, not the field)."""
    widget = field.widget
    if isinstance(widget, DateRangeWidget):
        return list(widget.input_names)
    return [field_name]
