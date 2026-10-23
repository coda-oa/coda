"""Serve plotly.js from the installed plotly package.

plotly.py ships the minified bundle and ``plotly.offline.get_plotlyjs()``
returns its contents. Serving it from a view keeps the 4.8 MB out of the repo
and out of collectstatic, and guarantees the renderer matches the figure schema
of the installed plotly.py release.
"""

import hashlib
from functools import lru_cache
from typing import cast

import plotly.offline
from django.http import HttpRequest, HttpResponse
from django.utils.cache import patch_response_headers
from django.views.decorators.http import condition, require_GET

CACHE_TIMEOUT = 24 * 60 * 60


@lru_cache(maxsize=1)
def _bundle() -> bytes:
    return cast(bytes, plotly.offline.get_plotlyjs().encode("utf-8"))


@lru_cache(maxsize=1)
def _etag() -> str:
    return hashlib.sha256(_bundle()).hexdigest()


def _etag_for(_request: HttpRequest) -> str:
    return _etag()


@condition(etag_func=_etag_for)
@require_GET
def plotly_js(request: HttpRequest) -> HttpResponse:
    response = HttpResponse(_bundle(), content_type="text/javascript")
    patch_response_headers(response, cache_timeout=CACHE_TIMEOUT)
    return response
