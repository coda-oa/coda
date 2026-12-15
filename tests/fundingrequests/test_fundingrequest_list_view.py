from datetime import date
from typing import Any, cast
from urllib.parse import parse_qs, urlparse, urlsplit

import pytest
from django.http import QueryDict
from django.template.response import TemplateResponse
from django.test import Client
from django.test.html import Element, parse_html
from django.urls import reverse

from coda.apps.fundingrequests import repository
from coda.apps.fundingrequests.models import FundingRequest as FundingRequestModel
from coda.contexts.fundingrequest.services.labels import label_attach, label_create
from coda.domain.color import Color
from coda.domain.contract import PublisherId
from coda.domain.fundingrequest import FundingRequest
from coda.domain.fundingrequest.review import ReviewResult
from tests import domainfactory, modelfactory
from tests.filterdom import (
    checked_radio_values,
    clear_all_text,
    hidden_values,
    rendered_field_names,
    selected_values,
    walk,
)


def goto_list_page(
    client: Client,
    query: dict[str, Any] | None = None,
) -> TemplateResponse:
    return cast(TemplateResponse, client.get(reverse("fundingrequests:list"), data=query))


def get_list_region(
    client: Client,
    query: dict[str, Any] | None = None,
) -> TemplateResponse:
    return cast(TemplateResponse, client.get(reverse("fundingrequests:list_region"), data=query))


def statistics_url(query: dict[str, Any] | None = None) -> str:
    from coda.apps.listfilters import build_url, params_without

    return build_url(
        "reporting:stats_fundingrequests",
        params_without(client_params(query), "page", "sort_by"),
    )


def client_params(query: dict[str, Any] | None) -> Any:
    from django.http import QueryDict

    qd = QueryDict(mutable=True)
    for key, value in (query or {}).items():
        values = value if isinstance(value, list) else [value]
        qd.setlist(key, [str(v) for v in values])
    return qd


def statistics_anchor(dom: Element) -> Element:
    for element in walk(dom):
        if element.name == "a" and dict(element.attributes).get("id") == "statistics-link":
            return element
    raise AssertionError("no statistics link in page")


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__statistics_link__carries_filters_on_full_page(client: Client) -> None:
    query = {"processing_status": ["approved"], "search_term": "crispr"}
    response = goto_list_page(client, query)

    anchor = statistics_anchor(parse_html(response.content.decode()))
    assert dict(anchor.attributes).get("href") == statistics_url(query)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__statistics_link__strips_page_and_sort(client: Client) -> None:
    query = {"page": "2", "sort_by": "alphabetical", "search_term": "crispr"}
    response = goto_list_page(client, query)

    anchor = statistics_anchor(parse_html(response.content.decode()))
    href = dict(anchor.attributes).get("href") or ""
    assert "page=" not in href
    assert "sort_by=" not in href
    assert "search_term=crispr" in href


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__list_region__re_renders_statistics_link_oob_with_current_filters(
    client: Client,
) -> None:
    query = {"processing_status": ["approved"], "search_term": "crispr"}
    response = get_list_region(client, query)

    anchor = statistics_anchor(parse_html(response.content.decode()))
    assert dict(anchor.attributes).get("hx-swap-oob") == "true"
    assert dict(anchor.attributes).get("href") == statistics_url(query)


def csv_export_anchor(dom: Element) -> Element:
    for element in walk(dom):
        if element.name == "a" and dict(element.attributes).get("id") == "csv-export-link":
            return element
    raise AssertionError("no CSV export link in page")


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__csv_export_link__carries_filters_on_full_page(client: Client) -> None:
    query = {"processing_status": ["approved"], "search_term": "crispr"}
    response = goto_list_page(client, query)

    anchor = csv_export_anchor(parse_html(response.content.decode()))
    attrs = dict(anchor.attributes)
    href = attrs.get("href") or ""
    assert urlparse(href).path == reverse("exports:fundingrequests_csv_create")
    assert parse_qs(urlparse(href).query) == {
        "processing_status": ["approved"],
        "search_term": ["crispr"],
    }
    assert attrs.get("title") == "Create a CSV export for the active filters"


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__csv_export_link__strips_page_sort_and_statistics_state(client: Client) -> None:
    """The create page must not inherit pagination or any statistics display
    state, including a statistics default period, via the list."""
    query = {
        "page": "2",
        "sort_by": "alphabetical",
        "tab": "venues",
        "compare": "1",
        "compare_start_date": "2025-01-01",
        "compare_end_date": "2025-12-31",
        "resolution": "monthly",
        "search_term": "crispr",
    }
    response = goto_list_page(client, query)

    href = (
        dict(csv_export_anchor(parse_html(response.content.decode())).attributes).get("href") or ""
    )
    params = parse_qs(urlparse(href).query)
    assert params["search_term"] == ["crispr"]
    assert not {
        "page",
        "sort_by",
        "tab",
        "compare",
        "compare_start_date",
        "compare_end_date",
        "resolution",
    } & set(params)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__list_region__re_renders_csv_export_link_oob_with_current_filters(
    client: Client,
) -> None:
    query = {"processing_status": ["approved"], "search_term": "crispr"}
    response = get_list_region(client, query)

    anchor = csv_export_anchor(parse_html(response.content.decode()))
    attrs = dict(anchor.attributes)
    assert attrs.get("hx-swap-oob") == "true"
    href = attrs.get("href") or ""
    assert parse_qs(urlparse(href).query) == {
        "processing_status": ["approved"],
        "search_term": ["crispr"],
    }


def pill_elements(dom: Element) -> list[Element]:
    return [
        element
        for element in walk(dom)
        if element.name == "a"
        and "label-filter-pill" in (dict(element.attributes).get("class") or "")
    ]


def pill_by_name(dom: Element, name: str) -> Element:
    for element in walk(dom):
        if element.name != "a":
            continue
        attrs = dict(element.attributes)
        text = "".join(child for child in element.children if isinstance(child, str)).strip()
        if "label-filter-pill" in (attrs.get("class") or "") and text == name:
            return element
    raise AssertionError(f"no label pill named {name!r} in page")


def pill_state(dom: Element, name: str) -> str:
    classes = (dict(pill_by_name(dom, name).attributes).get("class") or "").split()
    for state in ("included", "default"):
        if state in classes:
            return state
    raise AssertionError(f"label pill {name!r} has no state class")


def filter_link_href(dom: Element, aria_label: str) -> str:
    for element in walk(dom):
        if element.name == "a":
            attrs = dict(element.attributes)
            if attrs.get("aria-label") == aria_label:
                return str(attrs.get("href") or "")
    raise AssertionError(f"no filter link labelled {aria_label!r} in page")


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__list_page__renders_no_include_labels_widget(client: Client) -> None:
    """The pills are the single labels writer on the list page; the shared
    sidebar's visible widget is flag-gated (`filter_include_labels`) and must
    stay off here — a second writer would mask label removals."""
    label_create("Guard Label", Color.from_rgb(5, 5, 5))
    response = goto_list_page(client)
    dom = parse_html(response.content.decode())
    widgets = [
        el
        for el in walk(dom)
        if el.name == "search-select-multi" and dict(el.attributes).get("name") == "labels"
    ]
    assert widgets == []


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__label_pill__link_points_at_filtered_list(client: Client) -> None:
    label = label_create("Pill A", Color())
    label_attach(modelfactory.fundingrequest(), label)

    response = goto_list_page(client)
    pills = pill_elements(parse_html(response.content.decode()))

    assert pills, "no label pills rendered on the list page"
    for pill in pills:
        href = dict(pill.attributes).get("href") or ""
        assert href.startswith(reverse("fundingrequests:list"))


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in", "link_types")
def test__publication_type_filter_links__narrow_to_that_type(client: Client) -> None:
    """Row type links carry the canonical filter values, so they actually narrow."""
    article = modelfactory.fundingrequest(title="Article link target")
    monograph_request_id = repository.create(
        FundingRequest.new(
            domainfactory.monograph(publisher=PublisherId(modelfactory.publisher().pk)),
            domainfactory.payment(),
        )
    )
    monograph = FundingRequestModel.objects.get(pk=monograph_request_id)

    dom = parse_html(goto_list_page(client).content.decode())
    article_href = filter_link_href(dom, "Filter for articles")
    monograph_href = filter_link_href(dom, "Filter for monographs")

    assert parse_qs(urlparse(article_href).query)["publication_type"] == ["article"]
    assert parse_qs(urlparse(monograph_href).query)["publication_type"] == ["monograph"]

    article_page = cast(TemplateResponse, client.get(article_href))
    assert {item.type for item in article_page.context["entities"]} == {"Article"}
    assert "Article link target" in article_page.content.decode()
    assert monograph.publication.title not in article_page.content.decode()

    monograph_page = cast(TemplateResponse, client.get(monograph_href))
    assert {item.type for item in monograph_page.context["entities"]} == {"Monograph"}
    assert monograph.publication.title in monograph_page.content.decode()
    assert article.publication.title not in monograph_page.content.decode()


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__row_label_link__keeps_active_filters(client: Client) -> None:
    label = label_create("Row Label", Color())
    label_attach(modelfactory.fundingrequest(title="Filtered label paper"), label)

    response = goto_list_page(client, {"search_term": "Filtered", "sort_by": "alphabetical"})
    dom = parse_html(response.content.decode())
    row_links = [
        dict(element.attributes).get("href", "")
        for element in walk(dom)
        if element.name == "a"
        and "row-card__label" in (dict(element.attributes).get("class") or "")
    ]

    assert len(row_links) == 1
    params = QueryDict(urlsplit(row_links[0]).query)
    assert params["search_term"] == "Filtered"
    assert params["sort_by"] == "alphabetical"
    assert params.getlist("labels") == [str(label.pk)]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__label_filter__list_shows_only_requests_with_label(client: Client) -> None:
    alpha = label_create("Alpha", Color.from_rgb(255, 0, 0))
    beta = label_create("Beta", Color.from_rgb(0, 0, 255))
    matching = modelfactory.fundingrequest(title="Pill match")
    label_attach(matching, alpha)
    label_attach(matching, beta)
    modelfactory.fundingrequest(title="Pill non-match")

    response = get_list_region(client, {"labels": [alpha.pk]})

    html = response.content.decode()
    assert "Pill match" in html
    assert "Pill non-match" not in html


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__label_filter__pills_reflect_active_filter(client: Client) -> None:
    alpha = label_create("Alpha", Color.from_rgb(255, 0, 0))
    beta = label_create("Beta", Color.from_rgb(0, 0, 255))
    labeled = modelfactory.fundingrequest()
    label_attach(labeled, alpha)
    label_attach(labeled, beta)

    response = get_list_region(client, {"labels": [alpha.pk]})

    dom = parse_html(response.content.decode())
    assert pill_state(dom, "Alpha") == "included"
    assert pill_state(dom, "Beta") == "default"


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__filter_count__is_zero_without_filters(client: Client) -> None:
    response = goto_list_page(client)

    assert response.context["filter_count"] == 0


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__filter_count__counts_each_selected_value(client: Client) -> None:
    label = label_create("Counted Label", Color())
    label_attach(modelfactory.fundingrequest(title="Counted paper"), label)

    response = goto_list_page(
        client,
        {
            "processing_status": [ReviewResult.Approved.value, ReviewResult.Rejected.value],
            "labels": [label.pk],
            "publication_type": "article",
            "invalid_contract_years": "on",
        },
    )

    assert response.context["filter_count"] == 5


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__filter_count__ignores_default_publication_type(client: Client) -> None:
    response = goto_list_page(client, {"publication_type": "all"})

    assert response.context["filter_count"] == 0


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__filter_ui__reflects_selected_processing_statuses(client: Client) -> None:
    response = goto_list_page(client, {"processing_status": ["approved", "rejected"]})

    dom = parse_html(response.content.decode())

    assert selected_values(dom, "processing_status") == ["approved", "rejected"]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__filter_ui__reflects_selected_payment_methods(client: Client) -> None:
    response = goto_list_page(client, {"payment_methods": ["direct"]})

    dom = parse_html(response.content.decode())

    assert selected_values(dom, "payment_methods") == ["direct"]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__filter_ui__reflects_selected_publication_type(client: Client) -> None:
    response = goto_list_page(client, {"publication_type": "monograph"})

    dom = parse_html(response.content.decode())

    assert checked_radio_values(dom, "publication_type") == ["monograph"]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__filter_ui__defaults_publication_type_to_all(client: Client) -> None:
    response = goto_list_page(client)

    dom = parse_html(response.content.decode())

    assert checked_radio_values(dom, "publication_type") == ["all"]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__sidebar__renders_all_statistics_facet_fields(client: Client) -> None:
    facets = {
        "institution",
        "publisher",
        "journal",
        "funder",
        "subject_area",
        "license",
        "open_access_type",
        "cost_type",
        "funding_source",
    }

    page_names = rendered_field_names(parse_html(goto_list_page(client).content.decode()))
    region_names = rendered_field_names(parse_html(get_list_region(client).content.decode()))

    assert facets <= page_names
    assert facets <= region_names


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__list_region__returns_list_and_sidebar_not_toolbar(client: Client) -> None:
    modelfactory.fundingrequest(title="Region content paper")

    html = get_list_region(client).content.decode()

    assert "Region content paper" in html
    names = rendered_field_names(parse_html(html))
    assert "processing_status" in names
    assert names.isdisjoint({"search_term", "sort_by"})


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__filter_count__excludes_search_and_sort(client: Client) -> None:
    response = goto_list_page(client, {"search_term": "x", "sort_by": "alphabetical"})

    assert response.context["filter_count"] == 0


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__clear_all__shown_with_active_filters(client: Client) -> None:
    label = label_create("Counted Label", Color())
    label_attach(modelfactory.fundingrequest(title="Clearable paper"), label)
    response = get_list_region(client, {"labels": [label.pk]})

    assert clear_all_text(response.content.decode()) == "Clear all"


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__clear_all__hidden_without_filters(client: Client) -> None:
    response = get_list_region(client)

    assert clear_all_text(response.content.decode()) is None


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__list_page__carries_label_state_for_form_submission(client: Client) -> None:
    alpha = label_create("Alpha", Color())
    beta = label_create("Beta", Color())

    labeled = modelfactory.fundingrequest()
    label_attach(labeled, alpha)
    label_attach(labeled, beta)

    response = goto_list_page(client, {"labels": [beta.pk, alpha.pk]})

    assert hidden_values(parse_html(response.content.decode()), "labels") == [
        str(alpha.pk),
        str(beta.pk),
    ]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__list_region__carries_label_state_for_form_submission(client: Client) -> None:
    alpha = label_create("Alpha", Color())
    label_attach(modelfactory.fundingrequest(), alpha)
    response = get_list_region(client, {"labels": [alpha.pk]})

    assert hidden_values(parse_html(response.content.decode()), "labels") == [str(alpha.pk)]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__list_region__omits_label_state_without_label_filter(client: Client) -> None:
    label_create("Alpha", Color())
    response = get_list_region(client)

    assert hidden_values(parse_html(response.content.decode()), "labels") == []


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__empty_state__shown_when_no_match(client: Client) -> None:
    response = get_list_region(client, {"search_term": "definitely-no-such-title-xyz"})

    html = response.content.decode()
    assert "No funding requests match the selected filters." in html


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__sort_by__reorders_entities(client: Client) -> None:
    alpha = modelfactory.fundingrequest(title="AA-alpha request")
    zulu = modelfactory.fundingrequest(title="ZZ-zulu request")
    FundingRequestModel.objects.filter(pk=alpha.pk).update(request_date=date(2024, 1, 1))
    FundingRequestModel.objects.filter(pk=zulu.pk).update(request_date=date(2024, 6, 1))

    default = goto_list_page(client)
    titles = [item.publication_title for item in default.context["entities"]]
    assert titles == ["ZZ-zulu request", "AA-alpha request"]

    alphabetical = goto_list_page(client, {"sort_by": "alphabetical"})
    titles = [item.publication_title for item in alphabetical.context["entities"]]
    assert titles == ["AA-alpha request", "ZZ-zulu request"]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__unparsable_contract_id_filter__narrows_nothing(client: Client) -> None:
    """A hand-typed contract id narrows nothing instead of erroring."""
    modelfactory.fundingrequest(title="Alpha")
    modelfactory.fundingrequest(title="Beta")

    response = goto_list_page(client, {"contract_name": "abc"})

    assert {item.publication_title for item in response.context["entities"]} == {"Alpha", "Beta"}


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__no_results_note_names_the_search_term(client: Client) -> None:
    modelfactory.fundingrequest(title="Alpha")

    response = goto_list_page(client, {"search_term": "Nothing"})

    content = response.content.decode()
    assert "No funding requests match the selected filters." in content
    assert "Clear all filters" in content
    assert 'No results found for "Nothing".' not in content
