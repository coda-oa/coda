import datetime
from dataclasses import dataclass, field
from typing import Any

import pytest
from django.template.loader import render_to_string

from coda.checks.checklist import (
    CheckFailed,
    ChecklistRun,
    CheckResult,
    CheckRun,
    CheckSuccessful,
    CheckWarning,
)
from coda.domain.fundingrequest import FundingRequest, FundingRequestId, TPublication


@dataclass
class CheckStub:
    name: str = "Blocklist Check"
    description: str = "Check if a publisher or journal is on the blocklist."
    params: dict[str, Any] = field(default_factory=dict)
    expensive: bool = False

    def __call__(self, fundingrequest: FundingRequest[TPublication]) -> CheckResult:
        raise NotImplementedError


def render_checkrun(result: CheckResult) -> str:
    now = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
    fundingrequest_id = FundingRequestId(1)
    run = ChecklistRun(
        fundingrequest_id,
        now,
        [CheckRun(CheckStub(), now, result, fundingrequest_id)],
    )
    return render_to_string("fundingrequests/partials/checkrun.html", {"checks": run})


@pytest.mark.parametrize("result_type", [CheckFailed, CheckWarning, CheckSuccessful])
def test__checkrun_template__message_with_html__renders_escaped(
    result_type: type[CheckFailed] | type[CheckWarning] | type[CheckSuccessful],
) -> None:
    message = 'Journal "XSSQA <img src=x onerror="document.title=\'XSSQA\'">" is on the blocklist'
    html = render_checkrun(result_type(message=message))

    assert "<img" not in html
    assert "&lt;img" in html


def test__checkrun_template__plain_url_message__renders_as_link() -> None:
    html = render_checkrun(CheckSuccessful(message="https://doaj.org/toc/1234-5678"))

    assert '<a href="https://doaj.org/toc/1234-5678"' in html
