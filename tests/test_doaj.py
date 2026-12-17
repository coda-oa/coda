from dataclasses import replace

import pytest
from django.core.cache import cache

from coda import doaj
from coda.doaj import DoajListedJournal, HasApc
from coda.domain.issn import Issn
from coda.domain.money import Currency, Money

# Data taken from https://doaj.org/toc/1932-6203
# The APC price changes regularly, so only its occurrence is asserted,
# never the exact amount.

DOAJ_LISTED_ISSN = Issn("1932-6203")
EXPECTED_JOURNAL = DoajListedJournal(
    title="PLoS ONE",
    publisher="Public Library of Science (PLoS)",
    issn=DOAJ_LISTED_ISSN,
    apc=HasApc(price=Money(0, Currency.USD)),
    doaj_url="https://doaj.org/toc/1932-6203",
)


class _FakeResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict[str, object]:
        return self._payload


def test__doaj__find_journal__caches_positive_result(monkeypatch: pytest.MonkeyPatch) -> None:
    issn = Issn("1234-5679")
    cache.delete(f"doaj_journal:{issn}")
    calls = 0

    def fake_get(url: str) -> _FakeResponse:
        nonlocal calls
        calls += 1
        return _FakeResponse(
            {
                "results": [
                    {
                        "bibjson": {
                            "title": "Cached Journal",
                            "publisher": {"name": "Cached Publisher"},
                            "eissn": str(issn),
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(doaj.httpx2, "get", fake_get)

    first = doaj.find_journal(issn)
    second = doaj.find_journal(issn)

    assert first == second
    assert first is not None
    assert first.title == "Cached Journal"
    assert calls == 1


def test__doaj__find_journal__caches_missing_journal(monkeypatch: pytest.MonkeyPatch) -> None:
    issn = Issn("1234-5679")
    cache.delete(f"doaj_journal:{issn}")
    calls = 0

    def fake_get(url: str) -> _FakeResponse:
        nonlocal calls
        calls += 1
        return _FakeResponse({"results": []})

    monkeypatch.setattr(doaj.httpx2, "get", fake_get)

    assert doaj.find_journal(issn) is None
    assert doaj.find_journal(issn) is None
    assert calls == 1


@pytest.mark.external
def test__doaj__searching_for_listed_issn__returns_journal() -> None:
    journal = doaj.find_journal(DOAJ_LISTED_ISSN)

    assert journal is not None
    assert journal == replace(EXPECTED_JOURNAL, apc=journal.apc)
    assert isinstance(journal.apc, HasApc)
    assert journal.apc.price.currency == Currency.USD
    assert journal.apc.price.amount > 0
