import logging
from typing import cast

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Prefetch, QuerySet
from django.db.transaction import non_atomic_requests
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_POST
from django_htmx.http import HttpResponseClientRedirect, HttpResponseClientRefresh

from coda.apps.breadcrumbs.decorators import breadcrumb
from coda.apps.exports.services.filter_display import (
    build_filter_summary_context,
    filters_from_querydict,
)
from coda.apps.exports.services.filter_form import (
    ExportFormConfig,
    FilterCleanedData,
    FundingRequestFilterForm,
    build_export_form_context,
    form_error_lines,
)
from coda.apps.exports.views.responses import stored_artifact_response
from coda.apps.opencost.detail_rows import build_detail_rows
from coda.apps.opencost.models import (
    OpenCostReport,
    OpenCostReportContract,
    OpenCostReportPublication,
)
from coda.apps.opencost.report_service import (
    generate_report as generate_report_service,
)
from coda.apps.opencost.report_service import (
    regenerate_report as regenerate_report_service,
)
from coda.apps.opencost.transformers import MissingEntityError
from coda.apps.row_cards import RowCard, row_property
from coda.apps.views import SimpleSearchEntityListView
from coda.contexts.exports.dto.filters import ExportFiltersDto

logger = logging.getLogger(__name__)

OPENCOST_FORM_CONFIG = ExportFormConfig(
    page_title="Generate New openCost Report",
    form_action_url_name="opencost:generate_submit",
    parameters_title="Report Parameters",
    title_label="Report Title",
    title_placeholder="Enter a title for the report",
    cancel_url_name="opencost:list",
    submit_button_text="Generate Report",
    include_payment_status=False,
    include_decimal_separator=False,
)


@breadcrumb("openCost Reports", parent_url_name="reporting:home")
class ReportListView(
    LoginRequiredMixin, SimpleSearchEntityListView[OpenCostReport, OpenCostReport]
):
    model = OpenCostReport
    paginate_by = 20
    entity_name = "openCost Reports"
    use_generic_entity_filter = True
    search_fields = ["title"]  # noqa: RUF012
    search_placeholder = "Search by report title"
    entity_create_url = "opencost:generate"
    ordering = ["-generated_at"]  # noqa: RUF012

    def build_row(self, entity: OpenCostReport) -> RowCard:
        return RowCard(
            entity=entity,
            title=entity.title,
            url=reverse("opencost:detail", kwargs={"report_id": entity.pk}),
            badges_template=(
                "opencost/partials/list_row.html#badges" if entity.has_issues() else ""
            ),
            actions_template="opencost/partials/list_row.html#actions",
            properties=(
                row_property("Generated", entity.generated_at),
                row_property(
                    "Period",
                    f"{entity.period_start} to {entity.period_end}",
                ),
                row_property("Publications", getattr(entity, "publications_count", 0)),
                row_property("Contracts", getattr(entity, "contracts_count", 0)),
            ),
        )

    def filter_queryset(
        self, queryset: QuerySet[OpenCostReport], request: HttpRequest
    ) -> QuerySet[OpenCostReport]:
        # The badges read the issues JSON row-locally; the XML artifact is only ever needed
        # one report at a time, so the list never carries it.
        queryset = queryset.defer("xml_content")

        # Annotate with counts to avoid N+1 queries in the template
        return queryset.annotate(
            publications_count=Count("publications", distinct=True),
            contracts_count=Count("contracts", distinct=True),
        )


report_list_view = non_atomic_requests(ReportListView.as_view())


@login_required
@require_GET
@non_atomic_requests  # read-only, no txn held
@breadcrumb("Report Details", parent_url_name="opencost:list")
def report_detail(request: HttpRequest, report_id: int) -> HttpResponse:
    report = get_object_or_404(
        OpenCostReport.objects.prefetch_related(
            Prefetch(
                "publications",
                queryset=OpenCostReportPublication.objects.select_related(
                    "publication__fundingrequest",  # For request_id in invoice link
                ).prefetch_related("invoices"),  # For counting only
            ),
            Prefetch(
                "contracts",
                queryset=OpenCostReportContract.objects.select_related(
                    "contract",  # For contract.id in links
                ).prefetch_related("invoices"),  # For counting only
            ),
        ),
        pk=report_id,
    )

    rows = build_detail_rows(report)

    context = {
        "report": report,
        "publications": rows.publications,
        "contracts": rows.contracts,
        **build_filter_summary_context(report.filters, "opencost:generate"),
    }

    return render(request, "opencost/report_detail.html", context)


@require_GET
@non_atomic_requests  # read-only, one row, no txn held
def report_issues(request: HttpRequest, report_id: int) -> HttpResponse:
    if not request.user.is_authenticated:
        raise PermissionDenied  # 403: a fragment target cannot use a login page
    report = get_object_or_404(OpenCostReport, pk=report_id)
    issues = report.issues or []
    return render(
        request,
        "opencost/partials/report_issues.html",
        {
            "report": report,
            "errors": [w for w in issues if w.get("level") == "error"],
            "warnings_only": [w for w in issues if w.get("level") == "warning"],
        },
    )


@login_required
@require_GET
@non_atomic_requests  # read-only, no txn held
@breadcrumb("Generate New Report", parent_url_name="opencost:list")
def generate_report_form(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "opencost/generate_export_form.html",
        build_export_form_context(
            request,
            FundingRequestFilterForm(),
            config=OPENCOST_FORM_CONFIG,
        ),
    )


def _issue_summary(report: OpenCostReport) -> str:
    """The report's stored issue counts as words, e.g. '2 errors and 1 warning'."""
    counts = report.get_issue_counts()
    return " and ".join(
        f"{count} {noun}{'s' if count != 1 else ''}"
        for noun, count in (("error", counts["errors"]), ("warning", counts["warnings"]))
        if count
    )


def _flash_report_outcome(request: HttpRequest, report: OpenCostReport) -> None:
    """Flash a generate or regenerate run's result: a warning naming the issues, or success.

    The message renders from a template so its wording lives in one place; the fragment
    escapes the title once and comes back safe, which is what the messages block in
    base.html needs to show the review link as a link.
    """
    summary = _issue_summary(report) if report.has_issues() else ""
    message = render_to_string(
        "opencost/partials/report_outcome_message.html",
        {
            "report": report,
            "publications_count": report.publications.count(),
            "contracts_count": report.contracts.count(),
            "summary": summary,
            "detail_url": reverse("opencost:detail", args=[report.id]),
        },
    )
    if summary:
        messages.warning(request, message)
    else:
        messages.success(request, message)


@login_required
@require_POST
def generate_report(request: HttpRequest) -> HttpResponse:
    form = FundingRequestFilterForm(request.POST)
    if not form.is_valid():
        return render(
            request,
            "opencost/generate_export_form.html",
            build_export_form_context(
                request,
                form,
                config=OPENCOST_FORM_CONFIG,
                form_errors=form_error_lines(form),
                current_filters=filters_from_querydict(request.POST),
            ),
        )

    cleaned = cast(FilterCleanedData, form.cleaned_data)
    title = cleaned["title"].strip() or "OpenCost Report"
    dto = ExportFiltersDto.from_form_data(cleaned)

    try:
        report = generate_report_service(
            title=title,
            filters=dto.to_storage(),
        )
    except Exception as e:
        logger.exception("Report generation failed for '%s'", title)
        messages.error(request, f"Error generating report: {e!s}")
        return redirect("opencost:generate")

    _flash_report_outcome(request, report)

    return redirect("opencost:detail", report_id=report.id)


@login_required
@require_GET
@non_atomic_requests  # read-only, no txn held
def download_xml(request: HttpRequest, report_id: int) -> HttpResponse:
    report = get_object_or_404(OpenCostReport, pk=report_id)

    if not report.xml_content:
        # Nothing was exportable; the stored issue log says why, in the same message the
        # download-time transform used to produce.
        excluded = [issue for issue in report.issues or [] if issue.get("level") == "error"]
        messages.warning(
            request,
            render_to_string("opencost/partials/no_data_message.html", {"excluded": excluded}),
        )
        return redirect("opencost:list")

    stem = slugify(report.title) or "report"
    filename = f"{stem}_{report.id}_{report.generated_at.strftime('%Y%m%d')}.xml"

    return stored_artifact_response(
        report.xml_content,
        content_type="application/xml",
        filename=filename,
    )


@login_required
@require_POST
def regenerate_report(request: HttpRequest, report_id: int) -> HttpResponse:
    """Rebuild the report's document over its stored membership, from current CODA data.

    Answered like the delete view: the button posts through htmx, and the HX-Redirect sends
    the browser on a full navigation to the detail page - the one way both the flash message
    and the regenerated state it describes reach the user's eyes.
    """
    report = get_object_or_404(OpenCostReport, pk=report_id)

    try:
        report = regenerate_report_service(report)
    except MissingEntityError as e:
        # The frozen membership names an entity CODA no longer has: the flash says which,
        # and only the run itself is guarded - a defect in building the flash is a bug,
        # and bugs flash as 500s.
        messages.error(request, f"Error regenerating report: {e!s}")
    except Exception as e:
        # Anything else is a defect or an infrastructure failure: it gets a traceback in
        # the log, and the user still hears that the run failed.
        logger.exception("Regeneration failed for report %s", report.id)
        messages.error(request, f"Error regenerating report: {e!s}")
    else:
        _flash_report_outcome(request, report)

    return HttpResponseClientRefresh()


@login_required
@require_POST
def delete_report(request: HttpRequest, report_id: int) -> HttpResponse:
    report = get_object_or_404(OpenCostReport, pk=report_id)
    report_title = report.title
    report.delete()
    messages.success(request, f"Report '{report_title}' deleted successfully.")

    return HttpResponseClientRedirect(reverse("opencost:list"))
