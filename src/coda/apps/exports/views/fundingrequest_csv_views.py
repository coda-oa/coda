import datetime
from collections.abc import Sequence
from io import StringIO
from typing import Any, ClassVar, cast

import polars as pl
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.transaction import non_atomic_requests
from django.http import HttpRequest, HttpResponse, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import DetailView, TemplateView, View
from django_htmx.http import HttpResponseClientRedirect

from coda.apps.breadcrumbs.decorators import breadcrumb
from coda.apps.contracts.models import Contract
from coda.apps.domainqueryset import DomainQuerySet
from coda.apps.exports.models import FundingRequestCSVExport
from coda.apps.exports.services.fundingrequest_csv.create_form import (
    FundingRequestCSVExportCreateForm,
)
from coda.apps.exports.services.fundingrequest_csv.export_service import (
    CsvExportResult,
    export_fundingrequests_to_csv,
)
from coda.apps.exports.services.fundingrequest_csv.filters import (
    MULTI_VALUE_FILTER_PARAMS,
    URL_FILTER_PARAMS,
    normalize_stored_filters,
    persisted_filter_params,
)
from coda.apps.exports.views.responses import stored_artifact_response
from coda.apps.fundingrequests import fundingrequest_query as fq
from coda.apps.fundingrequests.filters import build_filter_summary
from coda.apps.fundingrequests.forms import FundingRequestListFilterForm
from coda.apps.fundingrequests.models import Label
from coda.apps.invoices.models import FundingSource
from coda.apps.listfilters import DateRangeField, ListRegionMixin, build_url, params_without
from coda.apps.preferences.models import GlobalPreferences
from coda.apps.row_cards import RowCard, row_property
from coda.apps.search import build_search_filter
from coda.apps.views import SimpleSearchEntityListView
from coda.domain.date import DateRange
from coda.domain.money import DecimalSeparator

FUNDINGREQUESTS_CSV_CREATE_URL = "exports:fundingrequests_csv_create"
FUNDINGREQUESTS_CSV_CREATE_REGION_URL = "exports:fundingrequests_csv_create_region"
CSV_ENCODING = "utf-8-sig"

#: The create page uses the shared filter rail. Only the export parameters
#: card is page-local.
CSV_CREATE_CONTEXT: dict[str, Any] = {
    "filter_sidebar_template": "fundingrequests/fundingrequest_filter_sidebar.html",
    "filter_list_region_template": "exports/partials/fundingrequest_csv_create_state.html",
    "filter_region_url_name": FUNDINGREQUESTS_CSV_CREATE_REGION_URL,
    "filter_list_id": "csv-create-region",
    "filter_toolbar_hide_sort": True,
    "filter_period_in_toolbar": True,
    # The period and export inputs are in separate forms. Include them in each
    # region request so the pushed URL keeps the period, title, and separator.
    # A filter change then does not reset them.
    "filter_hx_include_extra": ", #id_title, #id_decimal_separator, #csv-period-form",
    # The title is required for creation, but it can be empty while the user
    # filters. Do not let htmx validate it during a region request.
    "filter_hx_validate_off": True,
    "filter_toolbar_search_placeholder": (
        "Search requests by title, author, journal, publisher or ID"
    ),
    "filter_toolbar_search_aria_label": "Search funding requests",
    "filter_toolbar_helper_template": "fundingrequests/partials/search_helper.html",
    "filter_toolbar_search_describedby": "search-query-helper",
}


@breadcrumb("Funding Request CSV Export", parent_url_name="reporting:home")
class FundingRequestCSVExportListView(
    LoginRequiredMixin,
    SimpleSearchEntityListView[FundingRequestCSVExport, FundingRequestCSVExport],
):
    model = FundingRequestCSVExport
    context_object_name = "exports"
    paginate_by = 10
    ordering = ["-created_at"]  # noqa: RUF012
    entity_name = "Funding Request CSV Export"
    search_fields = ["name"]  # noqa: RUF012
    search_placeholder = "Search exports..."
    entity_create_url = FUNDINGREQUESTS_CSV_CREATE_URL
    use_generic_entity_filter = True

    def build_row(self, entity: FundingRequestCSVExport) -> RowCard:
        return RowCard(
            entity=entity,
            title=entity.name,
            url=reverse("exports:fundingrequests_csv_detail", kwargs={"pk": entity.pk}),
            actions_template="exports/partials/list_row.html#actions",
            properties=(
                row_property("Generated", entity.created_at),
                row_property(
                    "Period",
                    entity.period_text,
                ),
                row_property("Number of records", entity.record_count),
            ),
        )

    def get_entities(self, request: HttpRequest) -> Sequence[FundingRequestCSVExport]:
        search_term = request.GET.get("query", "").strip()
        queryset = FundingRequestCSVExport.objects.defer("csv_content")

        if search_term:
            queryset = queryset.filter(build_search_filter(search_term, *self.search_fields))

        order_by = self.ordering or self.search_fields
        return DomainQuerySet(queryset.order_by(*order_by), lambda x: x)


fundingrequest_csv_export_list_view = non_atomic_requests(FundingRequestCSVExportListView.as_view())


@breadcrumb(
    "CSV Export Details",
    parent_url_name="exports:fundingrequests_csv_list",
)
class FundingRequestCSVExportDetailView(LoginRequiredMixin, DetailView[FundingRequestCSVExport]):
    model = FundingRequestCSVExport
    template_name = "exports/fundingrequest_csv_detail.html"
    context_object_name = "export"

    _FILTER_ROW_LABELS: ClassVar[dict[str, str]] = {
        "start_date": "Start Date",
        "end_date": "End Date",
        "decimal_separator": "Money decimal separator (Excel)",
    }
    _PREVIEW_COLUMNS: ClassVar[tuple[str, ...]] = (
        "request_id",
        "publication_title",
        "doi",
        "contract_name",
        "invoice_number",
        "position_amount",
    )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        export = self.object
        filters = normalize_stored_filters(export.filters)
        context["applied_filters"] = self._applied_filter_rows(filters)
        # Both pages bind the same form, so filters transfer unchanged. Leave
        # the title out so a reused export gets a new name.
        context["reuse_url"] = build_url(
            FUNDINGREQUESTS_CSV_CREATE_URL, params_without(filters, "title")
        )

        if not export.csv_content:
            context["content_missing"] = True
            context["regen_url"] = reverse("exports:fundingrequests_csv_regen", args=[export.pk])
        else:
            preview_df = self._create_preview_dataframe(export.csv_content)
            context["content_missing"] = False
            context["preview_columns"] = preview_df.columns
            context["preview_rows"] = preview_df.rows()

        return context

    @staticmethod
    def _create_preview_dataframe(csv_content: str) -> pl.DataFrame:
        return (
            pl.read_csv(
                StringIO(csv_content),
                separator=";",
            )
            .select(FundingRequestCSVExportDetailView._PREVIEW_COLUMNS)
            .head(50)
        )

    def _filter_row_label(self, key: str) -> str:
        """Use the filter form's title when the form has one."""
        if key in self._FILTER_ROW_LABELS:
            return self._FILTER_ROW_LABELS[key]
        field = FundingRequestListFilterForm.base_fields.get(key)
        if field is not None and field.label:
            return str(field.label)
        return key.replace("_", " ").capitalize()

    def _applied_filter_rows(self, filters: QueryDict) -> list[tuple[str, str]]:
        """Return one titled key/value row for each stored filter."""
        label_names = {str(label.pk): label.name for label in Label.objects.all()}
        contract_names = {str(contract.pk): contract.name for contract in Contract.objects.all()}
        source_names = {str(source.pk): source.name for source in FundingSource.objects.all()}
        rows: list[tuple[str, str]] = []
        for key, values in filters.lists():
            if key in {"labels", "exclude_labels"}:
                values = [label_names.get(value, value) for value in values]
            elif key == "contract_name":
                values = [contract_names.get(value, value) for value in values]
            elif key == "funding_source":
                values = [source_names.get(value, value) for value in values]
            rows.append((self._filter_row_label(key), ", ".join(values)))
        return rows


fundingrequest_csv_detail_page = non_atomic_requests(FundingRequestCSVExportDetailView.as_view())


@breadcrumb(
    "Generate New CSV Export",
    parent_url_name="exports:fundingrequests_csv_list",
)
class FundingRequestCSVExportCreateView(LoginRequiredMixin, View):
    template_name = "exports/fundingrequest_csv_create.html"

    def get(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        return render(request, self.template_name, self._create_page_context())

    def post(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        create_form = FundingRequestCSVExportCreateForm(request.POST)
        create_form.is_valid()
        filter_form, rail_context = _create_filter_state(request.GET, strict_period=True)
        period_errors = filter_form.errors.get("date_range")
        if create_form.errors or period_errors:
            return render(
                request,
                self.template_name,
                self._create_page_context(create_form=create_form, rail_context=rail_context),
            )

        separator_value = create_form.cleaned_data["decimal_separator"]
        separator = DecimalSeparator(separator_value) if separator_value else None
        result = export_fundingrequests_to_csv(
            filter_form.search_params(), decimal_separator=separator
        )
        title = create_form.cleaned_data["title"]
        export = FundingRequestCSVExport.objects.create(
            name=title,
            filters=persisted_filter_params(request.GET, decimal_separator=separator_value),
            record_count=result.row_count,
            csv_content=result.content,
        )

        messages.success(request, f"CSV export '{title}' created successfully.")

        return redirect(
            "exports:fundingrequests_csv_detail",
            pk=export.pk,
        )

    def _create_page_context(
        self,
        *,
        create_form: FundingRequestCSVExportCreateForm | None = None,
        rail_context: dict[str, object] | None = None,
        strict_period: bool = False,
    ) -> dict[str, object]:
        """Build context for the full create page.

        The page contains the shared rail and the export panel. ``strict_period``
        applies to the POST re-render only. The GET form stays lenient, so a
        pristine landing shows no required error. A caller that already built the
        rail state passes it to avoid a second validation and preview query.
        """
        if rail_context is None:
            _, rail_context = _create_filter_state(self.request.GET, strict_period=strict_period)
        if create_form is None:
            create_form = FundingRequestCSVExportCreateForm(
                initial={
                    "title": self.request.GET.get("title", ""),
                    "decimal_separator": self.request.GET.get("decimal_separator")
                    or DecimalSeparator.German.value,
                }
            )
        return {
            **CSV_CREATE_CONTEXT,
            **rail_context,
            "create_form": create_form,
        }


fundingrequest_csv_export_create_view = FundingRequestCSVExportCreateView.as_view()


class FundingRequestCSVExportCreateRegionView(LoginRequiredMixin, ListRegionMixin, TemplateView):
    """Filter region for the create page.

    The region re-renders the sidebar widgets, the chips, the badge, and the
    preview count from the request URL. ``_push_url`` keeps only
    ``URL_FILTER_PARAMS``. Pagination, sort, statistics display state, and
    remote-search helper inputs never reach the address bar. A later Generate
    uses the pushed URL, so they never reach stored filters either.
    """

    template_name = "exports/fundingrequest_csv_create_region.html"
    list_url_name = FUNDINGREQUESTS_CSV_CREATE_URL

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        _, rail_context = _create_filter_state(self.request.GET)
        return {**context, **CSV_CREATE_CONTEXT, **rail_context}

    def _push_url(self) -> str:
        return reverse(self.list_url_name, query=self._url_filter_params() or None)

    def _url_filter_params(self) -> QueryDict:
        """The create URL's whitelist: filters plus title and decimal separator."""
        params = QueryDict(mutable=True)
        for key in sorted(URL_FILTER_PARAMS):
            if key in MULTI_VALUE_FILTER_PARAMS:
                values = [value for value in self.request.GET.getlist(key) if value]
            else:
                value = self.request.GET.get(key)
                values = [value] if value else []
            if values:
                params.setlist(key, values)
        return params


fundingrequest_csv_create_region = FundingRequestCSVExportCreateRegionView.as_view()


def _create_filter_state(
    get_params: QueryDict,
    *,
    strict_period: bool = False,
) -> tuple[FundingRequestListFilterForm, dict[str, object]]:
    """Build the sidebar form and the context the shared rail renders."""
    labels = list(Label.objects.all())
    contracts = list(Contract.objects.all())
    filter_form = _create_filter_form(
        get_params,
        labels=labels,
        contracts=contracts,
        strict_period=strict_period,
    )
    filter_form.is_valid()
    date_errors = filter_form.errors.get("date_range")
    summary = build_filter_summary(
        get_params,
        labels,
        contracts,
        list_url_name=FUNDINGREQUESTS_CSV_CREATE_URL,
        region_url_name=FUNDINGREQUESTS_CSV_CREATE_REGION_URL,
        included=filter_form.selected_label_ids,
        excluded=filter_form.excluded_label_ids,
        date_range=filter_form.cleaned_data.get("date_range"),
        date_range_error=str(date_errors[0]) if date_errors else None,
    )
    context: dict[str, object] = {
        "filter_form": filter_form,
        "labels": labels,
        "filter_include_labels": filter_form.include_labels_widget,
        "active_filters": summary.chips,
        "filter_count": summary.count,
        "filter_errors": summary.errors,
        "filter_clear_url": reverse(FUNDINGREQUESTS_CSV_CREATE_URL),
    }
    context.update(_preview_state(filter_form))
    return filter_form, context


def _create_filter_form(
    params: QueryDict,
    *,
    labels: list[Label],
    contracts: list[Contract],
    strict_period: bool = False,
) -> FundingRequestListFilterForm:
    """Build the sidebar form for the CSV pages.

    The export offers ``Label.objects.all()``. The live list page offers
    ``used_labels()``. A stored filter can name a label whose requests were all
    removed after export creation. Intersecting that label away would silently
    widen regeneration.

    ``strict_period`` flips the shared date field for the POST binding only.
    Both bounds are required to create an export. Validation enforces this
    rule. The GET and region forms stay lenient.
    """
    form = FundingRequestListFilterForm(
        params,
        labels=labels,
        contracts=contracts,
        vocabularies=GlobalPreferences.preloaded(),
        include_labels_widget=True,
    )
    if strict_period:
        date_range = cast(DateRangeField, form.fields["date_range"])
        date_range.required = True
        date_range.require_all_fields = True
    return form


def _preview_state(filter_form: FundingRequestListFilterForm) -> dict[str, object]:
    """Return the exportable-only preview count and matching request rows.

    Both use the shared criteria pipeline. Show them only when the form has no
    errors and both period bounds exist. Otherwise, the region renders the
    ``set period`` or ``fix filters`` state and no preview. Never show an
    unfiltered total. ``preview_count`` counts requests. The detail page's
    ``record_count`` counts CSV rows because flatteners emit several rows per
    request. The two numbers can differ.
    """
    if filter_form.errors:
        return {"preview_state": "invalid", "preview_count": None, "preview_rows": []}
    date_range: DateRange | None = filter_form.cleaned_data.get("date_range")
    if (
        date_range is None
        or date_range.start == datetime.date.min
        or date_range.end == datetime.date.max
    ):
        return {"preview_state": "period", "preview_count": None, "preview_rows": []}
    criteria = fq.build_criteria(filter_form.search_params())
    requests = fq.filtered(*criteria).select_related("publication", "review")
    rows = [
        {
            "request_id": request.request_id,
            "title": request.publication.title,
            "request_date": request.request_date,
            "status": request.review.review_result.replace("_", " ").title(),
        }
        for request in requests[:10]
    ]
    return {
        "preview_state": "count",
        "preview_count": requests.count(),
        "preview_rows": rows,
    }


@login_required
@require_POST
def fundingrequests_csv_delete(request: HttpRequest, pk: int) -> HttpResponse:
    export = get_object_or_404(FundingRequestCSVExport.objects.defer("csv_content"), pk=pk)
    export_title = export.name
    export.delete()
    messages.success(request, f"CSV export '{export_title}' deleted successfully.")

    return HttpResponseClientRedirect(reverse("exports:fundingrequests_csv_list"))


@login_required
@require_GET
@non_atomic_requests  # read-only, no txn held
def fundingrequest_download_csv(request: HttpRequest, pk: int) -> HttpResponse:
    export = get_object_or_404(
        FundingRequestCSVExport,
        pk=pk,
    )

    if not export.csv_content:
        return HttpResponse(status=404)

    return stored_artifact_response(
        export.csv_content,
        content_type="text/csv; charset=utf-8",
        filename=export.download_filename,
        encoding=CSV_ENCODING,
    )


@login_required
@require_POST
def fundingrequest_csv_regen_view(request: HttpRequest, pk: int) -> HttpResponse:
    export = get_object_or_404(
        FundingRequestCSVExport,
        pk=pk,
    )

    result = _generate_csv_from_filters(export.filters)
    export.csv_content = result.content
    export.record_count = result.row_count
    export.save(update_fields=["csv_content", "record_count"])

    messages.success(request, f"CSV export '{export.name}' regenerated successfully.")

    return redirect(
        "exports:fundingrequests_csv_detail",
        pk=export.pk,
    )


def _generate_csv_from_filters(filters: dict[str, Any]) -> CsvExportResult:
    normalized = normalize_stored_filters(filters)
    form = _create_filter_form(
        normalized, labels=list(Label.objects.all()), contracts=list(Contract.objects.all())
    )
    decimal_separator = filters.get("decimal_separator")
    return export_fundingrequests_to_csv(
        form.search_params(),
        decimal_separator=(
            DecimalSeparator(decimal_separator) if decimal_separator is not None else None
        ),
    )
