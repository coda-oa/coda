from typing import Any

from django.http import HttpRequest
from django.template import Library

from coda.apps.common.query import merge_query_params

register = Library()


@register.simple_tag(takes_context=True)
def param_replace(context: dict[str, Any], **kwargs: Any) -> str:
    """
    Adds keyword arguments to the current page's GET parameters.
    Based on https://www.caktusgroup.com/blog/2018/10/18/filtering-and-pagination-django/
    """
    request: HttpRequest = context["request"]
    return merge_query_params(request.GET, **kwargs).urlencode()
