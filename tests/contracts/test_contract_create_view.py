import datetime
from collections.abc import Iterable

import pytest
from django.contrib.messages import get_messages
from django.test import Client
from django.urls import reverse

from coda.apps.contracts import repository
from coda.apps.contracts.forms import ContractForm, EntityFormset
from coda.apps.htmx_components.converters import to_htmx_formset_data
from coda.domain.contract import Contract, PublisherId
from coda.domain.date import DateRange
from coda.domain.publication import JournalId
from coda.domain.string import NonEmptyStr
from tests import modelfactory
from tests.contracts.test_contract_repository import (
    assert_contract_eq,
    make_contract,
    make_journals,
    make_publishers,
)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_contract_view__url_in_context_maps_to_create_contract_view(client: Client) -> None:
    expected_url = reverse("contracts:create")
    response = client.get(expected_url)
    assert response.context["url"] == expected_url


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__update_contract_view__url_in_context_maps_to_update_contract_view(client: Client) -> None:
    publishers = make_publishers()
    journals = make_journals(publishers)
    contract = make_contract(publishers, journals)
    contract.id = repository.create(contract)

    expected_url = reverse("contracts:update", kwargs={"pk": contract.id})
    response = client.get(expected_url)
    assert response.context["url"] == expected_url


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_contract_view__can_create_contract(client: Client) -> None:
    publishers = make_publishers()
    journals = make_journals(publishers)
    expected = make_contract(publishers, journals)

    publisher_form_data = to_htmx_formset_data(entity_form_data(publishers), prefix="publishers")
    journal_form_data = to_htmx_formset_data(entity_form_data(journals), prefix="journals")
    data = contract_form_data(expected) | publisher_form_data | journal_form_data

    client.post(reverse("contracts:create"), data)

    actual = repository.first()
    assert actual is not None
    assert_contract_eq(actual, expected)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__given_saved_contract__update_contract_view__updates_contract(client: Client) -> None:
    contract = make_contract(make_publishers(), make_journals(make_publishers()))
    contract_id = repository.create(contract)

    expected = Contract(
        id=contract_id,
        name=NonEmptyStr("Updated"),
        publishers=tuple(make_publishers()),
        journals=tuple(make_journals(make_publishers())),
        period=DateRange(start=datetime.date(2025, 1, 1), end=datetime.date(2025, 12, 31)),
    )

    data = (
        contract_form_data(expected)
        | to_htmx_formset_data(entity_form_data(expected.publishers), prefix="publishers")
        | to_htmx_formset_data(entity_form_data(expected.journals), prefix="journals")
    )

    client.post(reverse("contracts:update", kwargs={"pk": contract_id}), data)

    actual = repository.get_by_id(contract_id)
    assert_contract_eq(actual, expected)
    assert len(repository.all()) == 1


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_contract_view__without_dates__creates_contract_with_unbounded_period(
    client: Client,
) -> None:
    publishers = make_publishers()
    journals = make_journals(publishers)
    contract = make_contract(publishers, journals)

    data = (
        contract_form_data(contract)
        | {"start_date": "", "end_date": ""}
        | to_htmx_formset_data(entity_form_data(publishers), prefix="publishers")
        | to_htmx_formset_data(entity_form_data(journals), prefix="journals")
    )

    response = client.post(reverse("contracts:create"), data)

    assert response.status_code == 302
    actual = repository.first()
    assert actual is not None
    assert actual.period.is_unbounded()


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_contract_view__with_only_start_date__creates_contract_with_open_ended_period(
    client: Client,
) -> None:
    publishers = make_publishers()
    journals = make_journals(publishers)
    contract = make_contract(publishers, journals)

    data = (
        contract_form_data(contract)
        | {"start_date": "2025-01-01", "end_date": ""}
        | to_htmx_formset_data(entity_form_data(publishers), prefix="publishers")
        | to_htmx_formset_data(entity_form_data(journals), prefix="journals")
    )

    response = client.post(reverse("contracts:create"), data)

    assert response.status_code == 302
    actual = repository.first()
    assert actual is not None
    assert actual.period == DateRange(start=datetime.date(2025, 1, 1), end=datetime.date.max)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__given_saved_contract__update_contract_view__without_dates__makes_period_unbounded(
    client: Client,
) -> None:
    contract = make_contract(make_publishers(), make_journals(make_publishers()))
    contract_id = repository.create(contract)

    data = (
        contract_form_data(contract)
        | {"start_date": "", "end_date": ""}
        | to_htmx_formset_data(entity_form_data(contract.publishers), prefix="publishers")
        | to_htmx_formset_data(entity_form_data(contract.journals), prefix="journals")
    )

    response = client.post(reverse("contracts:update", kwargs={"pk": contract_id}), data)

    assert response.status_code == 302
    assert repository.get_by_id(contract_id).period.is_unbounded()


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__given_saved_contract__goto_update_contract_view__shows_contract(client: Client) -> None:
    contract = make_contract(make_publishers(), make_journals(make_publishers()))
    contract_id = repository.create(contract)

    response = client.get(reverse("contracts:update", kwargs={"pk": contract_id}))

    contract_form: ContractForm = response.context["contract_form"]
    contract_form.full_clean()
    assert contract_form.get_name() == contract.name
    assert contract_form.get_period() == contract.period

    publisher_formset: EntityFormset = response.context["publisher_formset"]
    publisher_formset.full_clean()
    assert publisher_formset.entity_ids() == list(contract.publishers)

    journal_formset: EntityFormset = response.context["journal_formset"]
    journal_formset.full_clean()
    assert journal_formset.entity_ids() == list(contract.journals)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__selected_entity_name__renders_as_text_with_a_hidden_input(client: Client) -> None:
    publisher = modelfactory.publisher(name="Plain Text Publisher")
    contract = modelfactory.contract()
    contract.publishers.add(publisher)

    content = client.get(reverse("contracts:update", kwargs={"pk": contract.pk})).content.decode()

    assert 'id="publishers-formset"' in content
    assert f'<input type="hidden" name="publishers-form-1-name" value="{publisher.name}"' in content
    assert f"<td>{publisher.name}</td>" in content
    assert 'type="text" name="publishers-form-1-name"' not in content


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__add_already_selected_publisher__does_not_add_a_duplicate_row(client: Client) -> None:
    publisher = modelfactory.publisher(name="Existing Publisher")
    data = {
        "form_action_add": "add_form",
        "prefix": "publishers",
        "mode": "inline",
        "initial-entity_id": str(publisher.pk),
        "initial-name": publisher.name,
        "publishers-total_forms": "1",
        "publishers-form-1-entity_id": str(publisher.pk),
        "publishers-form-1-name": publisher.name,
    }

    response = client.post(reverse("contracts:entity-formset"), data)

    content = response.content.decode()
    assert "publishers-form-1-entity_id" in content
    assert "publishers-form-2-entity_id" not in content


def contract_form_data(contract: Contract) -> dict[str, str]:
    return {
        "name": contract.name,
        "start_date": contract.period.start.isoformat(),
        "end_date": contract.period.end.isoformat(),
        "publication_billing": contract.publication_billing.value,
    }


def entity_form_data(entities: Iterable[PublisherId] | Iterable[JournalId]) -> list[dict[str, str]]:
    return [{"entity_id": str(id)} for id in entities]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__contract_list_view__multi_word_search__each_word_matches_independently(
    client: Client,
) -> None:
    contract = modelfactory.contract()
    contract.name = "Alpha Beta Gamma"
    contract.save()

    response = client.get(reverse("contracts:list"), {"query": "Alpha Gamma"})

    assert response.status_code == 200
    assert "Alpha Beta Gamma" in response.content.decode()


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__create_contract__redirects_to_detail_and_flashes_success(client: Client) -> None:
    publishers = make_publishers()
    journals = make_journals(publishers)
    contract = make_contract(publishers, journals)

    data = (
        contract_form_data(contract)
        | to_htmx_formset_data(entity_form_data(publishers), prefix="publishers")
        | to_htmx_formset_data(entity_form_data(journals), prefix="journals")
    )
    response = client.post(reverse("contracts:create"), data)

    actual = repository.first()
    assert actual is not None
    assert response.status_code == 302
    assert response["Location"] == reverse("contracts:detail", kwargs={"pk": actual.id})
    assert [str(m) for m in get_messages(response.wsgi_request)] == [
        "Contract created successfully."
    ]


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__update_contract__redirects_to_detail_and_flashes_named_success(
    client: Client,
) -> None:
    publishers = make_publishers()
    journals = make_journals(publishers)
    contract = make_contract(publishers, journals)
    contract_id = repository.create(contract)

    data = (
        contract_form_data(contract)
        | {"name": "Renamed Contract"}
        | to_htmx_formset_data(entity_form_data(publishers), prefix="publishers")
        | to_htmx_formset_data(entity_form_data(journals), prefix="journals")
    )
    response = client.post(reverse("contracts:update", kwargs={"pk": contract_id}), data)

    assert response.status_code == 302
    assert response["Location"] == reverse("contracts:detail", kwargs={"pk": contract_id})
    assert [str(m) for m in get_messages(response.wsgi_request)] == [
        "Contract 'Renamed Contract' updated successfully."
    ]
