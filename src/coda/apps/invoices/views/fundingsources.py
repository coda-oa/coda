from typing import Any

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.urls import reverse_lazy
from django.views.generic import CreateView, DetailView, UpdateView

from coda.apps.breadcrumbs.decorators import breadcrumb
from coda.apps.invoices.forms import FundingSourceForm
from coda.apps.invoices.models import FundingSource
from coda.apps.row_cards import RowCard
from coda.apps.views import SimpleSearchEntityListView


@breadcrumb("Create Funding Source", parent_url_name="invoices:fundingsource_list")
class CreateFundingSourceView(LoginRequiredMixin, CreateView[FundingSource, FundingSourceForm]):
    model = FundingSource
    success_url = reverse_lazy("invoices:fundingsource_list")
    template_name = "generic_form_view.html"
    fields = ["name"]

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        return super().get_context_data(**kwargs) | {"title": "Create Funding Source"}

    def form_valid(self, form: FundingSourceForm) -> HttpResponse:
        messages.success(
            self.request,
            f"Funding source '{form.cleaned_data['name']}' created successfully.",
        )
        return super().form_valid(form)


fundingsource_createview = CreateFundingSourceView.as_view()


@breadcrumb("Update Funding Source", parent_url_name="invoices:fundingsource_list")
class UpdateFundingSourceView(LoginRequiredMixin, UpdateView[FundingSource, FundingSourceForm]):
    model = FundingSource
    success_url = reverse_lazy("invoices:fundingsource_list")
    template_name = "generic_form_view.html"
    fields = ["name"]

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        return super().get_context_data(**kwargs) | {"title": "Update Funding Source"}

    def form_valid(self, form: FundingSourceForm) -> HttpResponse:
        messages.success(
            self.request,
            f"Funding source '{form.cleaned_data['name']}' updated successfully.",
        )
        return super().form_valid(form)


fundingsource_updateview = UpdateFundingSourceView.as_view()


@breadcrumb("Funding Sources", parent_url_name="invoices:finances_home")
class FundingSourceListView(
    LoginRequiredMixin, SimpleSearchEntityListView[FundingSource, FundingSource]
):
    model = FundingSource
    entity_name = "Funding Sources"
    entity_create_url = "invoices:fundingsource_create"
    use_generic_entity_filter = True
    ordering = ["name"]

    def build_row(self, entity: FundingSource) -> RowCard:
        return RowCard(
            entity=entity,
            title=entity.name,
            actions_template="invoices/fundingsources/partials/list_row.html#actions",
        )

    def get_base_queryset(self, request: HttpRequest) -> QuerySet[FundingSource]:
        return FundingSource.objects.filter(type="budget")


fundingsource_listview = FundingSourceListView.as_view()


@breadcrumb("Funding Source Detail", parent_url_name="invoices:fundingsource_list")
class FundingSourceDetailView(LoginRequiredMixin, DetailView[FundingSource]):
    model = FundingSource
    template_name = "invoices/fundingsources/detail.html"


fundingsource_detailview = FundingSourceDetailView.as_view()
