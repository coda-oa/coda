from datetime import date
from decimal import Decimal
from typing import Any, cast

from django.http import HttpResponse
from django.test import Client
from django.urls import reverse

import opencost
from coda.apps.authors.models import Author
from coda.apps.contracts.models import Contract, ContractLink, ContractLinkType
from coda.apps.institutions.models import Institution, InstitutionLink, InstitutionLinkType
from coda.apps.invoices.models import Creditor, Invoice, Position
from coda.apps.opencost.models import OpenCostReport
from coda.apps.opencost.report_service import generate_report
from coda.apps.preferences.models import GlobalPreferences
from coda.apps.publications.models import Publication
from opencost import Data
from tests import modelfactory


def create_creditor(name: str = "Test Creditor") -> Creditor:
    return Creditor.objects.create(name=name)


def create_invoice(
    creditor: Creditor | None = None,
    invoice_date: date = date(2024, 6, 1),
    number: str = "INV-2024-001",
    status: str = "paid",
) -> Invoice:
    if creditor is None:
        creditor = create_creditor()

    return Invoice.objects.create(
        creditor=creditor,
        date=invoice_date,
        number=number,
        status=status,
    )


def create_position(
    invoice: Invoice,
    publication: Publication | None = None,
    contract: Contract | None = None,
    description: str = "APC for test article",
    cost_amount: Decimal = Decimal("1500.00"),
    cost_currency: str = "EUR",
    cost_type: str = "gold-oa",
    tax_rate: Decimal = Decimal("0.19"),
    contract_year: int | None = None,
) -> Position:
    return Position.objects.create(
        invoice=invoice,
        publication=publication,
        contract=contract,
        contract_year=contract_year,
        description=description,
        cost_amount=cost_amount,
        cost_currency=cost_currency,
        cost_type=cost_type,
        tax_rate=tax_rate,
    )


def create_publication_with_invoice(
    publication: Publication,
    invoice_date: date = date(2024, 6, 1),
    invoice_number: str = "INV-2024-001",
    creditor_name: str = "Test Creditor",
    cost_amount: Decimal = Decimal("1500.00"),
    cost_currency: str = "EUR",
    cost_type: str = "gold-oa",
    tax_rate: Decimal = Decimal("0.19"),
) -> tuple[Invoice, Position]:
    creditor = create_creditor(name=creditor_name)
    invoice = create_invoice(
        creditor=creditor,
        invoice_date=invoice_date,
        number=invoice_number,
    )
    position = create_position(
        invoice=invoice,
        publication=publication,
        cost_amount=cost_amount,
        cost_currency=cost_currency,
        cost_type=cost_type,
        tax_rate=tax_rate,
    )
    return invoice, position


def create_opencost_report(
    title: str = "Test OpenCost Report 2024",
    period_start: date = date(2024, 1, 1),
    period_end: date = date(2024, 12, 31),
) -> OpenCostReport:
    """Generate the report the test's own CODA records make up.

    Nothing is created here beyond the report itself: the items are whatever publications,
    contracts and invoices the test has already put in the database, and the period fixes only
    the report's dates and the ``invoices_period`` block of a contract's cost data.
    """
    _ensure_home_institution()

    filters = {
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
    }
    return generate_report(
        title=title,
        filters=filters,
    )


def stored_document(report: OpenCostReport) -> Data:
    """The report's stored document, read back through the parser the download serves."""
    assert report.xml_content, "the report stored no document to read"
    return opencost.from_xml(report.xml_content)


def create_institution_with_identifiers(
    name: str = "Test Institution",
    ror: str | None = None,
    isni: str | None = None,
    ringgold: str | None = None,
    parent: Institution | None = None,
) -> Institution:
    """Create an institution with optional ROR, ISNI, and Ringgold identifiers."""
    institution = Institution.objects.create(name=name, parent=parent)

    if ror:
        ror_type, _ = InstitutionLinkType.objects.get_or_create(name="ROR")
        InstitutionLink.objects.create(institution=institution, type=ror_type, value=ror)

    if isni:
        isni_type, _ = InstitutionLinkType.objects.get_or_create(name="ISNI")
        InstitutionLink.objects.create(institution=institution, type=isni_type, value=isni)

    if ringgold:
        ringgold_type, _ = InstitutionLinkType.objects.get_or_create(name="Ringgold")
        InstitutionLink.objects.create(institution=institution, type=ringgold_type, value=ringgold)

    return institution


def create_corresponding_author(
    publication: Publication,
    name: str = "Test Author",
    email: str = "test@example.com",
    affiliation: Institution | None = None,
) -> Author:
    """Create a corresponding author for a publication."""
    return Author.objects.create(
        name=name,
        email=email,
        publication=publication,
        affiliation=affiliation,
        roles="CORRESPONDING_AUTHOR",
    )


def create_contract_with_identifiers(
    name: str = "Test Contract",
    start_date: date = date(2024, 1, 1),
    end_date: date = date(2024, 12, 31),
    esac: str | None = None,
    opencostid: str | None = None,
    oai: str | None = None,
    ezb: str | None = None,
    local: str | None = None,
) -> Contract:
    contract = modelfactory.contract()
    contract.name = name
    contract.start_date = start_date
    contract.end_date = end_date
    contract.save()

    if esac:
        esac_type, _ = ContractLinkType.objects.get_or_create(name="ESAC")
        ContractLink.objects.create(contract=contract, type=esac_type, value=esac)

    if opencostid:
        opencostid_type, _ = ContractLinkType.objects.get_or_create(name="opencostid")
        ContractLink.objects.create(contract=contract, type=opencostid_type, value=opencostid)

    if oai:
        oai_type, _ = ContractLinkType.objects.get_or_create(name="OAI")
        ContractLink.objects.create(contract=contract, type=oai_type, value=oai)

    if ezb:
        ezb_type, _ = ContractLinkType.objects.get_or_create(name="EZB")
        ContractLink.objects.create(contract=contract, type=ezb_type, value=ezb)

    if local:
        local_type, _ = ContractLinkType.objects.get_or_create(name="Local")
        ContractLink.objects.create(contract=contract, type=local_type, value=local)

    return contract


def create_contract_with_invoice(
    contract: Contract,
    creditor_name: str = "Contract Creditor",
    invoice_date: date = date(2024, 7, 1),
    invoice_number: str = "INV-CONTRACT-001",
    position_descriptions: list[str] | None = None,
    position_amounts: list[Decimal] | None = None,
    cost_type: str = "publish",
) -> tuple[Invoice, list[Position]]:
    """
    Create an invoice with positions for a contract.

    If position_descriptions and position_amounts are not provided,
    creates a single position with default values.
    """
    creditor = create_creditor(name=creditor_name)
    invoice = create_invoice(
        creditor=creditor,
        invoice_date=invoice_date,
        number=invoice_number,
        status="paid",
    )

    # Default to single position if not specified
    if position_descriptions is None:
        position_descriptions = ["Service Fee Part 1"]
    if position_amounts is None:
        position_amounts = [Decimal("1200.00")]

    positions = []
    for desc, amount in zip(position_descriptions, position_amounts):
        position = create_position(
            invoice,
            contract=contract,
            description=desc,
            cost_amount=amount,
            cost_type=cost_type,
        )
        positions.append(position)

    return invoice, positions


def _ensure_home_institution() -> None:
    prefs, _ = GlobalPreferences.objects.get_or_create()
    if not prefs.home_institution_id:
        prefs.home_institution = modelfactory.institution()
        prefs.save()


def assert_current_filter(response: HttpResponse, field: str, expected: Any) -> None:
    """Assert that a filter value in the template context matches expected."""
    context = cast(Any, response).context
    current_filters = context.get("current_filters", {})
    assert field in current_filters, (
        f"Field '{field}' not found in current_filters. Available: {list(current_filters.keys())}"
    )
    actual = current_filters[field]
    assert actual == expected, (
        f"Field '{field}' mismatch.\n Expected: {expected!r}\n Got: {actual!r}"
    )


def assert_current_filters(response: HttpResponse, **expected: Any) -> None:
    """Assert multiple filter values at once."""
    for field, expected_value in expected.items():
        assert_current_filter(response, field, expected_value)


def get_opencost_generate_response(client: Client, **filters: str | list[str]) -> HttpResponse:
    return cast(HttpResponse, client.get(reverse("opencost:generate"), filters))
