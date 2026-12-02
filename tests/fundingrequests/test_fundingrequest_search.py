import datetime
from typing import Any, cast

import pytest
from django.template import RequestContext
from django.template.response import TemplateResponse
from django.test import Client
from django.urls import reverse

from coda.apps.contracts import repository as contract_repository
from coda.apps.fundingrequests import repository
from coda.apps.fundingrequests.models import FundingRequest as FundingRequestModel
from coda.contexts.fundingrequest.services.labels import label_attach, label_create
from coda.domain.color import Color
from coda.domain.author import Role
from coda.domain.contract import ContractYear
from coda.domain.date import DateRange
from coda.domain.fundingrequest import AnyFundingRequest, FundingRequestId, Review
from coda.domain.fundingrequest.fundingrequest import FundingOrganizationId
from coda.domain.fundingrequest.identity import PublicFundingRequestId
from coda.domain.fundingrequest.review import ReviewResult
from coda.domain.money import Currency, Money
from coda.domain.publication import Authors, JournalId
from coda.domain.string import NonEmptyStr
from tests import domainfactory, modelfactory


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_for_funding_requests__shows_all_funding_requests(client: Client) -> None:
    requests = {modelfactory.fundingrequest(), modelfactory.fundingrequest()}

    response = search_fundingrequests(client)

    assert_contains(response.context, requests)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(
    "search_term",
    ["", "   ", "\t"],
)
def test__search__empty_or_whitespace_search_term__shows_all_funding_requests(
    client: Client, search_term: str
) -> None:
    requests = {modelfactory.fundingrequest(), modelfactory.fundingrequest()}

    response = search_fundingrequests(client, {"search_term": search_term})

    assert_contains(response.context, requests)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_for_funding_requests_by_title__shows_only_matching_funding_requests(
    client: Client,
) -> None:
    title = "The Search Term"
    matching_request = modelfactory.fundingrequest(title)

    _ = modelfactory.fundingrequest("No match")

    response = search_fundingrequests(client, by_title(title))

    assert_contains(response.context, {matching_request})


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(
    ("search_term",),
    [
        ("  The Search",),
        ("The Search  ",),
        ("  The Search  ",),
    ],
)
def test__searching_for_funding_requests_by_title__leading_or_trailing_whitespace__still_found(
    client: Client, search_term: str
) -> None:
    matching_request = modelfactory.fundingrequest("The Search Term")

    _ = modelfactory.fundingrequest("No match")

    response = search_fundingrequests(client, {"search_term": search_term})

    assert_contains(response.context, {matching_request})


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_funding_request_by_author__shows_only_matching_funding_requests(
    client: Client,
) -> None:
    matching_author = domainfactory.author()
    matching_request = modelfactory.fundingrequest(authors=Authors([matching_author]))

    non_matching_author = domainfactory.author()
    non_matching_author.name = NonEmptyStr("Not the submitter")
    _ = modelfactory.fundingrequest("No match", authors=Authors([non_matching_author]))

    response = search_fundingrequests(client, by_submitter(matching_author.name))

    assert_contains(response.context, {matching_request})


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_funding_request_by_author_with_multi_word_search__each_word_matches_via_icontains(
    client: Client,
) -> None:
    matching_author = domainfactory.author()
    matching_author.name = NonEmptyStr("Olivia Mastermeier")
    matching_request = modelfactory.fundingrequest(authors=Authors([matching_author]))

    _ = modelfactory.fundingrequest("No match")

    response = search_fundingrequests(client, {"search_term": "Liv Meier"})

    assert_contains(response.context, {matching_request})


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_funding_request_by_multiple_authors__matches_requests_with_all(
    client: Client,
) -> None:
    first_author = domainfactory.author(role=Role.SUBMITTER)
    first_author.name = NonEmptyStr("Coauthor Alpha")
    second_author = domainfactory.author(role=Role.CO_AUTHOR)
    second_author.name = NonEmptyStr("Coauthor Beta")
    matching_request = modelfactory.fundingrequest(authors=Authors([first_author, second_author]))

    only_first_author = domainfactory.author(role=Role.CO_AUTHOR)
    only_first_author.name = NonEmptyStr("Coauthor Alpha")
    _ = modelfactory.fundingrequest(authors=Authors([only_first_author]))

    response = search_fundingrequests(
        client,
        {"search_term": f'author:"{first_author.name}" author:"{second_author.name}"'},
    )

    assert_contains(response.context, {matching_request})


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_by_quoted_author_phrase__does_not_match_across_author_rows(
    client: Client,
) -> None:
    first_author = domainfactory.author(role=Role.SUBMITTER)
    first_author.name = NonEmptyStr("Phrase First")
    second_author = domainfactory.author(role=Role.CO_AUTHOR)
    second_author.name = NonEmptyStr("Phrase Second")
    matching_request = modelfactory.fundingrequest(authors=Authors([first_author, second_author]))

    phrase_response = search_fundingrequests(
        client, {"search_term": 'author:"Phrase First Phrase Second"'}
    )
    assert phrase_response.context["entities"] == []

    single_author_response = search_fundingrequests(
        client, {"search_term": 'author:"Phrase First"'}
    )
    assert_contains(single_author_response.context, {matching_request})


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_with_invalid_search_type__shows_all_funding_requests(client: Client) -> None:
    requests = {modelfactory.fundingrequest(), modelfactory.fundingrequest()}

    response = search_fundingrequests(client, {"search_type": "invalid"})

    assert_contains(response.context, requests)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_for_funding_requests_by_label__shows_only_matching_funding_requests(
    client: Client,
) -> None:
    matching_request = modelfactory.fundingrequest()
    first = label_create("The Label", Color())
    label_attach(matching_request, first)
    second = label_create("Another Label", Color())
    label_attach(matching_request, second)

    _ = modelfactory.fundingrequest("No match")

    response = search_fundingrequests(client, {"labels": [first.pk, second.pk]})

    assert_contains(response.context, {matching_request})


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_for_funding_requests_by_process_state__shows_only_matching_funding_requests(
    client: Client,
) -> None:
    approved_request = modelfactory.fundingrequest()
    approved_request_id = FundingRequestId(approved_request.pk)
    repository.save_review(
        Review(approved_request_id).update_review(ReviewResult.Approved, Money(100, Currency.EUR))
    )

    rejected_request = modelfactory.fundingrequest()
    rejected_request_id = FundingRequestId(rejected_request.pk)
    repository.save_review(Review(rejected_request_id).update_review(ReviewResult.Rejected))

    in_progress_request = modelfactory.fundingrequest()  # noqa: F841

    query = {"processing_status": [ReviewResult.Approved.value, ReviewResult.Rejected.value]}
    response = search_fundingrequests(client, query)

    assert_contains(response.context, {approved_request, rejected_request})


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_for_funding_requests_by_date__shows_matching_funding_requests(
    client: Client,
) -> None:
    journal_id = JournalId(modelfactory.journal().pk)
    funding_org_id = FundingOrganizationId(modelfactory.funding_organization().pk)
    request_date = datetime.date(2023, 10, 1)
    request_id = PublicFundingRequestId.create(request_date)

    matching_request = domainfactory.fundingrequest(
        journal_id=journal_id,
        request_id=request_id,
        funding_org_id=funding_org_id,
    )
    matching_request.id = repository.create(matching_request)

    query = {"start_date": request_date.isoformat(), "end_date": request_date.isoformat()}
    response = search_fundingrequests(client, query)

    requests: set[AnyFundingRequest] = {matching_request}
    assert_contains(response.context, requests)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_for_funding_requests_by_payment_method__shows_matching_funding_requests(
    client: Client,
) -> None:
    matching_request = modelfactory.fundingrequest()
    matching_request.payment_method = "direct"
    matching_request.save()

    non_matching_request = modelfactory.fundingrequest()
    non_matching_request.payment_method = "reimbursement"
    non_matching_request.save()

    query = {"payment_methods": ["direct"]}
    response = search_fundingrequests(
        client,
        query,
    )

    assert_contains(response.context, {matching_request})


def search_fundingrequests(client: Client, query: dict[str, Any] | None = None) -> TemplateResponse:
    return cast(TemplateResponse, client.get(reverse("fundingrequests:list"), data=query))


def by_title(title: str) -> dict[str, str]:
    return {"search_type": "title", "search_term": title}


def by_submitter(submitter: str) -> dict[str, str]:
    return {"search_type": "author", "search_term": submitter}


def assert_contains(
    context: RequestContext, requests: set[FundingRequestModel] | set[AnyFundingRequest]
) -> None:
    ids = [viewmodel.id for viewmodel in context["entities"]]
    assert len(ids) == len(requests)
    assert all(request.id in ids for request in requests)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_for_funding_requests_by_invalid_contract_years__shows_only_matching(
    client: Client,
) -> None:
    """Filter shows only requests with contract years outside contract period."""
    journal_id = JournalId(modelfactory.journal().pk)
    funding_org_id = FundingOrganizationId(modelfactory.funding_organization().pk)
    contract = domainfactory.contract(
        period=DateRange.create(start=datetime.date(2023, 1, 1), end=datetime.date(2025, 12, 31))
    )
    contract.id = contract_repository.create(contract)

    invalid_contract_year = ContractYear(year=2026, contract=contract)
    pub_with_invalid = domainfactory.publication(journal_id, contracts=(invalid_contract_year,))

    request_with_invalid = domainfactory.fundingrequest(funding_org_id=funding_org_id)
    request_with_invalid.publication = pub_with_invalid
    request_with_invalid.id = repository.create(request_with_invalid)

    valid_contract_year = contract.in_year(2024)
    pub_with_valid = domainfactory.publication(journal_id, contracts=(valid_contract_year,))

    request_with_valid = domainfactory.fundingrequest(funding_org_id=funding_org_id)
    request_with_valid.publication = pub_with_valid
    request_with_valid.id = repository.create(request_with_valid)

    request_without_contract = domainfactory.fundingrequest(
        journal_id=journal_id, funding_org_id=funding_org_id
    )
    request_without_contract.id = repository.create(request_without_contract)

    query = {"invalid_contract_years": "on"}
    response = search_fundingrequests(client, query)

    expected: set[AnyFundingRequest] = {request_with_invalid}
    assert_contains(response.context, expected)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_for_funding_requests_by_publications_publication_state__shows_matching_funding_requests(
    client: Client,
) -> None:
    matching_request = modelfactory.fundingrequest()
    matching_request.publication.publication_state = "Published"
    matching_request.publication.online_publication_date = datetime.date(2023, 1, 1)
    matching_request.publication.save()

    non_matching_request = modelfactory.fundingrequest()
    non_matching_request.publication.publication_state = "Rejected"
    non_matching_request.publication.save()

    query = {"publication_states": ["Published"]}
    response = search_fundingrequests(client, query)

    assert_contains(response.context, {matching_request})


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize("contract_year", ["abc", "20.5"])
def test__bad_contract_year_param__is_ignored_by_filter(client: Client, contract_year: str) -> None:
    requests = {modelfactory.fundingrequest(), modelfactory.fundingrequest()}

    response = search_fundingrequests(client, {"contract_year": contract_year})

    assert response.status_code == 200
    assert_contains(response.context, requests)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(
    ("param", "value"),
    [
        ("processing_status", "zzz"),
        ("payment_status", "bogus"),
        ("payment_methods", "bogus"),
        ("open_access_type", "bogus"),
        ("publication_type", "bogus"),
    ],
)
def test__unparsable_filter_param__is_ignored_by_filter(
    client: Client, param: str, value: str
) -> None:
    """A value the filter cannot parse narrows nothing instead of failing the request."""
    requests = {modelfactory.fundingrequest(), modelfactory.fundingrequest()}

    response = search_fundingrequests(client, {param: value})

    assert response.status_code == 200
    assert_contains(response.context, requests)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__list_view__search_helper__lists_field_aliases(client: Client) -> None:
    response = search_fundingrequests(client)

    assert "author, title, journal, publisher, doi, eissn" in response.content.decode()


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_with_doi_prefix__matches_only_doi_typed_links(client: Client) -> None:
    """The doi: prefix must only match links of type DOI, not other link types.

    Every factory publication carries a Doi("10.1234/5678") and an
    Isbn("9783608961157") link, so the same value on a non-DOI link must not match.
    """
    requests = {modelfactory.fundingrequest(), modelfactory.fundingrequest()}

    # Positive: the DOI value matches under the doi: prefix.
    doi_response = search_fundingrequests(client, {"search_term": "doi:10.1234/5678"})
    assert_contains(doi_response.context, requests)

    # Negative: the ISBN value does not match under the doi: prefix, even though
    # a generic search for the same value would find it.
    isbn_response = search_fundingrequests(client, {"search_term": "doi:9783608961157"})
    assert_contains(isbn_response.context, set())

    generic_response = search_fundingrequests(client, {"search_term": "9783608961157"})
    assert_contains(generic_response.context, requests)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(
    "search_term",
    [
        "doi:10.1234/5678",
        "doi:https://doi.org/10.1234/5678",
        "doi:http://doi.org/10.1234/5678",
        "doi:https://dx.doi.org/10.1234/5678",
        "doi:https://www.doi.org/10.1234/5678",
        "doi:10.1234/5678/",
    ],
)
def test__searching_with_doi__matches_bare_and_resolver_url_forms(
    client: Client, search_term: str
) -> None:
    """Stored DOIs are canonicalised, so pasted resolver URLs must match too."""
    requests = {modelfactory.fundingrequest(), modelfactory.fundingrequest()}

    response = search_fundingrequests(client, {"search_term": search_term})

    assert_contains(response.context, requests)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_with_whitespace_only_doi_value__matches_nothing(client: Client) -> None:
    _ = modelfactory.fundingrequest()

    response = search_fundingrequests(client, {"search_term": 'doi:" "'})

    assert response.status_code == 200
    assert_contains(response.context, set())


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
@pytest.mark.parametrize(
    "search_term",
    [
        "10.1234/5678",
        "https://dx.doi.org/10.1234/5678",
        "https://www.doi.org/10.1234/5678",
        "https://hdl.handle.net/10.1234/5678",
        "https://onlinelibrary.wiley.com/doi/full/10.1234/5678",
    ],
)
def test__searching_with_unprefixed_doi__matches_doi_links(
    client: Client, search_term: str
) -> None:
    requests = {modelfactory.fundingrequest(), modelfactory.fundingrequest()}

    response = search_fundingrequests(client, {"search_term": search_term})

    assert_contains(response.context, requests)


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_with_unprefixed_doi_token__is_scoped_to_doi_links(client: Client) -> None:
    """A DOI-shaped title token stops matching generically once detection is on."""
    _ = modelfactory.fundingrequest("10.9999/xyz")

    response = search_fundingrequests(client, {"search_term": "10.9999/xyz"})

    assert_contains(response.context, set())


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_with_unprefixed_eissn__matches_its_journal(client: Client) -> None:
    matching = modelfactory.fundingrequest()
    journal = matching.publication.article_journal
    assert journal is not None
    # Same E-ISSN text in an unrelated title: only the scoped DOI/EISSN search may
    # ignore this row, so the test fails if detection is removed.
    _ = modelfactory.fundingrequest(journal.eissn)

    response = search_fundingrequests(client, {"search_term": journal.eissn})

    assert_contains(response.context, {matching})


@pytest.mark.django_db
@pytest.mark.usefixtures("logged_in")
def test__searching_with_eissn_prefix__matches_its_journal(client: Client) -> None:
    matching = modelfactory.fundingrequest()
    _ = modelfactory.fundingrequest()
    journal = matching.publication.article_journal
    assert journal is not None

    response = search_fundingrequests(client, {"search_term": f"eissn:{journal.eissn}"})

    assert_contains(response.context, {matching})
