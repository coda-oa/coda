"""Display rows for the contract list cards."""

import datetime
from dataclasses import dataclass

from django.urls import reverse

from coda.apps.contracts.models import ContractLink
from coda.apps.row_cards import RowCard, row_property
from coda.domain.contract import ContractId
from coda.domain.date import DateRange

LIST_ROW_TEMPLATE = "contracts/partials/list_row.html"


@dataclass(frozen=True)
class ContractRow:
    id: ContractId
    name: str
    period: DateRange
    is_active: bool
    uses_consolidated_billing: bool
    publisher_count: int
    journal_count: int
    links: list[ContractLink]


def build_row(entity: ContractRow) -> RowCard:
    period = entity.period
    start = None if period.start == datetime.date.min else period.start
    end = None if period.end == datetime.date.max else period.end

    return RowCard(
        entity=entity,
        title=entity.name,
        url=reverse("contracts:detail", kwargs={"pk": entity.id}),
        badges_template=f"{LIST_ROW_TEMPLATE}#badges",
        actions_template=f"{LIST_ROW_TEMPLATE}#actions",
        properties=(
            row_property("Period", _period_label(start, end)),
            row_property(
                "Billing",
                "Consolidated" if entity.uses_consolidated_billing else "Individual",
            ),
            row_property(
                "Scope",
                f"{entity.publisher_count} publishers · {entity.journal_count} journals",
            ),
        ),
        identifiers=entity.links,
        identifiers_title="Identifiers",
    )


def _date_label(value: datetime.date | None) -> str:
    return value.strftime("%b %Y") if value else ""


def _period_label(start: datetime.date | None, end: datetime.date | None) -> str:
    if start is None and end is None:
        return "Unbounded"
    if start is None:
        return f"Until {_date_label(end)}"
    if end is None:
        return f"From {_date_label(start)}"
    return f"{_date_label(start)} – {_date_label(end)}"
