from django.http import QueryDict

from coda.apps.common.query import merge_query_params


def test__merge_query_params__overrides_existing_key() -> None:
    source = QueryDict("status=pending&status=open&query=foo")

    merged = merge_query_params(source, status="paid")

    assert merged.getlist("status") == ["paid"]
    assert merged["query"] == "foo"


def test__merge_query_params__preserves_other_multi_value_keys() -> None:
    source = QueryDict("status=pending&status=open&query=foo")

    merged = merge_query_params(source, page=2)

    assert merged.getlist("status") == ["pending", "open"]
    assert merged["page"] == "2"


def test__merge_query_params__drops_empty_values() -> None:
    source = QueryDict("query=foo&blank=&whitespace=+")

    merged = merge_query_params(source, page=2)

    assert merged["query"] == "foo"
    assert merged["page"] == "2"
    assert "blank" not in merged
    assert merged["whitespace"] == " "


def test__merge_query_params__coerces_non_string_updates() -> None:
    merged = merge_query_params(QueryDict("page=1"), page=2)

    assert merged["page"] == "2"


def test__merge_query_params__does_not_mutate_source() -> None:
    source = QueryDict("query=foo&labels=1")

    merge_query_params(source, labels=2, page=3)

    assert source["query"] == "foo"
    assert source.getlist("labels") == ["1"]
    assert "page" not in source
