"""Fixed row-card data interface shared by every list page."""

from collections.abc import Iterable, Sequence
from typing import Any, Required, TypedDict, cast


class RowProperty(TypedDict, total=False):
    label: Required[str]
    value: Any
    url: str
    template: str
    extra: dict[str, Any]


class RowSection(TypedDict, total=False):
    title: Required[str]
    value: Required[str]
    muted: bool


class RowCard(TypedDict, total=False):
    entity: Required[Any]
    title: Required[str]
    url: str
    title_template: str
    title_icon_template: str
    badges_template: str
    actions_template: str
    meta_template: str
    properties: Sequence[RowProperty]
    identifiers: Iterable[Any] | None
    identifiers_title: str
    sections: Sequence[RowSection]
    labels: Sequence[dict[str, Any]]


def row_property(label: str, value: Any = "", **kwargs: Any) -> RowProperty:
    prop = {"label": label, "value": value, **kwargs}
    return cast(RowProperty, prop)
