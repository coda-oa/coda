from collections.abc import Callable
from typing import Any, ClassVar, cast

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Count, QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html
from django.views.decorators.http import require_GET, require_POST
from django.views.generic import CreateView, DetailView, UpdateView
from django_htmx.http import HttpResponseClientRedirect

from coda.apps.breadcrumbs.decorators import breadcrumb
from coda.apps.fundingrequests.forms import ExternalFundingFormset, FundingOrganizationLinkForm
from coda.apps.fundingrequests.funders_search import FUNDER_SEARCH_FIELD_ALIASES
from coda.apps.fundingrequests.models import (
    ExternalFunding,
    FundingOrganization,
    FundingOrganizationLinkType,
)
from coda.apps.fundingrequests.services.funder_services import (
    RorUpdateResult,
    can_delete_funding_organization,
    can_merge_funding_organization,
    compute_merge_preview,
    delete_funding_organization,
    find_overlapping_organizations,
    merge_funding_organizations,
    search_organizations_for_merge,
    update_funder_from_ror,
)
from coda.apps.row_cards import RowCard, row_property
from coda.apps.search import SearchFieldAliases
from coda.apps.views import SimpleSearchEntityListView
from coda.contexts.fundingrequest.services.funder_resolution.ror_client.ror_client import RORClient
from coda.domain.fundingrequest.fundingrequest import FundingOrganizationId

FUNDERS_LIST_URL = "fundingrequests:funders"
FUNDER_DETAIL_URL = "fundingrequests:funder_detail"
FUNDER_ENTITY_NAME = "Funding Organization"
FUNDER_CREATE_SUCCESS_MSG = "Funding organization '{name}' created successfully."
FUNDER_UPDATE_SUCCESS_MSG = "Funding organization '{name}' updated successfully."
FUNDER_ARCHIVE_SUCCESS_MSG = "Funding organization '{name}' archived successfully."
FUNDER_RESTORE_SUCCESS_MSG = "Funding organization '{name}' restored successfully."
FUNDER_DELETE_SUCCESS_MSG = "Funding organization '{name}' deleted successfully."


def get_ror_client() -> RORClient:
    return RORClient()


@breadcrumb("Funding Organizations", parent_url_name="fundingrequests:home")
class FundingOrganizationListView(
    LoginRequiredMixin,
    SimpleSearchEntityListView[FundingOrganization, FundingOrganization],
):
    model = FundingOrganization
    entity_name = "Funding Organizations"
    entity_create_url = "fundingrequests:funders_create"
    use_generic_entity_filter = True
    entity_filter_extra_template = "partials/archived_filter_checkbox.html"
    entity_filter_helper_template = "partials/search_prefix_helper.html"
    search_fields: ClassVar[list[str]] = ["name", "links__value"]
    search_field_aliases: ClassVar[SearchFieldAliases] = FUNDER_SEARCH_FIELD_ALIASES
    search_distinct: ClassVar[bool] = True
    ordering: ClassVar[list[str]] = ["name"]

    def get_base_queryset(self, request: HttpRequest) -> QuerySet[FundingOrganization]:
        include_archived = request.GET.get("include_archived") == "on"
        if include_archived:
            return FundingOrganization.all_objects.all()
        return FundingOrganization.objects.all()

    def filter_queryset(
        self, queryset: QuerySet[FundingOrganization], request: HttpRequest
    ) -> QuerySet[FundingOrganization]:
        return queryset.annotate(
            funding_request_count=Count("externalfunding__funding_request", distinct=True)
        ).prefetch_related("links__type")

    def build_row(self, entity: FundingOrganization) -> RowCard:
        return RowCard(
            entity=entity,
            title=entity.name,
            url=reverse("fundingrequests:funder_detail", kwargs={"pk": entity.pk}),
            badges_template=(
                "fundingrequests/funders/partials/list_row.html#badges"
                if entity.archived_at
                else ""
            ),
            actions_template="fundingrequests/funders/partials/list_row.html#actions",
            properties=(
                row_property("Status", "Archived" if entity.archived_at else "Active"),
                row_property("Funding requests", getattr(entity, "funding_request_count", 0)),
            ),
            identifiers=entity.links.all(),
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        return super().get_context_data(**kwargs) | {
            "include_archived": self.request.GET.get("include_archived") == "on",
        }


fundingorganizations_list = FundingOrganizationListView.as_view()


class FundingOrganizationForm(forms.ModelForm[FundingOrganization]):
    class Meta:
        model = FundingOrganization
        fields: ClassVar[list[str]] = ["name"]
        widgets: ClassVar[dict[str, forms.Widget]] = {
            "name": forms.TextInput(attrs={"autofocus": True}),
        }

    def clean_name(self) -> str:
        name: str = self.cleaned_data["name"].strip()
        if not name:
            return name

        duplicates = FundingOrganization.objects.filter(name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        duplicate = duplicates.first()
        if duplicate is not None:
            error = format_html(
                'A funding organization named <a href="{}">{}</a> already exists.',
                duplicate.get_absolute_url(),
                duplicate.name,
            )
            raise forms.ValidationError(error)
        return name


class FundingOrganizationLinkFormMixin:
    request: HttpRequest

    def has_links(self) -> bool:
        return bool(self.request.POST.get("link_type") and self.request.POST.get("link_value"))

    def assemble_link_data(self) -> list[dict[str, Any]]:
        forms = self.link_forms()
        for form in forms:
            form.full_clean()
        return [{"link": form.get_form_data(), "errors": form.errors} for form in forms]

    def link_forms(self) -> list[FundingOrganizationLinkForm]:
        types = self.request.POST.getlist("link_type")
        values = self.request.POST.getlist("link_value")
        return [
            FundingOrganizationLinkForm({"link_type": t, "link_value": v})
            for t, v in zip(types, values)
        ]

    def persist_links(
        self, org: FundingOrganization, link_forms: list[FundingOrganizationLinkForm]
    ) -> bool:
        """Validate link forms and persist to org. Returns True if all valid."""
        for form in link_forms:
            if not form.is_valid():
                return False
        _links = [form.link_object() for form in link_forms]
        links = [link for link in _links if link is not None]
        org.set_links(links)
        return True


@breadcrumb("Funding Organization Detail", parent_url_name=FUNDERS_LIST_URL)
class FundingOrganizationDetailView(LoginRequiredMixin, DetailView[FundingOrganization]):
    model = FundingOrganization
    queryset = FundingOrganization.all_objects.prefetch_related("links")
    template_name = "fundingrequests/funders/detail.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        funding_records = ExternalFunding.objects.filter(organization=self.object).select_related(
            "funding_request"
        )
        has_ror_link = _has_ror_link(self.object)
        return super().get_context_data(**kwargs) | {
            "funding_records": funding_records,
            "has_ror_link": has_ror_link,
        }


fundingorganizations_detail = FundingOrganizationDetailView.as_view()


@breadcrumb("Create Funding Organization", parent_url_name=FUNDERS_LIST_URL)
class FundingOrganizationCreateView(
    LoginRequiredMixin,
    FundingOrganizationLinkFormMixin,
    CreateView[FundingOrganization, FundingOrganizationForm],
):
    model = FundingOrganization
    form_class = FundingOrganizationForm
    template_name = "fundingrequests/funders/funder_form.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["link_types"] = FundingOrganizationLinkType.objects.all()
        context["links"] = self.assemble_link_data() if self.has_links() else []
        return context

    def form_valid(self, form: Any) -> HttpResponse:
        link_forms = self.link_forms()
        for f in link_forms:
            if not f.is_valid():
                return self.form_invalid(form)
        self.object = cast(FundingOrganization, form.save())
        self.persist_links(self.object, link_forms)

        response = _overlap_response(self.request, self.object, dismiss_url=self.get_success_url())
        if response:
            return response

        messages.success(self.request, FUNDER_CREATE_SUCCESS_MSG.format(name=self.object.name))
        return redirect(self.get_success_url())

    def get_success_url(self) -> str:
        assert self.object is not None
        return reverse(FUNDER_DETAIL_URL, kwargs={"pk": self.object.pk})


fundingorganizations_create = FundingOrganizationCreateView.as_view()


@breadcrumb("Update Funding Organization", parent_url_name=FUNDER_DETAIL_URL)
class FundingOrganizationUpdateView(
    LoginRequiredMixin,
    FundingOrganizationLinkFormMixin,
    UpdateView[FundingOrganization, FundingOrganizationForm],
):
    model = FundingOrganization
    queryset = FundingOrganization.all_objects.all()
    form_class = FundingOrganizationForm
    template_name = "fundingrequests/funders/funder_form.html"

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["link_types"] = FundingOrganizationLinkType.objects.all()
        context["links"] = self._get_links_for_context()
        return context

    def _get_links_for_context(self) -> list[dict[str, Any]]:
        if self.has_links():
            return self.assemble_link_data()
        return [
            {"link": {"link_type": link.type(), "link_value": link.value()}, "errors": {}}
            for link in self.object.get_links()
        ]

    def form_valid(self, form: Any) -> HttpResponse:
        self.object = form.save()
        if not self.persist_links(self.object, self.link_forms()):
            return self.form_invalid(form)

        response = _overlap_response(self.request, self.object, dismiss_url=self.get_success_url())
        if response:
            return response

        messages.success(self.request, FUNDER_UPDATE_SUCCESS_MSG.format(name=self.object.name))
        return redirect(self.get_success_url())

    def get_success_url(self) -> str:
        assert self.object is not None
        return reverse(FUNDER_DETAIL_URL, kwargs={"pk": self.object.pk})


fundingorganizations_update = FundingOrganizationUpdateView.as_view()


def _guard_can_merge(
    request: HttpRequest,
    pk: int,
    source: FundingOrganization,
    target: FundingOrganization,
) -> HttpResponse | None:
    can_merge, reasons = can_merge_funding_organization(source, target)
    if not can_merge:
        messages.error(request, f"Cannot merge organizations: {', '.join(reasons)}")
        return HttpResponseClientRedirect(reverse(FUNDER_DETAIL_URL, kwargs={"pk": pk}))
    return None


def _modal_context(
    org: FundingOrganization,
    url_key: str,
    url_name: str,
    *,
    error: str | None = None,
) -> dict[str, Any]:
    ctx: dict[str, Any] = {
        "org": org,
        url_key: reverse(url_name, kwargs={"pk": org.pk}),
    }
    if error:
        ctx["error"] = error
    return ctx


def _archival_action(
    request: HttpRequest,
    pk: int,
    action_method: Callable[[FundingOrganization], None],
    modal_template: str,
    url_key: str,
    url_name: str,
    success_msg: str,
) -> HttpResponse:
    org = get_object_or_404(FundingOrganization.all_objects, pk=pk)
    try:
        action_method(org)
    except ValueError as e:
        return render(
            request,
            modal_template,
            _modal_context(org, url_key, url_name, error=str(e)),
        )
    messages.success(request, success_msg.format(name=org.name))
    return HttpResponseClientRedirect(reverse(FUNDER_DETAIL_URL, kwargs={"pk": pk}))


@login_required
@require_GET
def request_delete_funder(request: HttpRequest, pk: int) -> HttpResponse:
    org = get_object_or_404(FundingOrganization.all_objects, pk=pk)
    can_delete, blocking_reasons = can_delete_funding_organization(org)

    return render(
        request,
        "partials/entity_deletion_modal.html",
        {
            "entity_type": FUNDER_ENTITY_NAME,
            "entity_name": org.name,
            "can_delete": can_delete,
            "blocking_reasons": blocking_reasons,
            "delete_url": reverse("fundingrequests:funder_delete", kwargs={"pk": pk}),
        },
    )


@login_required
@require_POST
def delete_funder(request: HttpRequest, pk: int) -> HttpResponse:
    org = get_object_or_404(FundingOrganization.all_objects, pk=pk)

    try:
        delete_funding_organization(org)
    except ValueError as e:
        messages.error(request, str(e))
        return HttpResponseClientRedirect(reverse(FUNDER_DETAIL_URL, kwargs={"pk": pk}))

    messages.success(request, FUNDER_DELETE_SUCCESS_MSG.format(name=org.name))
    return HttpResponseClientRedirect(reverse(FUNDERS_LIST_URL))


@login_required
@require_GET
def request_archive_funder(request: HttpRequest, pk: int) -> HttpResponse:
    org = get_object_or_404(FundingOrganization.all_objects, pk=pk)
    return render(
        request,
        "fundingrequests/funders/archive_modal.html",
        _modal_context(org, "archive_url", "fundingrequests:funder_archive"),
    )


@login_required
@require_POST
def archive_funder(request: HttpRequest, pk: int) -> HttpResponse:
    return _archival_action(
        request,
        pk,
        action_method=FundingOrganization.archive,
        modal_template="fundingrequests/funders/archive_modal.html",
        url_key="archive_url",
        url_name="fundingrequests:funder_archive",
        success_msg=FUNDER_ARCHIVE_SUCCESS_MSG,
    )


@login_required
@require_GET
def request_restore_funder(request: HttpRequest, pk: int) -> HttpResponse:
    org = get_object_or_404(FundingOrganization.all_objects, pk=pk)
    return render(
        request,
        "fundingrequests/funders/restore_modal.html",
        _modal_context(org, "restore_url", "fundingrequests:funder_restore"),
    )


@login_required
@require_POST
def restore_funder(request: HttpRequest, pk: int) -> HttpResponse:
    return _archival_action(
        request,
        pk,
        action_method=FundingOrganization.restore,
        modal_template="fundingrequests/funders/restore_modal.html",
        url_key="restore_url",
        url_name="fundingrequests:funder_restore",
        success_msg=FUNDER_RESTORE_SUCCESS_MSG,
    )


@login_required
@require_GET
def fundingorganization_create_modal(request: HttpRequest) -> HttpResponse:
    form = FundingOrganizationForm()

    return render(
        request,
        "partials/entity_creation_modal.html",
        {
            "entity_name": FUNDER_ENTITY_NAME,
            "form": form,
            "entity_create_url": "fundingrequests:funders_create_modal_submit",
            "hx_include": "#wizard-form",
        },
    )


@login_required
@require_POST
def fundingorganization_create_modal_submit(request: HttpRequest) -> HttpResponse:
    form = FundingOrganizationForm(request.POST)

    if form.is_valid():
        organization = form.save()

        funding_formset = ExternalFundingFormset(request.POST)

        return render(
            request,
            "fundingrequests/funders/funder_create_success.html",
            {
                "organization": organization,
                "funding_formset": funding_formset,
            },
        )
    else:
        return render(
            request,
            "partials/entity_creation_modal.html",
            {
                "entity_name": FUNDER_ENTITY_NAME,
                "form": form,
                "entity_create_url": "fundingrequests:funders_create_modal_submit",
                "hx_include": "#wizard-form",
            },
        )


@login_required
@require_POST
def add_funder_linkrow(request: HttpRequest) -> HttpResponse:
    return render(
        request,
        "partials/linkrow.html",
        {"link_types": FundingOrganizationLinkType.objects.all()},
    )


@login_required
@require_GET
def request_update_from_ror_funder(request: HttpRequest, pk: int) -> HttpResponse:
    org = get_object_or_404(FundingOrganization.all_objects, pk=pk)
    if not _has_ror_link(org):
        return HttpResponse(status=409)
    return render(
        request,
        "fundingrequests/funders/update_from_ror_modal.html",
        {
            "org": org,
            "update_url": reverse("fundingrequests:funder_update_from_ror", kwargs={"pk": pk}),
        },
    )


def _has_ror_link(org: FundingOrganization) -> bool:
    return any(link.type() == "ROR" for link in org.get_links())


def _overlap_response(
    request: HttpRequest,
    org: FundingOrganization,
    *,
    dismiss_url: str | None = None,
) -> HttpResponse | None:
    """Check for overlapping organisations and respond appropriately.

    For HTMX requests the overlap dialog is returned as a fragment that
    overlays the current page.  For regular requests the dialog is wrapped in
    a page that extends ``base.html``.

    When *dismiss_url* is provided the dialog's dismiss button navigates
    there; otherwise it just closes the dialog (the default, which is the
    right behaviour for HTMX requests where the underlying page is still
    visible).
    """
    overlapping_orgs = find_overlapping_organizations(org)
    if not overlapping_orgs:
        return None

    return render(
        request,
        (
            "fundingrequests/funders/overlap_detection_dialog.html"
            if request.htmx  # type: ignore[attr-defined]
            else "fundingrequests/funders/overlap_detection_page.html"
        ),
        {
            "source": org,
            "overlapping_orgs": overlapping_orgs,
            "dismiss_url": dismiss_url,
        },
    )


@login_required
@require_POST
def update_from_ror_funder(request: HttpRequest, pk: int) -> HttpResponse:
    org = get_object_or_404(FundingOrganization.all_objects, pk=pk)
    if not _has_ror_link(org):
        messages.error(
            request,
            "Cannot update from ROR: this organization has no ROR identifier.",
            extra_tags="ror-update:no-ror-id",
        )
        return HttpResponseClientRedirect(reverse(FUNDER_DETAIL_URL, kwargs={"pk": pk}))
    try:
        ror_client = get_ror_client()
        result = update_funder_from_ror(FundingOrganizationId(org.pk), ror_client)
        org.refresh_from_db()
        if result is RorUpdateResult.NO_MATCH:
            messages.warning(
                request,
                "No ROR record matched this organization's identifiers. "
                "Please check that they are correct.",
                extra_tags="ror-update:no-match",
            )
        elif result is RorUpdateResult.UPDATED:
            messages.success(
                request,
                f"Funding organization '{org.name}' updated from ROR successfully.",
                extra_tags="ror-update:updated",
            )
        else:
            messages.info(
                request,
                f"Funding organization '{org.name}' is already up to date with ROR.",
                extra_tags="ror-update:up-to-date",
            )

        detail_url = reverse(FUNDER_DETAIL_URL, kwargs={"pk": pk})
        response = _overlap_response(request, org, dismiss_url=detail_url)
        if response:
            return response
    except Exception as e:
        messages.error(request, f"Error updating from ROR: {e!s}", extra_tags="ror-update:failed")
    return HttpResponseClientRedirect(reverse(FUNDER_DETAIL_URL, kwargs={"pk": pk}))


@login_required
@require_GET
def merge_funder_select_target(request: HttpRequest, pk: int) -> HttpResponse:
    source = get_object_or_404(FundingOrganization.all_objects, pk=pk)
    query = request.GET.get("query", "").strip()
    results = []

    if query:
        results = search_organizations_for_merge(query, exclude_pk=source.pk)

    ctx = {"source": source, "query": query, "results": results}
    if query:
        # Search form submission — update content inside existing dialog
        return render(request, "fundingrequests/funders/merge_select_target_content.html", ctx)
    # Initial load — return full dialog wrapper
    return render(request, "fundingrequests/funders/merge_select_target_dialog.html", ctx)


@login_required
@require_GET
def merge_funder_preview(request: HttpRequest, pk: int, target_pk: int) -> HttpResponse:
    source = get_object_or_404(FundingOrganization.all_objects, pk=pk)
    target = get_object_or_404(FundingOrganization.all_objects, pk=target_pk)

    guard_response = _guard_can_merge(request, pk, source, target)
    if guard_response is not None:
        return guard_response

    # Get affected funding records from both source and target

    affected_records = ExternalFunding.objects.filter(
        organization__in=[source, target]
    ).select_related("funding_request")

    # Calculate merged links
    merged_funder = compute_merge_preview(source, target)

    return render(
        request,
        "fundingrequests/funders/merge_preview.html",
        {
            "source": source,
            "target": target,
            "merged_links": merged_funder.links,
            "affected_records": affected_records,
            "execute_url": reverse(
                "fundingrequests:funder_merge_execute",
                kwargs={"pk": pk, "target_pk": target_pk},
            ),
        },
    )


@login_required
@require_POST
def merge_funder_execute(request: HttpRequest, pk: int, target_pk: int) -> HttpResponse:
    source = get_object_or_404(FundingOrganization.all_objects, pk=pk)
    target = get_object_or_404(FundingOrganization.all_objects, pk=target_pk)

    guard_response = _guard_can_merge(request, pk, source, target)
    if guard_response is not None:
        return guard_response

    try:
        merge_funding_organizations(source, target)
        messages.success(
            request,
            f"Funding organization '{source.name}' merged into '{target.name}' successfully.",
        )
    except Exception as e:
        messages.error(request, f"Error merging organizations: {e!s}")

    return HttpResponseClientRedirect(reverse(FUNDER_DETAIL_URL, kwargs={"pk": target_pk}))
