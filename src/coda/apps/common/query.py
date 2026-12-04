"""Small query-string helpers shared by views and template tags."""

from typing import Any

from django.http import QueryDict


def merge_query_params(source: QueryDict, **updates: Any) -> QueryDict:
    query = source.copy()
    for key, value in updates.items():
        query[key] = str(value)
    for key in [key for key, value in query.items() if not value]:
        del query[key]
    return query
