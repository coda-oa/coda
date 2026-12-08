"""Read-time mapping of persisted export filter rows onto the sidebar vocabulary.

Stored rows come in two shapes:

- legacy rows, written by the old export form / ``ExportFiltersDto``: they carry
  ``period_start``/``period_end`` and may store a scalar ``funding_source`` plus
  comma-joined multi values;
- new rows, written by the shared funding-request filter sidebar: they carry
  ``start_date``/``end_date`` and store multi values as lists, singles as scalars.

``normalize_stored_filters`` turns either shape into the ``QueryDict`` the
``FundingRequestListFilterForm`` binds directly, stringifying every value because
downstream chip builders call ``str`` methods on them.

Sunset note: this is a compatibility waypoint, not a fixture. Its conversion core
is the body a future data migration should run over ``FundingRequestCSVExport``
rows; once that migration lands, this shim, its dual-vocabulary tests and the
CSV-to-``ExportFiltersDto`` dependency are deleted. The period-key discriminator
is load-bearing: ``ExportFiltersDto`` ignores unknown keys (``extra="ignore"``),
so routing a new mixed row through it would silently drop new-only facets
(``institution``, ``publisher``, ``subject_area``, ``invalid_contract_years``).
"""

from typing import Any
from urllib.parse import urlencode

from django.http import QueryDict

from coda.contexts.exports.dto.filters import ExportFiltersDto

_LEGACY_PERIOD_KEYS = ("period_start", "period_end")
_PERIOD_KEY_MAP = {"period_start": "start_date", "period_end": "end_date"}


def normalize_stored_filters(filters: dict[str, Any]) -> QueryDict:
    """Map a persisted ``filters`` dict onto the sidebar's GET vocabulary."""
    if any(key in filters for key in _LEGACY_PERIOD_KEYS):
        return _normalize_legacy_filters(filters)
    return _normalize_mixed_filters(filters)


def _normalize_legacy_filters(filters: dict[str, Any]) -> QueryDict:
    # model_dump, not to_params: the latter forces a params-to-form reverse
    # mapping and stamps the English separator default. exclude_defaults would
    # also break because this is a frozen decoder, not a write schema.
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
