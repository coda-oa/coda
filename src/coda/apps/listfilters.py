"""Shared view-side mechanics for list pages with an HTMX filter sidebar.

A list page opts in by:
- rendering the shared ``partials/filter_layout.html`` template structure,
- exposing a region view subclassing :class:`ListRegionMixin`,
- summarizing active filters with :class:`ChipBuilder`, whose badge count is the
  number of chips it collected; a filter that rejects its value records a
  :class:`FilterError` — one message plus the control ids it invalidates.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, ClassVar, Literal, cast

from django import forms
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponse, QueryDict
from django.urls import reverse
from django.views.generic import TemplateView
from django_htmx.http import push_url

from coda.apps.htmx_components.request import HtmxHttpRequest
from coda.apps.widgets import DateRangeWidget
from coda.domain.date import DateRange, InvalidDateError, InvalidDateRangeError

_DEFAULT_PUBLICATION_TYPE = "all"


_DATE_START_KEY = "start_date"
_DATE_END_KEY = "end_date"


class ListSortOrder(StrEnum):
    date_desc = "date_desc"
    date_asc = "date_asc"
    alphabetical = "alphabetical"

    @staticmethod
    def choices() -> tuple[tuple[str, str], ...]:
        return (
            (ListSortOrder.date_desc.value, "Date descending"),
            (ListSortOrder.date_asc.value, "Date ascending"),
            (ListSortOrder.alphabetical.value, "Alphabet"),
        )

    @staticmethod
    def parse_or_default(value: Any) -> "ListSortOrder":
        try:
            return ListSortOrder(value)
        except ValueError:
            return ListSortOrder.date_desc


class ListRegionMixin(TemplateView):
    """Marks a list-region (fragment) view: pushes the canonical list URL on htmx requests."""

    list_url_name: ClassVar[str]

    def render_to_response(self, context: dict[str, Any], **response_kwargs: Any) -> HttpResponse:
        response = super().render_to_response(context, **response_kwargs)
        request: HtmxHttpRequest = self.request  # type: ignore[assignment]
        if request.htmx:
            return push_url(response, self._push_url())
        return response

    def _push_url(self) -> str:
        return reverse(self.list_url_name, query=self.request.GET or None)


def valid_fields(form: forms.Form) -> dict[str, Any]:
    """The bound form's cleaned fields, minus any the form rejected.

    Cleaning runs per field, so valid fields land in ``cleaned_data`` even when
    others fail; callers drop just the rejected field's effect instead of failing
    the whole request.
    """
    form.is_valid()
    return {name: value for name, value in form.cleaned_data.items() if name not in form.errors}


def named_model_choices(items: Iterable[Any]) -> list[tuple[Any, str]]:
    """Return a blank option followed by choices from named model instances."""
    return [("", "-------"), *((item.pk, item.name) for item in items)]


class DateRangeField(forms.MultiValueField):
    """One date-range value backed by the sidebar's two existing GET params."""

    def __init__(
        self,
        *,
        input_names: tuple[str, str],
        input_ids: tuple[str, str],
        error_id: str = "date-range-error",
        input_attrs: tuple[Mapping[str, str], Mapping[str, str]] = ({}, {}),
    ) -> None:
        super().__init__(
            (forms.CharField(required=False), forms.CharField(required=False)),
            widget=DateRangeWidget(
                input_names=input_names,
                input_ids=input_ids,
                error_id=error_id,
                input_attrs=input_attrs,
            ),
            required=False,
            require_all_fields=False,
        )

    def compress(self, data_list: list[str]) -> DateRange | None:
        if not data_list:
            return None
        start, end = data_list
        try:
            return DateRange.from_iso(start=start or None, end=end or None)
        except (InvalidDateError, InvalidDateRangeError) as error:
            cast(DateRangeWidget, self.widget).mark_invalid()
            raise ValidationError(str(error)) from error


@dataclass(frozen=True)
class ActiveFilter:
    text: str
    remove_url: str
    remove_fragment_url: str
    kind: Literal["neutral", "label", "date"]
    label_color: str | None


@dataclass(frozen=True)
class FilterError:
    """A filter value the sidebar rejected: the message, and the controls it invalidates."""

    message: str
    source_ids: tuple[str, ...]


@dataclass(frozen=True)
class FilterSummary:
    """The sidebar's active-filter summary: removable chips, the badge count, rejections.

    ``errors`` is a list, not a single message, because any filter can reject a
    value; each entry names the control ids it invalidates, so a template can mark
    the right input invalid without a second vocabulary. ``date_range`` is the
    only producer today.
    """

    chips: list[ActiveFilter]
    count: int
    errors: list[FilterError]


class ChipBuilder:
    """Collect one removable chip for each active sidebar filter, in sidebar order.

    The badge count is the number of chips collected. It cannot drift from the
    chip row because a filter that renders no chip is not counted. A filter that
    rejects its value records a :class:`FilterError` with :meth:`error` and no
    chip. :meth:`date_range` is the only method that does this today. Call it
    even when neither date is filled.

    ``params`` is the filter state, not ``request``. The same builder serves a
    page URL and a stored row. The CSV export detail page uses it for stored
    filters. The remove links therefore use ``params``, not the live request.
    """

    def __init__(self, params: QueryDict, *, list_url_name: str, region_url_name: str) -> None:
        self._params = params
        self._list_url_name = list_url_name
        self._region_url_name = region_url_name
        self._chips: list[ActiveFilter] = []
        self._errors: list[FilterError] = []
        self._errored_ids: set[str] = set()

    def add(
        self,
        key: str,
        value: str | None,
        text: str,
        *,
        kind: Literal["neutral", "label", "date"] = "neutral",
        label_color: str | None = None,
    ) -> None:
        """Add one chip. ``value=None`` drops the whole key for checkbox filters."""
        self._chips.append(
            ActiveFilter(
                text=text,
                remove_url=remove_value_url(
                    self._params, self._list_url_name, key=key, value=value
                ),
                remove_fragment_url=remove_value_url(
                    self._params, self._region_url_name, key=key, value=value
                ),
                kind=kind,
                label_color=label_color,
            )
        )

    def single(
        self,
        key: str,
        *,
        prefix: str = "",
        labels: Mapping[str, str] | None = None,
    ) -> None:
        """Add a chip for a single-valued parameter.

        Show ``prefix`` plus the looked-up name. Use the raw value as fallback.
        """
        value = self._params.get(key)
        if value:
            self.add(key, value, prefix + (labels or {}).get(value, value))

    def multi(self, key: str, *, labels: Mapping[str, str] | None = None) -> None:
        """Add one chip for each value of a multi-valued parameter.

        An empty value is not a filter.
        """
        for value in self._params.getlist(key):
            if value:
                self.add(key, value, (labels or {}).get(value, value))

    def switch(self, key: str, text: str) -> None:
        """Add a chip for a checkbox filter. Removal drops the key."""
        if self._params.get(key):
            self.add(key, None, text)

    def error(self, message: str | None, *source_ids: str) -> None:
        """Record a rejected filter value and the controls it invalidates.

        Ignore ``None`` and empty messages. Callers can pass a form error
        directly. The first writer wins per control. A later filter cannot
        overwrite a message the user already needs.
        """
        if not message or self._errored_ids.intersection(source_ids):
            return
        self._errored_ids.update(source_ids)
        self._errors.append(FilterError(message=message, source_ids=tuple(source_ids)))

    def date_range(
        self,
        *,
        start_key: str,
        end_key: str,
        start_source_id: str,
        end_source_id: str,
        date_range: DateRange | None,
        error: str | None,
    ) -> None:
        """Build chips from the validated range. Record its rejection."""
        self.error(error, start_source_id, end_source_id)
        if date_range is None:
            return

        for key, prefix in ((start_key, "From "), (end_key, "To ")):
            value = self._params.get(key)
            if value:
                self.add(key, value, f"{prefix}{value}", kind="date")

    def summary(self) -> FilterSummary:
        return FilterSummary(chips=self._chips, count=len(self._chips), errors=self._errors)


def build_url(url_name: str, params: QueryDict) -> str:
    return reverse(url_name, query=params or None)


def params_without(params: QueryDict, *keys: str) -> QueryDict:
    """Return a copy of ``params`` without the given keys.

    Pagination ``page`` is never a filter. Every filter URL derived from the
    request starts here.
    """
    copy = params.copy()
    for key in keys:
        copy.pop(key, None)
    return copy


def filter_carry_url(request: HttpRequest, url_name: str, *, strip: Iterable[str]) -> str:
    """Build ``url_name`` carrying the request's current filter params.

    A page with the shared filter sidebar links onward with its active
    filters. ``strip`` names the keys that page owns and must not forward:
    pagination and its own display state. Each caller declares its set.
    """
    return build_url(url_name, params_without(request.GET, *strip))


def remove_value_url(params: QueryDict, url_name: str, *, key: str, value: str | None) -> str:
    """Return a URL without one value of ``key``.

    Keep the other parameters and drop ``page``. ``value=None`` removes the
    whole key for single-value fields. For a multi-value key, remove one
    occurrence and keep order. Omit an emptied key.
    """
    remaining_params = params_without(params, "page")
    if value is None:
        remaining_params.pop(key, None)
        return build_url(url_name, remaining_params)

    remaining = list(remaining_params.getlist(key))
    if value in remaining:
        remaining.remove(value)

    if remaining:
        remaining_params.setlist(key, remaining)
    else:
        remaining_params.pop(key, None)

    return build_url(url_name, remaining_params)
