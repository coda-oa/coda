import pytest

from coda.domain.publication.links import Doi


def test_can_create_doi() -> None:
    sut = Doi("10.1234/foobar")

    assert str(sut) == "10.1234/foobar"
    assert sut.prefix == "10.1234"
    assert sut.suffix == "foobar"


def test__doi_with_slashes_in_suffix__splits_at_first_slash_only() -> None:
    sut = Doi("10.1234/0000/9485")

    assert sut.prefix == "10.1234"
    assert sut.suffix == "0000/9485"
    assert sut.value() == "10.1234/0000/9485"
    assert sut.url() == "https://doi.org/10.1234/0000/9485"


def test__dois_with_leading_or_trailing_whitespace__get_trimmed() -> None:
    sut = Doi(" 10.1234/foobar ")

    assert str(sut) == "10.1234/foobar"
    assert sut.prefix == "10.1234"
    assert sut.suffix == "foobar"


@pytest.mark.parametrize(
    "invalid_doi",
    ["", " ", "10.1234", "10.1234/", "/foobar"],
)
def test__doi_requires_prefix_and_suffix(invalid_doi: str) -> None:
    with pytest.raises(ValueError):
        Doi(invalid_doi)


@pytest.mark.parametrize(
    "invalid_doi",
    ["11.1234/foobar", "9.1234/foobar", ".1234/foobar", "100.1234/foobar"],
)
def test__doi_prefix_must_start_with_10_point(invalid_doi: str) -> None:
    with pytest.raises(ValueError):
        Doi(invalid_doi)


def test__doi__url__returns_url() -> None:
    sut = Doi("10.1234/foobar")

    assert sut.url() == f"https://doi.org/{sut}"


@pytest.mark.parametrize(
    "value",
    [
        "https://doi.org/10.1234/abc/def",
        "https://dx.doi.org/10.1234/abc/def",
        "https://doi.org/10.1234/abc/def/",
        "https://onlinelibrary.wiley.com/doi/full/10.1234/abc/def",
        "doi:10.1234/abc%2Fdef",
        "urn:doi:10.1234/abc%2Fdef",
        "https://doi.org/10.1234/abc%2Fdef",
    ],
)
def test__doi_with_multi_slash_suffix__is_canonicalised(value: str) -> None:
    sut = Doi(value)

    assert sut.value() == "10.1234/abc/def"
    assert sut.prefix == "10.1234"
    assert sut.suffix == "abc/def"


def test__doi_url__percent_encodes_dot_segments() -> None:
    assert Doi("10.1234/abc/./def").url() == "https://doi.org/10.1234/abc/.%2Fdef"
    assert Doi("10.1234/abc/../def").url() == "https://doi.org/10.1234/abc/..%2Fdef"


def test__doi_from_url__decodes_escaped_suffix_slashes() -> None:
    sut = Doi("https://doi.org/10.1234/abc/.%2Fdef")

    assert sut.value() == "10.1234/abc/./def"
    assert sut.url() == "https://doi.org/10.1234/abc/.%2Fdef"


@pytest.mark.parametrize("protocol", ["https", "http"])
def test__doi_from_url__strips_doi_org_domain(protocol: str) -> None:
    sut = Doi(f"{protocol}://doi.org/10.1234/0000/9485")

    assert sut == Doi("10.1234/0000/9485")


@pytest.mark.parametrize(
    "value",
    [
        "https://doi.org/10.1234/ABC",
        "http://doi.org/10.1234/abc",
        "doi.org/10.1234/abc",
        "//doi.org/10.1234/abc",
        "https://dx.doi.org/10.1234/abc",
        "http://dx.doi.org/10.1234/abc",
        "https://www.doi.org/10.1234/abc",
        "https://hdl.handle.net/10.1234/abc",
        "doi:10.1234/abc",
        "DOI: 10.1234/abc",
        "urn:doi:10.1234/abc",
        "https://doi.org/urn:doi:10.1234/abc",
        "http:/dx.doi.org/10.1234/abc",
        "http//dx.doi.org/10.1234/abc",
        "https://doi.org//10.1234/abc",
        "https://onlinelibrary.wiley.com/doi/10.1234/abc",
        "https://onlinelibrary.wiley.com/doi/full/10.1234/abc",
        "https://onlinelibrary.wiley.com/doi/abs/10.1234/abc",
        "https://onlinelibrary.wiley.com/doi/pdf/10.1234/abc",
        "https://onlinelibrary.wiley.com/doi/epdf/10.1234/abc",
        "https://dl.acm.org/doi/10.1234/abc",
        "https://dl.acm.org/doi/fullhtml/10.1234/abc",
        "https://iopscience.iop.org/article/10.1234/abc",
        "https://www.example.org/chapter/10.1234/abc",
        "https://www.example.org/book/10.1234/abc",
        "https://www.tandfonline.com/doi/full/10.1234/abc",
        "https://doi.org/10.1234/abc/",
        "https://doi.org/10.1234/abc?utm_source=mail",
        "https://doi.org/10.1234/abc#section",
    ],
)
def test__doi_from_common_wrapper__is_canonicalised(value: str) -> None:
    sut = Doi(value)

    assert sut == Doi("10.1234/abc")
    assert sut.value() == "10.1234/abc"


def test__doi_from_url__decodes_all_percent_escapes() -> None:
    sut = Doi("https://doi.org/10.1016/S0140-6736%2897%2991145-3")

    assert sut.value() == "10.1016/s0140-6736(97)91145-3"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://www.degruyter.com/document/doi/10.1515/abc/html", "10.1515/abc"),
        ("https://iopscience.iop.org/article/10.1234/abc/pdf", "10.1234/abc"),
        ("https://www.example.org/book/10.1234/abc/meta", "10.1234/abc"),
        ("https://www.example.org/chapter/10.1234/abc/full", "10.1234/abc"),
        ("https://www.example.org/doi/abs/10.1234/abc/abs", "10.1234/abc"),
    ],
)
def test__publisher_url__trailing_view_is_stripped(value: str, expected: str) -> None:
    assert Doi(value).value() == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://doi.org/10.1234/abc/pdf", "10.1234/abc/pdf"),
        ("https://dx.doi.org/10.1234/abc/html", "10.1234/abc/html"),
        ("10.1234/abc/meta", "10.1234/abc/meta"),
    ],
)
def test__resolver_or_bare_doi__keeps_view_like_suffix(value: str, expected: str) -> None:
    assert Doi(value).value() == expected


def test__short_doi__is_rejected() -> None:
    """A shortDOI cannot be mapped to the long DOI offline, so it is not a DOI value."""
    with pytest.raises(ValueError):
        Doi("10/abcde")
    with pytest.raises(ValueError):
        Doi("https://doi.org/10/abcde")


def test__publisher_url_without_doi__is_rejected() -> None:
    with pytest.raises(ValueError):
        Doi("https://onlinelibrary.wiley.com/doi/full/not-a-doi")


def test__bare_doi_with_doi_path_segment__is_not_rewritten() -> None:
    assert Doi("10.1234/doi/10.5678").value() == "10.1234/doi/10.5678"


def test__dois_are_case_insensitive() -> None:
    first = Doi("10.1234/foobar")
    second = Doi("10.1234/FoObAR")

    assert first == second
    assert first.value() == second.value() == "10.1234/foobar"


def test__doi_with_trailing_slash__strips_slash() -> None:
    sut = Doi("10.1234/1234/")
    expected = Doi("10.1234/1234")

    assert sut == expected
