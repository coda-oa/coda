from collections.abc import Mapping
from typing import Any

from django import forms

from coda.apps.contracts.models import ContractLinkType
from coda.apps.htmx_components.forms import HtmxDynamicFormset
from coda.domain.contract import Contract, PublicationBilling
from coda.domain.date import DateRange
from coda.domain.oai import InvalidOai, Oai
from coda.domain.string import NonEmptyStr


class ContractForm(forms.Form):
    use_required_attribute = False
    name = forms.CharField(required=True)
    start_date = forms.DateField(required=False, widget=forms.TextInput(attrs={"type": "date"}))
    end_date = forms.DateField(required=False, widget=forms.TextInput(attrs={"type": "date"}))
    publication_billing = forms.ChoiceField(
        choices=[(billing_type.value, billing_type.value) for billing_type in PublicationBilling],
    )

    @classmethod
    def from_contract(cls, contract: Contract) -> "ContractForm":
        return cls(
            {
                "name": contract.name,
                "start_date": contract.period.start,
                "end_date": contract.period.end,
                "publication_billing": contract.publication_billing.value,
            }
        )

    def full_clean(self) -> None:
        super().full_clean()
        if not hasattr(self, "cleaned_data"):
            return

        if "start_date" not in self.cleaned_data or "end_date" not in self.cleaned_data:
            return

        try:
            self.get_period()
        except ValueError as e:
            self.add_error("start_date", str(e))

    def get_name(self) -> NonEmptyStr:
        return NonEmptyStr(self.cleaned_data["name"])

    def get_period(self) -> DateRange:
        return DateRange.create(
            start=self.cleaned_data["start_date"], end=self.cleaned_data["end_date"]
        )

    def get_billing(self) -> PublicationBilling:
        return PublicationBilling(self.cleaned_data["publication_billing"])


class EntityForm(forms.Form):
    use_required_attribute = False
    name = forms.CharField(required=False, widget=forms.HiddenInput())
    entity_id = forms.IntegerField(widget=forms.HiddenInput())


class EntityFormset(HtmxDynamicFormset[EntityForm]):
    form_class = EntityForm
    name = "contracts:entity-formset"
    template_name = "contracts/entity_formset.html"
    add_button = False
    min_forms = 0

    @staticmethod
    def prerender_forms(
        forms: list[EntityForm], data: Mapping[str, Any] | None = None
    ) -> list[EntityForm]:
        """Drop an added row whose entity is already selected.

        The picker appends the new row last, so removing it keeps the remaining
        form indices contiguous.
        """
        if len(forms) < 2:
            return forms

        entity_id = forms[-1]["entity_id"].value()
        if entity_id and any(form["entity_id"].value() == entity_id for form in forms[:-1]):
            return forms[:-1]

        return forms

    def entity_ids(self) -> list[int]:
        return [cleaned_data["entity_id"] for cleaned_data in self.data]


def _link_type_choices() -> list[tuple[str, str]]:
    return [(lt, lt) for lt in ContractLinkType.objects.values_list("name", flat=True)]


class ContractLinkForm(forms.Form):
    use_required_attribute = False
    link_type = forms.ChoiceField(choices=_link_type_choices)
    link_value = forms.CharField()

    def full_clean(self) -> None:
        super().full_clean()
        if not self.cleaned_data.get("link_type") or not self.cleaned_data.get("link_value"):
            return

        try:
            link_type_name = self.cleaned_data["link_type"]
            value = self.cleaned_data["link_value"]

            if link_type_name == "OAI":
                self.cleaned_data["link_value"] = Oai(value).value()

        except InvalidOai as err:
            self.add_error("link_value", str(err))

    def get_form_data(self) -> dict[str, Any]:
        return {
            "link_type": self.cleaned_data.get("link_type", self.data.get("link_type", "")),
            "link_value": self.cleaned_data.get("link_value", self.data.get("link_value", "")),
        }
