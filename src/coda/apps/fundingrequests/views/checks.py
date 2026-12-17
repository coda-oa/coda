from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from coda.apps.fundingrequests.models import FundingRequest
from coda.contexts.fundingrequest.services import checks
from coda.domain.fundingrequest import FundingRequestId


@login_required
@require_POST
def run_checks(request: HttpRequest, pk: int) -> HttpResponse:
    get_object_or_404(FundingRequest, pk=pk)
    checkrun = checks.run_checks(FundingRequestId(pk))
    return render(request, "fundingrequests/partials/checkrun.html", {"checks": checkrun})
