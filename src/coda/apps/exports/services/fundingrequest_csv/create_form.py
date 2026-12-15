"""Export parameters for the create page that the URL does not carry.

Filters live in the URL and ``FundingRequestListFilterForm`` validates them.
This form owns only the two page-local inputs in the POST body: the export title
and the interim money decimal separator.
"""

from django import forms

from coda.domain.money import DecimalSeparator


class FundingRequestCSVExportCreateForm(forms.Form):
    """Title (required) and money decimal separator (optional) of a new export."""

    title = forms.CharField(
        label="Title",
        max_length=255,
        strip=True,
        widget=forms.TextInput(attrs={"placeholder": "Enter a title for the export"}),
    )
    decimal_separator = forms.ChoiceField(
        label="Money decimal separator (Excel)",
        required=False,
        choices=[
            (DecimalSeparator.German.value, DecimalSeparator.German.display),
            (DecimalSeparator.English.value, DecimalSeparator.English.display),
        ],
    )
