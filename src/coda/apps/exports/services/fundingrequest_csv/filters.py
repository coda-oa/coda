"""Filter vocabulary for CSV export URLs and stored rows.

``FundingRequestListFilterForm`` is the single filter schema.
This module declares the parameter names once. These consumers read them:
the create page's pushed URL, the stored ``filters`` JSON, and the detail chips.

- ``FILTER_PARAMS`` holds the sidebar filters. Its two subsets record cardinality.
- ``URL_FILTER_PARAMS`` holds the create URL parameters: filters plus ``title``
  and ``decimal_separator``.
- ``normalize_stored_filters`` maps a stored row to the form vocabulary.
- ``persisted_filter_params`` maps URL state to a stored row.

Stored rows have two shapes:

- Legacy rows come from the old export form and ``ExportFiltersDto``. They
  carry ``period_start``/``period_end``, a scalar ``funding_source``, and
  comma-joined multi values.
- New rows come from the shared funding-request sidebar. They carry
  ``start_date``/``end_date``. Multi values are lists. Single values are scalars.

``normalize_stored_filters`` maps either shape to a ``QueryDict`` for
``FundingRequestListFilterForm``. It converts every value to a string because
the chip builders call string methods.

Sunset note: this module is a compatibility waypoint.
A future migration should run its conversion core on ``FundingRequestCSVExport``
rows. After that migration, delete this shim, its dual-vocabulary tests, and the
CSV dependency on ``ExportFiltersDto``.
The period key is the discriminator. It is load-bearing.
``ExportFiltersDto`` ignores unknown keys (``extra="ignore"``).
If a new mixed row reached the DTO, it would silently drop new-only facets:
``institution``, ``publisher``, ``subject_area``, and
``invalid_contract_years``.
"""

from typing import Any
from urllib.parse import urlencode

from django.http import QueryDict

from coda.contexts.exports.dto.filters import ExportFiltersDto

#: The sidebar's single-valued filter params, read with ``QueryDict.get``.
SINGLE_VALUE_FILTER_PARAMS: frozenset[str] = frozenset(
    {
        "start_date",
        "end_date",
        "search_term",
        "contract_name",
        "contract_year",
        "publication_type",
        "invalid_contract_years",
    }
)

#: The sidebar's multi-valued filter params, read with ``QueryDict.getlist``.
MULTI_VALUE_FILTER_PARAMS: frozenset[str] = frozenset(
    {
        "processing_status",
        "payment_status",
        "payment_methods",
        "open_access_type",
        "publication_states",
        "subject_area",
        "publication_type_concept",
        "license",
        "institution",
        "journal",
        "publisher",
        "funder",
        "cost_type",
        "funding_source",
        "labels",
        "exclude_labels",
    }
)

#: The persisted filter vocabulary: every sidebar filter, nothing else.
FILTER_PARAMS: frozenset[str] = SINGLE_VALUE_FILTER_PARAMS | MULTI_VALUE_FILTER_PARAMS

#: URL parameters for the create page: the filters plus the two export
#: parameters. Storage never reads these two from the URL. ``title`` goes to
#: the ``name`` column. ``decimal_separator`` comes from the POST body. A stale
#: URL copy cannot win over the posted value.
URL_FILTER_PARAMS: frozenset[str] = FILTER_PARAMS | {"title", "decimal_separator"}

_LEGACY_PERIOD_KEYS = ("period_start", "period_end")
_PERIOD_KEY_MAP = {"period_start": "start_date", "period_end": "end_date"}


def persisted_filter_params(
    source: QueryDict, *, decimal_separator: str | None
) -> dict[str, str | list[str]]:
    """Build the stored ``filters`` dict from URL state.

    The whitelist is the rule. Keys outside ``FILTER_PARAMS`` never reach
    storage: ``page``, ``sort_by``, statistics display state, remote-search
    ``*_q`` helper inputs, and ``title``. Values are copied raw. An invalid value
    stays in storage so its chip remains removable. Values are stripped. A value
    that is empty after stripping is not a filter. Multi values become lists.
    Single values become scalars. ``decimal_separator`` is the POST value and is
    omitted while unset. Regeneration then uses the default separator.
    """
    persisted: dict[str, str | list[str]] = {}
    for key in MULTI_VALUE_FILTER_PARAMS:
        values = [value.strip() for value in source.getlist(key)]
        if kept := [value for value in values if value]:
            persisted[key] = kept
    for key in SINGLE_VALUE_FILTER_PARAMS:
        if value := (source.get(key) or "").strip():
            persisted[key] = value
    if decimal_separator:
        persisted["decimal_separator"] = decimal_separator
    return persisted


def normalize_stored_filters(filters: dict[str, Any]) -> QueryDict:
    """Map a persisted ``filters`` dict onto the sidebar's GET vocabulary."""
    if any(key in filters for key in _LEGACY_PERIOD_KEYS):
        return _normalize_legacy_filters(filters)
    return _normalize_mixed_filters(filters)


def _normalize_legacy_filters(filters: dict[str, Any]) -> QueryDict:
    # Use model_dump, not to_params. to_params needs a params-to-form reverse
    # mapping and adds the default separator. Do not use exclude_defaults:
    # this is a frozen decoder, not a write schema.
    dumped = ExportFiltersDto.model_validate(filters).model_dump(mode="json")
    values: dict[str, list[str]] = {}
    for key, value in dumped.items():
        if value is None:
            continue
        key = _PERIOD_KEY_MAP.get(key, key)
        if key == "funding_source":
            value = [value]
        values[key] = _stringify_values(value)
    return _query_dict(values)


def _normalize_mixed_filters(filters: dict[str, Any]) -> QueryDict:
    values: dict[str, list[str]] = {}
    for key, value in filters.items():
        if value is None:
            continue
        values[key] = _stringify_values(value if isinstance(value, list) else [value])
    return _query_dict(values)


def _stringify_values(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def _query_dict(values: dict[str, list[str]]) -> QueryDict:
    return QueryDict(urlencode(values, doseq=True))
