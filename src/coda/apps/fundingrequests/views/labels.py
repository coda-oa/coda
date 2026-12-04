from collections.abc import Sequence

from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST
from django.views.generic import CreateView, UpdateView

from coda.apps.fundingrequests.forms import LabelForm
from coda.apps.fundingrequests.models import FundingRequest, Label
from coda.apps.row_cards import RowCard
from coda.apps.views import EntityListView
from coda.contexts.fundingrequest.services import labels


class LabelCreateView(LoginRequiredMixin, CreateView[Label, LabelForm]):
    template_name = "fundingrequests/labels/label_form.html"
    model = Label
    form_class = LabelForm

    def get_success_url(self) -> str:
        next = self.kwargs.get("next")
        if next:
            return reverse("fundingrequests:detail", kwargs={"pk": next})

        return reverse("fundingrequests:label_list")


label_create_view = LabelCreateView.as_view()


class LabelUpdateView(LoginRequiredMixin, UpdateView[Label, LabelForm]):
    template_name = "fundingrequests/labels/label_form.html"
    model = Label
    form_class = LabelForm

    def get_success_url(self) -> str:
        return reverse("fundingrequests:label_list")


label_update_view = LabelUpdateView.as_view()


class LabelListView(LoginRequiredMixin, EntityListView[Label]):
    entity_name = "Labels"
    entity_create_url = "fundingrequests:label_create"

    def build_row(self, entity: Label) -> RowCard:
        return RowCard(
            entity=entity,
            title=entity.name,
            title_template="fundingrequests/labels/partials/list_row.html#title",
            actions_template="fundingrequests/labels/partials/list_row.html#actions",
        )

    def get_entities(self, request: HttpRequest) -> Sequence[Label]:
        return list(Label.objects.all())


label_list_view = LabelListView.as_view()


@login_required
@require_http_methods(["DELETE", "POST"])
def label_delete_view(request: HttpRequest, pk: int) -> HttpResponse:
    label = get_object_or_404(Label, pk=pk)
    label.delete()
    return HttpResponse()


@login_required
@require_POST
def attach_label(request: HttpRequest) -> HttpResponse:
    funding_request = get_object_or_404(FundingRequest, pk=request.POST["fundingrequest"])
    label = get_object_or_404(Label, pk=request.POST["label"])
    labels.label_attach(funding_request, label)
    return redirect(reverse("fundingrequests:detail", kwargs={"pk": funding_request.pk}))


@login_required
@require_POST
def detach_label(request: HttpRequest) -> HttpResponse:
    funding_request = get_object_or_404(FundingRequest, pk=request.POST["fundingrequest"])
    label = get_object_or_404(Label, pk=request.POST["label"])
    labels.label_detach(funding_request, label)
    return redirect(reverse("fundingrequests:detail", kwargs={"pk": funding_request.pk}))
