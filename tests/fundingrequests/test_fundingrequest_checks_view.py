import pytest
from django.test import Client, override_settings
from django.urls import reverse

from coda import doaj
from coda.apps.blocklist.models import BlockList, JournalBlockReason
from coda.apps.fundingrequests import repository as fundingrequest_repository
from coda.apps.publishers.models import Publisher
from coda.contexts.fundingrequest.services import checks, fundingrequests
from tests import modelfactory
from tests.fundingrequests.wizard.databuilders.article import ArticleRequestDataBuilder
from tests.fundingrequests.wizard.databuilders.monograph import MonographRequestDataBuilder


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__detail_and_review__offer_run_checks_action(client: Client) -> None:
    fr = modelfactory.fundingrequest()
    run_checks_url = reverse("fundingrequests:run_checks", kwargs={"pk": fr.pk})

    for view_name in ("fundingrequests:detail", "fundingrequests:review"):
        response = client.get(reverse(view_name, kwargs={"pk": fr.pk}))

        assert response.status_code == 200
        body = response.content.decode()
        assert run_checks_url in body
        assert 'aria-label="Refresh"' in body
        assert "icon-refresh" in body
        assert "fundingrequest__checks-refresh" in body


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
@override_settings(CODA_CHECKLIST_FACTORY="coda.checks.checkfactory")
def test__run_checks_action__reruns_checks_with_current_blocklist(client: Client) -> None:
    builder = MonographRequestDataBuilder()
    fr_id = fundingrequests.create_fundingrequest(builder.creation_dto())
    publisher = Publisher.objects.get(pk=builder.publication.publisher)

    checkrun_before = checks.get_checkrun(fundingrequest_repository.get_by_id(fr_id))
    assert checkrun_before is not None
    assert any("not on the blocklist" in run.result.message for run in checkrun_before)

    BlockList.objects.get().block_publisher(publisher)

    response = client.post(reverse("fundingrequests:run_checks", kwargs={"pk": fr_id}))

    assert response.status_code == 200
    assert f"Publisher {publisher.name} is on the blocklist" in response.content.decode()

    checkrun_after = checks.get_checkrun(fundingrequest_repository.get_by_id(fr_id))
    assert checkrun_after is not None
    assert any("is on the blocklist" in run.result.message for run in checkrun_after)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
@override_settings(CODA_CHECKLIST_FACTORY="coda.checks.checkfactory")
def test__detail_and_review__show_live_blocklist_without_refresh(
    client: Client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(doaj, "find_journal", lambda issn: None)
    builder = ArticleRequestDataBuilder()
    fr_id = fundingrequests.create_fundingrequest(builder.creation_dto())
    BlockList.objects.get().block_journal(builder.journal, JournalBlockReason.PREDATORY)
    blocked_message = f"Journal &quot;{builder.journal.title}&quot; is on the blocklist"

    for view_name in ("fundingrequests:detail", "fundingrequests:review"):
        response = client.get(reverse(view_name, kwargs={"pk": fr_id}))

        assert response.status_code == 200
        assert blocked_message in response.content.decode()
