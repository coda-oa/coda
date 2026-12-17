import datetime

from coda.apps.checklist import repository as checklist_repository
from coda.apps.checklist.services import get_checkfactory
from coda.apps.fundingrequests import repository
from coda.checks.checkfactory import CheckFactory
from coda.checks.checklist import Check, ChecklistRun, CheckResult, CheckRun
from coda.domain.fundingrequest import AnyFundingRequest, FundingRequestId


def run_checks(
    fundingrequest_id: FundingRequestId,
    *,
    checkfactory: CheckFactory | None = None,
) -> ChecklistRun:
    """Run all checks for a funding request and save the results."""
    checkfactory = checkfactory or get_checkfactory()
    fr = repository.get_by_id(fundingrequest_id)
    checks = checkfactory.checks_for(type(fr.publication))
    checklistrun = checks.run(fr)  # type: ignore
    checklist_repository.save(checklistrun)
    return checklistrun


def get_checkrun(
    fundingrequest: AnyFundingRequest,
    *,
    checkfactory: CheckFactory | None = None,
) -> ChecklistRun | None:
    """Return the check results to display for a funding request.

    Saved results are the baseline. Expensive checks reuse their saved
    results. Other saved checks are evaluated again against the current
    funding request and database state. The saved timestamp applies to all
    returned results. Returns None when no check run has been saved.
    """
    assert fundingrequest.id is not None
    fundingrequest_id = fundingrequest.id
    checkfactory = checkfactory or get_checkfactory()
    # Load the last saved run. Its results and timestamp are the baseline.
    stored_checkruns = tuple(checklist_repository.get(fundingrequest_id, checkfactory))
    if not stored_checkruns:
        return None

    timestamp = stored_checkruns[0].timestamp
    live_checks = {
        type(check): check
        for check in checkfactory.checks_for(type(fundingrequest.publication)).checks
        if not check.expensive
    }

    checkruns = []
    for checkrun in stored_checkruns:
        live_check = live_checks.get(type(checkrun.check))
        if live_check is None:
            checkruns.append(checkrun)
        else:
            checkruns.append(_run_check(live_check, fundingrequest, timestamp, fundingrequest_id))

    return ChecklistRun(fundingrequest_id, timestamp=timestamp, checkruns=checkruns)


def _run_check(
    check: Check,
    fundingrequest: AnyFundingRequest,
    timestamp: datetime.datetime,
    fundingrequest_id: FundingRequestId,
) -> CheckRun:
    result: CheckResult = check(fundingrequest)  # type: ignore
    return CheckRun(check, timestamp, result, fundingrequest_id)
