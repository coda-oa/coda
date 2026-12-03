# Statistics Page — Implementation Plan

**Status: shipped** (2026-12-03). The statistics page, the shared filter rail and the per-dimension
CSV export live in `apps/reporting` and `contexts/statistics` per ADR-0009. The plan is retained as
the design record, with shipped deviations recorded inline. Every decision below is settled and
recorded in `adr/` beside this plan; the defaults taken without asking are listed in §2.

## 1. Scope

A live, filterable page that answers, for a selected period:

- how many publications were funded, overall and by publication form, publication type, license,
  open access type, journal, publisher, cost type, contract, funder;
- how much was spent, on the same dimensions, plus by funding source and by the institution a
  corresponding author is affiliated with.

It is request-centric (ADR-0005): every filter is a funding request filter, the period is the request
date, and every chart's set is a set of funding requests. Because a funding request has exactly one
publication, "publications" and "funding requests" are the same count here.

Out of scope, deliberately: grouping by author (§ "deferred"), budget consumption, the
invoice-centric view, and PDF export. Period-over-period comparison was on this list when the plan
was written; it shipped during construction and is described in § 9.1. Subject area was charted
during construction but removed before release; it remains a funding-request list facet
(§ 8), not a statistics dimension.

## 2. Decisions, and the defaults I took without asking

| ADR | Decision |
| --- | --- |
| 0001 | Spend is invoiced gross, computed in one place, never mixed with decided funding |
| 0002 | Period basis follows the measure — in this view the request date is the only basis |
| 0003 | One report currency (EUR); amounts without an exchange rate are excluded and counted |
| 0004 | Aggregation happens in memory over the existing fetch, not in SQL |
| 0005 | Request-centric view first, invoice-centric view later |
| 0006 | Institutions come from corresponding authors' affiliations, exactly as recorded |
| 0007 | Repeated dimensions are counted in full under each value and labelled non-additive |
| 0008 | Paid-out and funded-by are separate measures, never added |

Defaults taken without asking — veto any of these:

1. **Spend includes every invoice status**, not only paid ones, because Q2 said "everything
   invoiced". The existing *payment status* facet narrows it when a paid-only view is wanted.
2. **Every publication state counts by default** (submitted, accepted, published); the existing
   *publication state* facet narrows it.
3. **`login_required`**, like every other page; no superuser gate on the financial figures.
4. **One page with sections**, plus a filter rail, matching the funding request list's layout and
   CSS. **Settled by prototype** (throwaway primary source: branch `prototype/statistics-layout`,
   route `/statistics-prototype/?variant=`): variant A (rail + stacked sections with exact-value tables)
   beat a mosaic dashboard (top-5 tiles skim, 12 tiles is a wall) and a dimension-navigator focus view
   (forbids comparing two dimensions side by side). The shipped page adds **tabs** — an overview tab
   (headline + timeline, § 9.1) plus the dimension groups Publication / Venues / Contracts & Funding /
   Attribution (`page.py:DIMENSION_GROUPS`, selected via a server-owned `tab` parameter) — which
   partition the stacked sections instead of showing all of them at once; within a tab the layout is
   still variant A. This does not revive the rejected dimension-navigator variant: a tab shows every
   section of its group, and two groups stay one click apart.
5. **`plotly.min.js` is served from the installed plotly package**, not committed: the
   `reporting:plotly_js` view returns `plotly.offline.get_plotlyjs()` with a one-day cache and an
   ETag derived from the bundle digest. The template loads `{% url 'reporting:plotly_js' %}`, so the
   renderer and the figure schema always come from the same plotly.py release. No CDN, no bundler,
   no Dash, no staticfile to collect, and the 4.8 MB stays out of git. An asset test asserts the
   response body equals `get_plotlyjs()` and that a conditional request answers 304.
6. **Facts cache** (added after a measurement): the fact pipeline is cached per filter params, home
   currency and comparison period in the default Django cache, invalidated by a data-generation
   counter on writes and bounded by a 24h TTL. Display state (tab, compare, resolution, page) is
   excluded from the key. See `apps/reporting/factcache.py`.
7. **Filter/chart symmetry**: every dimension the charts group by is also a facet in the shared filter
   form, and every chart reflects the active filters — selecting a license narrows *all* charts to that
   license, every chart row's drill-down link reproduces exactly that chart's set. This is a requirement,
   not a nicety: it is what keeps the §7 registry and the §8 facet list in lockstep. Shipped
   exceptions: publication form is charted but derived from the publication, not filtered; subject
   area stays a list facet but is no longer charted (§8).
8. **Facet plots: one combined figure per dimension** — a blue publications panel and an orange
   spend panel over the shared entity axis, each with its own scale and axis title, bar order equal
   to the section table's. **Settled by prototype** (throwaway primary source: branch
   `prototype/statistics-facet-plots`, `prototypes/statistics-facet-plots.html`,
   `?variant=` switcher): variant B, over dual-axis overlay, tornado and label-only alternatives;
   the two separate per-measure figures it replaces disagreed on row order.

## 3. Where the code goes

Shipped layout (ADR-0009: dashboards are packages inside the reporting app):

```
src/coda/apps/reporting/
  apps.py                  # AppConfig
  urls.py                  # app_name = "reporting"
  views/page.py            # reporting_page, reporting_region, dimension groups
  views/export.py          # per-dimension CSV export
  views/home.py            # reporting hub
  views/plotly_js.py       # plotly.js served from the installed package
  queries.py               # ORM fetch, scoped to the filtered requests
  dataset.py               # ORM rows -> RequestFact values (currency applied here)
  drilldown.py             # facet values -> list-view filter URLs
  treemap.py               # institution hierarchy treemap data
  factcache.py             # fact-set cache, generation counter
  factcache_signals.py     # write invalidation receivers

src/coda/contexts/statistics/
  dto.py                   # RequestFact, Grouping, GroupRow, Headline, Measure
  measures.py              # gross money rules, delegating to the domain
  dimensions.py            # the dimension registry and page facets
  aggregation.py           # RequestFact[] -> Grouping[]
  charts.py                # Grouping[] -> plotly figure JSON, comparison series
  timeline.py              # temporal buckets and timeline figure

tests/contexts/statistics/  # pure unit tests
tests/reporting/            # DB, page, cache, export, treemap and UI tests
```

`contexts/statistics` is pure: no Django, no ORM, no plotly.js. That is what makes it unit-testable
and reusable by the PDF renderer later. `apps/reporting` owns the ORM, the currency conversion,
caching and the HTTP surface.

Dependencies: `plotly` (Python, pure-Python — verified no native extensions) in
`[project].dependencies`; its bundled `plotly.min.js` served by the `reporting:plotly_js` view as
above; `coda.apps.reporting` added to `INSTALLED_APPS` in `config/settings/base.py`.

Mount `reporting/` in `config/urls.py`; the statistics page lives at
`/reporting/stats/fundingrequests/` with region and CSV-export sub-routes. The reporting hub
(`templates/reporting/home.html`) carries the statistics card.

## 4. Data flow

```
GET ?<shared filter params>
  -> FundingRequestListFilterForm(request.GET)              (existing, shared with the list view)
  -> form.search_criteria() -> fq.build_criteria(...)       (existing)
  -> factcache.facts_for(request.GET, currency, build)      (generation counter + 24h TTL)
     -> queries.fetch_requests(criteria)                    (reuses the export prefetch)
     -> dataset.build_facts(requests, report_currency)      (gross money, conversions, dimensions)
  -> aggregation.group_by(facts, dimension)                 (pure)
  -> charts.report(facts, dimensions)                       (pure) -> figure JSON
  -> statistics page template: json_script + reporting.js -> Plotly.newPlot
```

Comparison facts run through the same builder with a shifted `DateRange`; the CSV export shares
`facts_builder` and `resolve_comparison_period` with the page, so an export after a page render hits
the same cache entries.

## 5. The fact set

`RequestFact` (frozen dataclass in `contexts/statistics/dto.py`) — one per funding request, the grain
is the request:

```
request_id, publication_id, request_date, title
# single-valued dimensions; None groups as "Unknown"
publication_type: str | None
publication_form: str           # "article" | "monograph"
license: str
open_access_type: str
journal: str | None
publisher: str | None
# repeated dimensions
contracts: tuple[ContractRef, ...]           # (pk, name, year) identity, ADR-0007
funders: tuple[str, ...]
institutions: tuple[InstitutionRef, ...]     # from corresponding authors, ADR-0006
no_corresponding_author: bool                # no author with a corresponding role
# position-level money, ADR-0008
paid_out_by_cost_type: Mapping[str, Decimal]   # gross, sums to paid_out_total
paid_out_total: Decimal
funded_by: Mapping[FundingSourceRef, Decimal]  # gross
unassigned: Decimal
# provenance
invoices_without_rate: int                     # ADR-0003 exclusions on this request
unconvertible_invoice_ids: tuple[int, ...]
has_invoice: bool
```

Grain and scoping rules, all inherited from the existing export path:

- positions are scoped to the request's publication (`position.publication_id ==
  request.publication_id`), because one invoice may cover several publications;
- contract positions and free positions are out of scope (ADR-0005) — they are real money but carry
  no publication, so they cannot be attributed to a request;
- `paid_out_total` = sum of the gross totals of those positions;
- `funded_by` + `unassigned` = the positions' gross assignments, with the remainder as `unassigned`.

## 6. Money rules

One place, `contexts/statistics/measures.py`, delegating to the domain so the arithmetic is not
restated:

```python
def gross_of(cost: Money, tax_rate: TaxRate, *, is_vat: bool) -> Money:
    calculation = (
        VatCalculation(cost)
        if is_vat
        else RegularCostCalculation(NetMoney.from_money(cost, tax_rate))
    )
    return calculation.total()  # net for vat positions is 0; total is the amount


def gross_assignment(
    amount: Decimal, tax_rate: TaxRate, currency: Currency, *, is_vat: bool
) -> (
    Money
): ...  # NetMoney.from_money(amount, rate).amount_in(CostBasis.gross); unchanged for vat positions
```

`is_vat` is `cost_type == "vat"` — the same string test the openCost invoice line uses for unmapped
cost types. `RegularCostCalculation.from_money` and `NetMoney.from_money` have since landed on
`develop`; `measures.gross_of` uses the constructor form with `NetMoney.from_money`, and
`gross_assignment` uses `NetMoney(amount, currency, tax_rate).amount_in(CostBasis.gross)`.

Positions and assignments are stored **net of tax**, so raw sums are not spend (ADR-0001).

## 7. Dimensions

| id | label | per request | money notion | publications | spend |
| --- | --- | --- | --- | --- | --- |
| institution | Institution (corresponding author) | repeated (ADR-0006) | paid out | non-additive | non-additive |
| publication_type | Publication type | single | paid out | additive | additive |
| publication_form | Publication form | single | paid out | additive | additive |
| license | License | single | paid out | additive | additive |
| open_access_type | Open access type | single | paid out | additive | additive |
| journal | Journal | single | paid out | additive | additive |
| publisher | Publisher | single | paid out | additive | additive |
| cost_type | Cost type | position partition | paid out | — (omitted) | additive |
| contract | Contract | repeated | paid out | non-additive | non-additive |
| funder | Funder | repeated | — (Q6 removed money) | non-additive | — |
| funding_source_budget | Funding source (budget) | assignment partition | funded by | non-additive | additive |
| funding_source_institution | Funding source (institution) | assignment partition | funded by | non-additive | additive |

The two funding source rows split the cost-splitting assignments by source kind. Money with no
funding-source assignment appears in no chart (see the 2026-11-10 update note in ADR-0008).

Publication count by *cost type* is omitted: a request can hold several cost types, so the count
would double count. Everything else shows both measures where a measure is listed.

`dimensions.py` holds this as a registry — id, label, value extractor, kinds — so adding a dimension
is one entry plus, if it needs one, a query criterion.

## 8. Filtering

The filter seam already exists and is shared with the funding request list:
`apps/fundingrequests/forms.FundingRequestListFilterForm` (GET-bound, validated,
`search_criteria() -> (criteria, sort_order)`), `apps/listfilters.py` for chips and the list-region
partial, and `apps/templates/fundingrequests/fundingrequest_filter_sidebar.html` for the rail. The
statistics page reuses all of it, so a chart row's drill-down link is literally that form's GET
params: selecting the row narrows every chart to that value within the statistics page itself, and
one global link ("Show the N funding requests behind these numbers", `drilldown.list_view_url`) takes
the whole filter set to the list view.

Forced consequence of symmetry (§2 #7): the new facets (institution, publisher, journal, funder, subject
area, license, open access type, publication form, cost type, funding source) must be added **to that
shared form**, not to a statistics-only subclass. A subclass would leave the list
view unaware of them, and every drill-down link would then show a superset of the chart's rows —
silently wrong in exactly the way ADR-0005 was written to avoid.

Shipped: the work items below landed, with two deliberate deviations. **Publication form is charted
but not filtered** — the criterion was added and then removed during construction because the form
derives from the publication itself; the form is derived by `dataset.publication_form` alone.
**Subject area remains a list facet but is not charted**; its statistics dimension was removed
before release. The remaining facets are exactly `_LIST_FACETS` in `fundingrequest_query.py`.

Work items:

1. `fundingrequest_query.py`: new criteria dataclasses with `_to_query()` and `_*_criterion()`
   builders, in the established style:
   - `institution` — `publication__relevant_authors__roles__in=["CORRESPONDING_AUTHOR",
     "SUBMITTING_CORRESPONDING_AUTHOR"]` and `…__affiliation__in=<subtree pk list>`; the subtree
     comes from `Institution.walk()` (filter expands, grouping does not — Q19);
   - `publisher` — `Q(article_journal__publisher__in=…) | Q(monograph_publisher__in=…)`;
   - `journal` — `article_journal__in=…`;
   - `funder` — `external_funding__organization__in=…`;
   - `subject_area` — `publication__subject_area__entity_id__in=<concept entity ids>`, resolved from
     the vocabulary selection the wizard already uses.
   - `license` — `publication__license__in=…` (choices on `Publication.license`; the facet is a search
     select over `LICENSE_CHOICES`, not free text);
   - `open_access_type` — `publication__open_access_type__in=…` (`OpenAccessType` choices);
   - `publication_form` — article vs monograph via `article_journal`/`monograph_publisher`; the criterion
     and `dataset.build_facts`'s form derivation must share one rule, or facet and chart disagree;
   - `cost_type` — exists on a publication-scoped `Position` (§5 scope) with `cost_type=<value>`;
   - `funding_source` — via the cost-splitting rows: `…positions__funding_assignments__funding_source__in=…`.
     The funded-by view splits into one chart per source kind (budget, institution); the unassigned
     remainder is charted nowhere, so it is not a filterable value;
2. `FundingRequestSearchParams` + `build_criteria` gain the matching fields.
3. `forms.FundingRequestListFilterForm` gains the fields (search-select widgets, like
   `contract_name`), which also enriches the funding request list.
4. `views/listview.py:build_filter_summary` hardcodes the list URLs inside `ChipBuilder`. Move it to
   `apps/listfilters.py` taking `list_url_name` / `region_url_name`, so the statistics page builds
   chips pointing at itself.
5. Default period: on a bare `GET` with no `start_date`/`end_date`, redirect to the same URL with the
   current calendar year filled in, so the effective period is always visible in the URL and in every
   drill-down link.

## 9. Charts

Server-built figure JSON, rendered by a dumb client:

- `charts.py` builds `plotly.graph_objects` figures and returns `figure.to_plotly_json()` — the exact
  object `Plotly.newPlot` consumes, and the exact object a server-side PDF renderer can reuse later.
- The template passes each figure through `json_script`, and `static/js/reporting.js` renders every
  `[data-chart]` element on load. No inline JS, no escaping bugs, no Dash.
- Vertical columns (one full-width panel per measure, § 2 #8; the figure width never depends on label
  length, so sections don't jump when filters change — `charts.build_figure`), top 10
  (`aggregation.DEFAULT_TOP_N`) plus an "other" bar; a small table of exact values under each chart.
  No pie charts. (The original said "horizontal, top 15"; the shipped form is vertical, top 10.)
- Every chart states its measure ("spend incl. tax" / "publications") and, where ADR-0007 applies,
  carries the non-additive note in place of a total.
- Headline row: publications, spend, requests with no invoice yet, and requests with unconvertible
  amounts.
- **Institution treemap** (`apps/reporting/treemap.py`): the attribution tab renders the institution
  hierarchy as a treemap — area is publications, colour is spend — with leaf tiles linking to the
  drilldown filters for that institution. It reuses the unbounded institution grouping and is out of
  scope for comparison.
- **Per-dimension CSV export** (`views/export.py`): each section table has an **Export table as
  CSV** button that downloads the section's complete value set (no top-10 cut, no "Other" fold),
  with raw comparison-period columns when compare is on. Path A of `csv-export.md`; see ADR-0010.

### 9.1 Timeline and period-over-period comparison (added after the plan)

Shipped during construction; this section records the behavior, the original plan having listed the
comparison as deferred. Both halves live in the pure layer, so a later PDF renderer reuses them as-is.

- **Timeline** (`contexts/statistics/timeline.py`): the overview tab charts request counts bucketed
  by `request_date` — weekly (ISO weeks, Monday-based, the default), monthly, or quarterly, switchable
  per request. Buckets are zero-filled across the facts' span: a gap in the data is an empty bucket,
  not a missing column.
- **Comparison:** a compare toggle in the sticky period band re-runs the active filters over the
  immediately preceding same-length window and joins the result per section row and to the headline,
  shown as a percentage delta (or "new" where the prior period was zero). The default prior window
  exists only for fully bounded ranges — with a missing bound, compare stays off rather than
  comparing against "the same length before eternity". **Custom comparison periods shipped after
  the toggle**: `compare_start_date`/`compare_end_date` override the default window; an empty
  comparison range falls back to the main range's prior window, while a one-sided explicit range
  (the widget's `date.min`/`date.max` sentinel) is a validation error rather than a silent fallback.
  The join keeps the current period's rows
  authoritative: the comparison is fetched through `search_criteria(date_override=…)` with the same
  filters and the same report currency (one home-currency lookup serves both builds).
- **Figures:** `charts.with_comparison` adds a muted, grouped "previous" series to each measure panel
  — grouped, not stacked (they do not sum) and not overlaid (one would hide the other). The exact
  previous values live in the table's delta column, not in the trace labels. Non-bar figures pass
  through unchanged: the treemap is out of scope for comparison.

## 10. Currency

Per invoice, as ADR-0003 requires: if the position's currency is the report currency, no rate is
needed; otherwise take the invoice's conversion whose `target_currency` is the report currency; if
there is none, the amount is excluded, `invoices_without_rate` is incremented, and the request is
marked incomplete (Q21: the request keeps its convertible part). The page shows how many requests are
affected and links to the invoices.

## 11. Testing

- `tests/contexts/statistics/`: pure unit tests — measures (regular and vat gross, assignments),
  aggregation per dimension including additive/non-additive sums, unknown buckets, top-N + other,
  comparison joins, charts and timeline buckets.
- `tests/reporting/`: DB tests via `tests/modelfactory.py` — dataset facts (two positions and one
  assignment each, two corresponding authors at two institutions, no corresponding author, contract
  attached to the publication, invoice without a conversion rate, contract positions excluded),
  query counts pinned with `django_assert_num_queries`, drilldown URLs, treemap, fact cache,
  CSV export and page/region rendering.
- `tests/reporting/test_reporting_ui.py`: browser check that the page renders every chart and a
  drill-down link reproduces the chart's set in the list view.
- The asset test asserts the `reporting:plotly_js` response body equals
  `plotly.offline.get_plotlyjs()` and that an `If-None-Match` request answers 304, so renderer and
  figure schema always come from the same installed plotly.py release.

## 12. Rollout order

Shipped in this order and all five steps are complete; the table is the construction record.

| Step | Content | Green when | Status |
| --- | --- | --- | --- |
| 0 | New query criteria + form fields + moved chip builder | existing list-view tests pass, new criteria tests pass | done |
| 1 | `contexts/statistics` measures, dimensions, aggregation, charts | pure unit tests pass | done |
| 2 | `apps/reporting` dataset builder | DB tests pass, query count pinned | done |
| 3 | View, URL, template, `reporting.js`, nav + hub card | page renders; drill-down link verified | done |
| 4 | Remaining dimensions, currency incomplete notice, headline | browser check passes | done |

## 13. Deferred

- **PDF export.** The seam is the report returned by `charts.report` — the same figure JSON the page
  renders. Backends, cheapest first: browser print with a print stylesheet (no infrastructure), then
  chromium + `page.pdf()` in the production image, then client-side `Plotly.toImage` plus WeasyPrint.
  Nothing in `contexts/statistics` changes for any of them.
- **Invoice-centric view.** Period = paid invoice date, reconciling with the openCost reports. Reuses
  the aggregation and chart layers with the invoice seam and a different fact grain.
- **Grouping by author.** Needs the identity question answered (ORCID versus name) first.
- **Budget consumption** — needs budget amounts captured before it is a chart at all.
  (Period-over-period comparison left this list when it shipped; see § 9.1.)
