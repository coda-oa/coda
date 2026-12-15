# Funding-request filter unify — CSV export creation on the shared filter sidebar

Status: implemented, seventh revision 2026-12-15. Revision 6 was the implementation plan; this
revision records the shipped shape and its deviations. All work slices are complete.

## Implementation record

- **Paths moved:** the CSV detail/create templates now live under
  `src/coda/apps/templates/exports/`; OpenCost's old form moved to
  `src/coda/apps/templates/opencost/generate_export_form.html`. Plan-time paths below are
  historical.
- **Create page:** an **Export Parameters** card holds the title, decimal separator, and the two
  mandatory period fields. The complete shared filter layout sits in a second card. The matching
  count and first ten preview rows render inside `#csv-create-region`
  (`fundingrequest_csv_create_state.html`); there is no separate preview-count region. Cancel and
  Generate sit at the page bottom, with a hidden in-form submit preserving Enter submission.
- **Period fields:** defined inline in the create panel as `{% partialdef period_fields inline %}`.
  The region swaps `innerHTML:#csv-period-fields` OOB so date widgets refresh
  `aria-invalid`/`aria-describedby` after full-page validation errors; focus is preserved by htmx.
- **Views:** create and detail are CBVs. Detail is a `DetailView` with `get_context_data()` and
  `_applied_filter_rows`; create is a plain `View` because its POST re-render uses an already-built
  rail context. The region remains `ListRegionMixin + TemplateView`.
- **Links:** one shared `export_link` partialdef in
  `fundingrequests/fundingrequest_list.html`; the reporting page includes it too. Both render the
  label **CSV export** and re-render OOB from their region responses.
- **Detail page:** renders normalized stored filters as key/value rows (`Start Date` / `End Date`
  included). The separate `Period:` line was removed; `period_text` remains on list rows.
- **Decimal separator:** still an interim export-only parameter, now defaulting to German. It is
  preselected as German, English remains selectable, and an omitted/blank value omits the stored
  key and uses the German default. Existing exports keep their stored format; unkeyed/legacy rows
  regenerate with German.
- **Cleanup:** the export-side singular `funding_source` bridge is gone; OpenCost keeps the shared
  old-form/display code. The CSV reuse tests assert the rendered detail link rather than the
  OpenCost helper.
- **Shared CSS side effect:** `.text-muted` was defined in `components.css`; this revived seven
  pre-existing dead `text-muted` usages in DOI templates.

Verification: full offline suite **2905 passed** (defaulttests marker set, isolated test DB,
2026-12-15); final `tests/exports` run **217 passed**; list/reporting link suites **68 passed**.
The p95 ≤ 500 ms count gate was not re-measured in this pass and remains outstanding.

## Problem

`/exports/fundingrequests-csv/create/` (`fundingrequest_csv_export_create_view`,
`src/coda/apps/exports/views/fundingrequest_csv_views.py`) filters funding requests through a
bespoke subset form (`FundingRequestFilterForm`, `exports/services/filter_form.py`) rendered as an
"Optional Filters" `<details>` block in `exports/generate_export_form.html`. The funding-request
list page and the statistics page share a much richer HTMX filter sidebar
(`fundingrequests/fundingrequest_filter_sidebar.html`, mechanics in `src/coda/apps/listfilters.py`
and `partials/filter_layout.html`). The export page duplicates a subset of that sidebar, cannot
express its facets at all (subject area, publication-type concept, license, institution, journal,
publisher, funder, cost type, invalid-contract-years switch), and carries its own filter schema
(`ExportFiltersDto`), its own form, and its own display projection (`build_applied_filters`).

Goal: the CSV export create page uses the shared sidebar and the shared filter form as-is — the
export keeps only title and money decimal separator as export-specific inputs, a live match count,
and links from the filtered list/statistics pages carrying the selected filters over.

## Facts established by the investigation and confirmed by review

- The query layer is already shared. List and statistics build criteria via
  `FundingRequestListFilterForm.search_criteria()` (`fundingrequests/forms.py:728`) →
  `fq.FundingRequestSearchParams` → `fq.build_criteria()` (`fundingrequest_query.py:497`) →
  `fq.search()`. The CSV export runs the identical pipeline through `ExportFiltersDto.to_params()`;
  `exports/services/fundingrequest_csv/queries.py` exists to keep export and statistics on the
  same fetch shape (its docstring says so).
- The sidebar template renders from a `filter_form` context (a `FundingRequestListFilterForm`
  bound to the request's GET) and is reused verbatim by list and reporting pages.
- `FundingRequestListFilterForm` is both validator and query mapping for the sidebar vocabulary:
  it validates GET params (`valid_fields()` semantics: drop invalid values, keep the raw param in
  the URL so its chip stays removable) and turns them into `FundingRequestSearchParams`. Nothing
  about it is list-page-specific; the reporting page already uses it for a non-list page.
- The export create page today GET-prefills via `parse_current_filters_to_context` and the detail
  page's "reuse filters" link (`create_redo_url`) depends on that — including
  `decimal_separator`, which a test pins (`tests/exports/test_export_reuse_filter.py`).
- Date semantics differ by consumer and must not be conflated:
  - funding-request side (list, statistics, CSV export): `DateRangeCriteria` filters
    `FundingRequest.request_date` (`fundingrequest_query.py:165-172`);
  - OpenCost reports: `generate_report` → `get_invoices_for_period` →
    `invoice_query.InvoiceSearchParams(date_range=…)` → `Q(date__range=…)` on `Invoice.date`,
    plus a hardcoded `PaymentStatus.Paid` (`opencost/report_service.py:88`,
    `opencost/data_aggregation.py:240`, `invoices/invoice_query.py:96`).
  OpenCost is **out of scope**: its generate page keeps its current form and the `ExportFiltersDto`
  base; it never adopts the sidebar.
- The sidebar technically accepts one-sided date ranges (`DateRangeField` uses
  `require_all_fields=False`, `listfilters.py:92-94`; `DateRange.from_iso` fills sentinels,
  `domain/date.py:43-48`) and `DateRangeCriteria` handles them. The export requires both bounds
  (decision 4), so one-sided ranges appear only as landing state, never in storage.
- Facet remote search is not a blocker: `bind_remote_search` embeds
  `reverse("fundingrequests:facet_options")` inside the form (`fundingrequests/facets.py:71-88`),
  so it works on any page that instantiates the form.
- The params refactor has exactly two callers **today** — the list view (`listview.py:55`) and
  the reporting page including the compare `date_override` path
  (`reporting/views/page.py:221,229-231`); the create region, POST handler and regen add the
  plan's new call sites.
- `FundingRequestCSVExport.filters` is a plain JSONField; `OpenCostReport` has its own `filters`
  JSONField plus real `period_start`/`period_end` columns. No migration of any kind: schema is
  unchanged, and legacy row vocabulary stays readable in place via the normalizer (decision 3).
- Chip infrastructure is URL-name-agnostic but **request-bound**: `build_filter_summary(...)`
  (`fundingrequests/filters.py:78-85`) builds removable chips against caller-supplied URL names
  (which is how the statistics page gets self-pointing chips), but all chip state is read from
  `request.GET` (`listfilters.py:203-246`, `fundingrequests/filters.py:104`), so it cannot render
  stored filters until its signature takes params (decision 9). `build_applied_filters`
  (`exports/services/filter_display.py`) is the CSV/OpenCost-specific display projection the plan
  stops needing for CSV.
- All involved views are `login_required` only; no permission work.
- The bundled htmx is **2.0.10**: `django_htmx.templatetags.django_htmx.htmx_script` defaults to
  `version=2`, and the wheel serves `static/django_htmx/htmx-2.min.js` with the `2.0.10` banner.
  htmx 2's `hx-include` serializes an included form through `new FormData(form)`; explicit IDs are
  used for the panel inputs because they belong to the separate POST form, not the sidebar form.
- The shared filter layout already updates automatically: `partials/filter_layout.html:25`
  triggers on `submit`, `change from:#filter-sidebar-form`, `input delay:300ms from:.filter-search`
  and toolbar changes, and `hx-include` serializes both forms. Reusing it gives the create page a
  live preview without an Apply button (`filter_layout.html:1-29`).
- `ListRegionMixin._push_url` pushes `request.GET` verbatim (`listfilters.py:55-69`). The create
  region must override it (or supply `push_params`, as `ReportingRegionView` does at
  `reporting/views/page.py:174-179`) with an explicit whitelist; otherwise `page`, `sort_by`,
  `per_page` and remote-search helper keys land in the URL and in stored filters.
- The count path is not assumed cheap. The statistics region note
  (`reporting/factcache.py:4`) measures 2.4–3.5s on dev data for its facts pipeline; the export
  count runs the shared criteria pipeline and must be measured at realistic table size before
  auto-update is promised (decision 12).
- `build_applied_filters`, `create_redo_url` and `build_filter_summary_context` are **not
  CSV-only**: `opencost/views.py:19-20,122` and `templates/opencost/report_detail.html:35-41`
  render the same context. The CSV-only chip cutover must leave this OpenCost display unchanged.
- Today's export template marks `title` required in markup while the form allows blank and the
  view falls back to `"Unnamed CSV Export"` (`generate_export_form.html:20-27`,
  `fundingrequest_csv_views.py:158`). Revision 6 makes the title required end to end and drops the
  fallback (decision 11).

## Design decisions

1. **Scope: CSV export only.** Links are added on the funding-request list page and the
   funding-request statistics page — both request-date semantics. No link from any OpenCost
   surface.
2. **The list filter form is the single filter schema — no new DTO.** `FundingRequestCSVExport`
   stops using `ExportFiltersDto` entirely. The persisted `filters` JSON is the create page's
   validated URL state in the sidebar's GET vocabulary, stored as a mixed
   `{name: value | [values]}` dict: **multi-valued filters as lists, single-valued filters as
   scalars**. Title is not stored there (the `name` column owns it), and the remote-search helper
   inputs (`journal_q`, `publisher_q`, …), `page`, `sort_by`, `per_page` and statistics display
   state are excluded; an unknown-key blacklist would let widget plumbing leak into the persisted
   schema, so the whitelist is the rule. `decimal_separator` is a scalar export parameter during
   the interim (regeneration must reproduce the CSV byte-identically). Empty values are omitted.
   One helper implements the write contract:
   `persisted_filter_params(source: QueryDict, *, decimal_separator) -> dict[str, str | list[str]]`
   in `exports/services/fundingrequest_csv/filters.py`. The filter vocabulary is declared once
   there (`FILTER_PARAMS`, `SINGLE_VALUE_FILTER_PARAMS`, `MULTI_VALUE_FILTER_PARAMS`). URL
   consumers use `URL_FILTER_PARAMS = FILTER_PARAMS | {"title", "decimal_separator"}`; storage uses
   `FILTER_PARAMS` plus the POSTed `decimal_separator`. The helper copies raw values for whitelisted
   keys, using `getlist` for the multi-valued set (`labels`, `exclude_labels`, `processing_status`,
   `payment_status`, `payment_methods`, `open_access_type`, `publication_states`, all facet lists)
   and `get` for singles (`start_date`, `end_date`, `search_term`, `contract_name`, `contract_year`,
   `publication_type`, `invalid_contract_years`, `decimal_separator`), preserving invalid values for
   chips. The storage decision is recorded
   [ADR 0001](fundingrequests/adr/0001-funding-request-export-filter-vocabulary.md).
   Consequences:
   - Validation and query mapping are `FundingRequestListFilterForm(data).search_params()` plus
     `fq.build_criteria(params)` where criteria are needed, on every path — create, regen, count.
     One schema, one validator, the same one the list and statistics pages run.
   - No DTO field aliases, no field re-declarations, no `to_params()` override, no
     `MULTI/SINGLE_VALUE_FILTER_FIELDS` concerns: those existed to bridge the DTO's vocabulary to
     the sidebar's. The only compatibility shim is the storage-level normalizer for legacy rows
     (decision 3) — nothing on the schema side.
   - `ExportFiltersDto` and `filter_display.py` become OpenCost-only **except** for one edge:
     the legacy normalizer (decision 3) reuses the DTO's validators (`_csv_list`, scalar
     `funding_source`, enum coercion), so the DTO stays a CSV dependency for legacy parsing only
     — never on the write path, never on new-vocabulary reads.
3. **Legacy rows stay compatible in place — read-time normalization, no data migration.**
   Explicit requirement: existing exports must keep working, with the same read-time
   compatibility stance as the date-field aliases. Existing rows are in the DTO vocabulary
   (`period_start`, scalar `funding_source`, comma-joined lists); new rows are written in the form
   vocabulary. One normalizer (e.g. `normalize_stored_filters(filters) -> QueryDict` in
   `exports/services`) maps a stored dict onto the form vocabulary and is the **only** read path
   for regen, detail chips and the reuse-filters URL. It is **not** applied to the create page's
   `request.GET`: that URL is already form vocabulary, and the create GET/POST bind
   `FundingRequestListFilterForm(request.GET)` directly. Its output is a `QueryDict` built from
   **stringified** values
   (e.g. via urlencode): `model_dump(mode="json")` keeps ints (`labels`/`exclude_labels` are
   `list[int]`, `funding_source` is `FundingSourceId`), and the chip builders call `.isdigit()`
   on values (`fundingrequests/filters.py:24-27`) — unstringified ints would 500 the detail page
   on exactly the legacy rows this decision keeps working. It reuses the DTO's validators instead
   of hand-rolling value normalization — hand-rolled comma-splitting would corrupt `search_term`,
   the one legacy string
   key that can legitimately contain commas, while `ExportFiltersDto`'s `_csv_list` applies only
   to the annotated multi fields and also owns enum coercion and the scalar `funding_source`
   field. Only two Pydantic input aliases exist: `entity_type` -> `publication_type` and
   `contract` -> `contract_name`. `period_start`/`period_end` are the DTO's canonical names; the
   rename is an explicit key map, and comma-joined strings are value coercion. The DTO is a frozen
   legacy decoder, not a schema generated from the form: form changes update the write whitelist
   and the normalizer's key map, never the DTO unless a legacy alias itself changes. **The
   period-key discriminator is load-bearing:** `extra="ignore"` would silently drop new-only keys
   (`institution`, `publisher`, `subject_area`, `invalid_contract_years`, facets) if a new row
   reached `model_validate`; new mixed rows must bypass the DTO.
   Mechanism: detect legacy rows by the period keys; `ExportFiltersDto.model_validate(stored)`
   (legacy formats included); emit `model_dump(mode="json")` — **not** `exclude_defaults`, and
   **not** `to_params()`, which would force a ~14-entry params→form reverse mapping and stamp the
   `"."` separator default — then adjust: `period_start`/`period_end` → `start_date`/`end_date`,
   `funding_source` scalar → `[v]`, emitted with `exclude_none=True` (empty values dropped too),
   copy `decimal_separator` only when
   not `None`. The storage keys overlap with the form's on every other facet
   (`processing_status`, `payment_status`, `payment_methods`, `open_access_type`,
   `publication_states`, `publication_type`, `contract_name`, `contract_year`, `labels`,
   `exclude_labels`, `search_term`), so those need no mapping. A row already in the new mixed
   vocabulary is converted to a `QueryDict` by wrapping each scalar value in a one-element list
   and leaving multi-value lists unchanged; `{}` returns an empty query (the CSV list-ordering
   tests create rows with empty filters, `fundingrequest_csv/test_views.py`; an empty dict must
   normalize to an empty query, not raise). Both vocabularies are accepted indefinitely, like
   `DateRangeField`'s aliases. The singular→list funding-source rewrite changes the criteria
   shape (`= v` vs `IN [v]` over the same join path, `fundingrequest_query.py:455/464`);
   equivalent row sets, but the byte-identical regen test is what proves it. **The criteria are
   not the only funding-source consumer in the CSV path**: `mappers.py:337-369`
   (`map_funding_request_to_export_dto(funding_source=params.funding_source)`,
   `_has_funding_source` at `:362-369`) uses the **singular** param to gate which invoices attach
   per request. The list form produces only `funding_sources` (list), leaving the singular `None`
   — every invoice then matches and per-request invoice rows change silently. The required change
   is any-of semantics on the list: `map_funding_request_to_export_dto` takes the selection list
   and `_has_funding_source` matches when the invoice has an assignment for **any** selected
   source; "map to both params fields" is not an option — with two or more sources selected there
   is no singular param to hold them. Empty selection keeps the gate open (unchanged behavior —
   the path most existing fixtures take). Until the old create page is replaced, the gate also
   treats the singular `params.funding_source` as a one-element selection:
   `params.funding_sources or ([params.funding_source] if params.funding_source is not None else [])`;
   delete that fallback in cleanup. The created-CSV-vs-legacy equivalence test must include a
   `funding_source` row (not only the regen round-trip). **Coupling
   constraint:** the normalizer and the regen cutover (form-based `_generate_csv_from_filters`)
   must land in the same deploy unit. The precise loss, both directions: a legacy row through the
   bare form keeps every overlapping key (identical names, compatible values) and silently loses
   only the date range (unknown keys dropped); a new-vocabulary row through the old DTO reader
   keeps the overlapping keys but hits a pydantic `ValidationError` on list-valued
   `funding_source` (DTO field is scalar, `dto/filters.py:86`) → regen 500s. Either way the row's
   regen is broken, which is why the two slices share a deploy unit.
   **Sunset intent:** the normalizer is a waypoint, not a fixture — its conversion core is exactly
   the body a future data migration would run over the rows, after which the shim, its tests and
   the CSV→DTO dependency are deleted. Two facts keep that migration non-urgent and shape it: the
   reverse conversion is lossy (the DTO vocabulary cannot represent the new facets —
   `institution`, `publisher`, `subject_area`, `invalid_contract_years` — nor a multi-value
   `funding_source`), so after migrating, a code rollback loses those filters permanently; and
   legacy rows never age out on their own (exports are only deleted by hand,
   `fundingrequest_csv_views.py:189`), so the shim is permanent unless the migration runs.
4. **Both period bounds are required for creation — enforced at the form layer, on the POST
   only.** The create view validates the POST's filter state with the sidebar form **bound to
   `request.GET`** and its period field switched to `required=True, require_all_fields=True`, so
   validation itself rejects one-sided input while list and statistics keep the lenient field.
   The POST body carries no filters (decision 8). The shared `DateRangeField.__init__` hardcodes
   the lenient flags (`listfilters.py:97-109`), so the POST-time form instance flips them
   post-construction (`field.required = True; field.require_all_fields = True`) or via a strict
   subclass; **the GET rendering/region form stays lenient** — with the strict flags bound to GET,
   a pristine empty landing would render "This field is required" before the user touches anything
   (`MultiValueField.clean` raises required on both-empty + required, verified against the Django
   source). The error surfaces through the inline `filter_date_error.html` slot next to the
   end-date input (`filter_form.date_range.errors` — the only consumer of date errors; the
   `filter_errors` context has no template reader and `ChipBuilder.date_range` adds no chip when
   the range errored, `listfilters.py:230-246`, so no chip claim). No view-side date check.
   **Landing semantics:** the GET form is lenient, so a one-sided landing validates, but the
   preview count is withheld until both bounds are present (decision 12); no error is shown until
   the POST — which is authoritative: one-sided input re-renders the page with the inline date
   error and no export row is created. **Form instances:** the POST path uses one strict form
   instance bound to the URL for both period validation and the invalid re-render, so the inline
   `filter_date_error.html` slot renders and the URL's dates are echoed back; the title and
   decimal separator come from the POST and are echoed into the panel. The existing test
   `test__malformed_date_in_create_post__creating_export__preserves_entered_title_and_dates`
   is extended accordingly; the lenient GET instance exists for a clean GET render. The old
   form's both-dates-required rule is therefore **kept**, not dropped.
5. **Shared htmx live region — no Apply button, no native `filter_native` flag.** The create page
   reuses `partials/filter_layout.html` exactly as list and reporting do. Filter changes and the
   300ms-debounced search input request a create-region fragment that re-renders the sidebar
   widgets and inline date errors. The preview count is a **separate region**, rendered above the
   create/cancel buttons and swapped OOB by the same response; it is not the chip badge. There is
   no full-page reload per filter edit and no Apply/Update button: the count is automatic.
   - `ListRegionMixin` with `list_url_name` = create URL gives the URL push for free
     (`listfilters.py:55-69`), but `_push_url` must not push `request.GET` verbatim. Override
     it (or supply `push_params`, as `ReportingRegionView` does). **Strip first, then apply an
     explicit whitelist.** URL whitelist is `URL_FILTER_PARAMS` from decision 2. Excluded:
     `compare`, `compare_range`, `compare_start_date`, `compare_end_date`, `sort_by`, `page`,
     `per_page`, `DISPLAY_STATE_PARAMS`, remote-search helper keys (`journal_q`, `publisher_q`, …)
     and any other form/display field. Storage uses `FILTER_PARAMS` plus the POSTed
     `decimal_separator`; neither side re-declares field names, so they cannot drift.
   - The filter region endpoint is new (`filter_region_url_name`). Its response swaps the sidebar
     contents out of band, the toolbar count, the chips, and `innerHTML:#csv-period-fields`. The
     matching count and first ten preview rows render inside `#csv-create-region`; there is no
     separate preview-count region. `filter_sidebar_template`, `filter_list_region_template`,
     `filter_list_id` and `filter_toolbar_hide_sort=True` are supplied per decision 7. The shared
     layout's `filter-drawer.js` works unchanged.
   - Page-local markup is two cards: an **Export Parameters** card (title, decimal separator, and
     the two mandatory date fields) above a filter card containing the complete shared filter
     layout. Cancel and Generate sit at the page bottom; the Generate button is outside the POST
     form but targets it with `form="csv-export-form"`, and a visually hidden in-form submit keeps
     Enter submission working. Add one narrow context variable to `filter_layout.html`
     (`filter_hx_include_extra`); the create page passes
     `#id_title, #id_decimal_separator, #csv-period-form`, list/reporting pass nothing. Title
     rides the URL so a filter update preserves it; the reuse link starts it blank (decision 13).
   - The shared sidebar form stays `method="get"` with no action, so an implicit submit from a
     sidebar input lands on the current create page, not the region endpoint. Browser-verify the
     panel/Enter geometry under htmx; the old native-mode placement finding does not carry over.
6. **Label handling on the create page: a visible include-labels widget, not hidden inputs.**
   `labels` is set-valued and read as a union of all submitted values
   (`selected_label_ids`/`parse_label_ids`), so it must have exactly **one writer per page** —
   two writers mask removals: `label_pills.html:2` emits a hidden `labels` input per included
   label, and the list page's `hx-include="#filter-sidebar-form, #filter-toolbar-form"`
   serializes both forms together, so a value un-selected in another control is re-added by the
   pill input. Consequences:
   - List page: unchanged — the pill row stays the single writer; the sidebar template renders
     no `labels` field today and must keep it that way (the gate below defaults off).
   - Create page: no pill row exists, so its sidebar Labels group renders `labels` as a visible
     `SearchSelectMultiWidget` — **built into `FundingRequestListFilterForm.__init__`** behind the
     opt-in kwarg `include_labels_widget: bool = False` (the constructor already receives
     `labels` and builds the identical choices/option-attrs mapping for `exclude_labels`, so the
     kwarg reuses that loop; views derive the `filter_include_labels` template flag from
     `form.include_labels_widget`, keeping kwarg and flag one fact). The list view calls the
     constructor without the kwarg (pills stay the single writer); statistics passes it
     (**implemented** — `reporting/partials/label_state.html` deleted, toolbar extra-template
     include removed); the CSV create page passes it in slice 3. The list page's rendering is
     unchanged (new create-page tests assert the visible widget; `rendered_field_names`
     assertions unaffected).
   - Test note: the list-page UI assertions (`rendered_field_names`,
     `test_filter_forms_ui.py`) are unaffected — the list page's rendering is unchanged; new
     create-page tests assert the visible widget.
   - Choice-set semantics: **the CSV export surfaces use all labels** — `Label.objects.all()`.
     The live list/statistics pages keep `Label.used_labels()` (a label with no request can never
     match there), but the export create page offers all labels, matching the old export form and
     keeping one rule for every CSV surface. Persisted regen/detail/reuse also use all labels: a
     stored filter can reference a label that was attached at export time but has since lost all
     requests, and `used_labels()` would intersect it away, silently widening regeneration. The
     create page accepts the harmless zero-result labels; that is the cost of one rule.
     Attach/management paths stay unfiltered too: `ChooseLabelForm` (`forms.py:299`) and the label
     management list (`views/labels.py:51`) keep `Label.objects.all()`.
   `fundingrequests/forms/label_pills.html` is NOT reused here: its anchors are hardwired to the
   list page (`hx-target="#fundingrequest-list"`, list-page toggle URLs, `listview.py:141-160`) —
   dead clicks on this page.
7. **Sidebar/region context wiring is part of the slice, not an afterthought.** The create page
   supplies what the list page supplies (`listview.py:79-96`): `filter_form` (the sidebar
   template renders `filter_form.*` throughout), `filter_sidebar_template`
   (`partials/filter_drawer.html:6` includes it — omitting it is a hard failure), `labels`
   (`forms/label_dropdown.html` loops it for the exclude-labels widget), `filter_list_id`,
   `filter_list_region_template` (`partials/filter_layout.html:40` includes it — omitting it is a
   render-time 500; the create region partial renders the count/empty state), and
   `filter_region_url_name` pointing at the **new create-region endpoint** — `{% url … as … %}`
   swallows a missing name into an empty `action`. Set `filter_toolbar_hide_sort=True` (the sort
   select is not a filter; consistent with decision 10 stripping `sort_by`).
   `build_filter_summary(..., list_url_name=<create URL>`, `region_url_name=<create region URL>)`
   supplies `filter_count`, `filter_errors`, `label_state`, `active_filters`, and an explicit
   `filter_clear_url` pointing at the bare create URL. **Clear all resets the whole create
   state**, including the typed title and decimal separator; no URL assembly preserves them. That
   is deliberate: less code for a destructive action. The sidebar template's default is
   `fundingrequests:list` (`fundingrequest_filter_sidebar.html:1-3`), so the view must supply the
   create URL explicitly. The region view uses `ListRegionMixin` with `list_url_name=<create URL>`
   and the `_push_url` whitelist from decision 5. The region response swaps the sidebar form's
   contents out of band (`hx-swap-oob="innerHTML:#filter-sidebar-form"`) so widget state stays
   server-owned, plus the toolbar count, the chip row, the period fields, and the create-state
   card (count and preview rows, never `filter_count`). The title/parameters panel sits outside
   the region and is never swapped.
   **The create page renders the shared chip row.** With no native-mode cost left, the chips come
   with the shared rail and give one-click removal while the count updates live; the list and
   reporting pages already behave this way. The shared `filter_active_filters.html` partial is
   **not changed**: no `{% if active_filters %}` guard is added, so the create page keeps the same
   empty wrapper as other filter-less pages. That avoids touching list/reporting/invoices. The
   detail page keeps its own chips (decision 9).
8. **Submit mechanics — filters in the URL, export parameters in the body.** The generate action
   is a separate POST form that **omits the `action` attribute**. With no action, the browser
   resolves against the current document URL and keeps its query string; htmx's `pushUrl` updates
   that document URL via `history.pushState`, and a POST preserves the action URL's query (only a
   GET replaces it). The handler binds `FundingRequestListFilterForm(request.GET)` directly, the
   same form the region uses; the stored-row normalizer is not involved. It validates only
   `title` and the interim `decimal_separator` with a dedicated two-field
   `FundingRequestCSVExportCreateForm` (`exports/services/fundingrequest_csv/create_form.py`):
   `title` required, `max_length=255`, stripped; `decimal_separator` optional. The sidebar form
   owns filters. Its two field errors render inline in the export panel, not in the old shared
   error list. Title and `decimal_separator` are read from **the POST body only**: their GET copies
   exist for prefill and URL state and are never used for validation or persistence. A cleared
   title therefore posts blank even if the URL still carries the old value. No filter inputs are
   posted, so no hidden filter state has to be mirrored or re-synced after a region swap, and no
   JS action-sync listener is needed. The region's pushed URL and the POST URL are therefore the
   same state by construction for filters, including `search_term` (the toolbar input is part of
   the region request's `hx-include`, and the whitelist keeps it in the pushed URL). **Accepted
   race:** clicking Generate while a region request is in flight posts the last completed pushed
   URL, not the pending edit; preview and POST still agree on that completed state. No submit
   guard is added.
   Success: standard PRG redirect to the detail page. Validation failure: full-page re-render;
   title/decimal errors render in the panel, period errors render in the sidebar's inline
   `filter_date_error.html` slot (decision 4, never copied into the panel); posted title and
   decimal are echoed, filters stay in the URL. The hard rules are `title` and **both period
   bounds** (decision 4); every filter is optional. `decimal_separator` remains an export-only
   stored key until CSV handling is unified (decision 14).
9. **Detail page reuses the chip machinery — after a params refactor of the builder.** **As built:**
    the chip-builder params refactor landed, but the CSV detail page uses key/value rows
    (`_applied_filter_rows`), not chips. The chip
   infrastructure is `request.GET`-bound today: `ChipBuilder.__init__(request, …)` stores the
   request and every read goes through it (`listfilters.py:203,209,215,246`), remove URLs derive
   from `params_without(request.GET, …)` (`listfilters.py:275`), and both `build_filter_summary`
   variants read `request.GET` directly (`fundingrequests/filters.py:104`,
   `invoices/views/inspect.py:49-63`). On the detail page the filters live in the DB row and the
   GET is empty — as-is, it would render zero chips. So the shared builders change signature from
   `request` to `params: QueryDict` — `ChipBuilder(params, …)`, both `build_filter_summary`
   variants, and `remove_value_url` — the three request-bound pieces, changed together so remove
   links stop being request-bound (`params_without` is already params-based,
   `listfilters.py:258-265`, and needs no change; `remove_value_url` is called only at
   `listfilters.py:184,187`) — and the existing callers (fundingrequests list, reporting page,
   invoices list) pass `request.GET`. Mechanical, a handful of call sites, and it is the actual
   reuse win: the
   same chip code then serves URL state and stored state. `partials/filter_active_filters.html`
   gets two call shapes, not a flag: region pages pass `filter_list_id`/region URL and keep the
   existing htmx anchors; the detail page omits them and renders plain `href`s. The CSV detail
   page renders the persisted filters through the refactored builder against the create URL
   names, with plain anchors: each chip's remove URL becomes an "adjust this filter" affordance
   that removes it and lands back on the create page. This replaces the CSV call sites
   of `build_applied_filters` and `create_redo_url`. Both functions and
   `build_filter_summary_context` remain unchanged for OpenCost
   (`opencost/views.py:19-20,122`, `templates/opencost/report_detail.html:35-41`); OpenCost is
   outside this plan's scope. The "reuse filters" link is simply
   `reverse(create, query=normalized params minus title)`, so the title starts blank
   (decision 13). The `regen` view rebuilds via
   `FundingRequestListFilterForm(normalized).search_params()`, reads the stored
   `decimal_separator`, and calls
   `export_fundingrequests_to_csv(params, decimal_separator=…)` — the only genuinely CSV-specific
   code that remains.
   The list item and detail period line use a `FundingRequestCSVExport.period_text` property that
   reads `start_date`/`end_date` with a `period_start`/`period_end` fallback; no per-row DTO
   validation (decision 13).
10. **Link helper and the two export links.** One generic helper in `listfilters.py` (next to
    `params_without` and `build_url`, which compose it): `filter_carry_url(request, url_name, *,
    strip)` — `build_url(url_name, params_without(request.GET, *strip))`. Callers pass their own
    strip set; templates render a context var (the repo pattern — `params_without` is
    Python-only and `{{ request.GET }}` does not interpolate as a querystring; cf.
    `drilldown.list_view_url` consumed as `{{ list_view_url }}`).
    Both the funding-request list and the reporting page get a **CSV export** action in
    `page_actions`, beside the existing cross-link, built with
    `strip=DISPLAY_STATE_PARAMS | {"sort_by"}` — the canonical set from
    `reporting/factcache.py:44-50` already contains `page`. This avoids confusion with the
    statistics page's per-table “Export CSV” action. Note the statistics→list direction already
    exists (`reporting.html:6-13` via `DrilldownLinks`, `drilldown.py:132-135`).
    The anchor is one shared `{% partialdef export_link %}` in
    `fundingrequests/fundingrequest_list.html`. Both htmx pages re-render it OOB from their region
    responses (`fundingrequest_filtered_list.html`, `reporting_region.html`) with
    `hx-swap-oob` gated on a flag. The list region context supplies the URL structurally —
    `FundingRequestListRegionView` extends `FundingRequestListView`, so `get_context_data`
    computes it from the current GET. A date-less arrival lands on the export page with no period;
    the count is not shown until both bounds are present (decision 12), so the statistics page's
    default current-year period is not silently borrowed.
11. **Validation behavior follows the sidebar, not the old form.** Invalid filter values are
    dropped with their chip kept removable (`FundingRequestListFilterForm` contract); no
    per-filter error UI is carried over. Stated behavior changes vs today: the filter set widens
    to the sidebar's facets, per-field filter errors disappear, and the `"Unnamed CSV Export"`
    fallback is replaced by the required title. The both-dates-required rule is unchanged.
12. **Preview count is exportable-only and performance-gated.** The create region computes one
    `fq.search(*fq.build_criteria(form.search_params())).count()` only when the form has no errors
    and both period bounds are present; otherwise it renders an explicit “set a period” / “fix
    filters” state with no number. The result is `preview_count` and `preview_rows`, rendered once
    in the create-state card inside `#csv-create-region`; `filter_count` remains the chip badge.
    `fq.search()` applies `.distinct()`, so the count matches the fetched request set.
    Wording stays request-scoped (“N requests match”) — the detail page's `record_count` counts
    CSV rows, and flatteners emit multiple rows per request, so the two legitimately differ. The
    count is automatic on every filter interaction. **Merge gate:** p95 ≤ 500 ms server-side for
    the complete create-region request at a production-sized dataset. Dev baseline: 2,755
    funding requests, `fq.search(...).count()` ~12 ms warm / ~48 ms cold; the 2.4–3.5 s figure
    belongs to the statistics facts pipeline, not this count. If the region misses the gate, add
    URL-keyed count caching and a 500 ms debounce before considering any UX change; never
    reintroduce a button.
13. **Title, reuse and period display.** `title` is required end to end: the Django form rejects
    blank, the template marks it required, and the `"Unnamed CSV Export"` fallback is deleted. It
    rides the create URL so a filter update preserves it, and it is also posted; the POST body is
    authoritative on create. The detail page's “reuse filters” link carries the normalized filters
    but not the title, so a new export gets a new name. Title is stored as
    `FundingRequestCSVExport.name`, never inside `filters`.
    `FundingRequestCSVExport.period_text` renders the period on the export-list row. It reads
    scalar `start_date`/`end_date` first, falling back to scalar `period_start`/`period_end` for
    legacy rows, with key lookups only and no per-row DTO validation or list unwrapping. The detail
    page no longer renders a separate period line: the applied-filter rows show `Start Date` and
    `End Date`. A hypothetical both-keys row uses the new keys; no write path produces one.
14. **CSV handling is out of scope for this revision.** The per-export `decimal_separator`
    dropdown and its stored key remain an explicitly temporary export-only parameter. German is
    the default and is preselected on the create page; English is selectable. The field is
    optional: an omitted or blank value omits the stored key and resolves to German, while an
    explicit choice is stored in `filters`. Regen reads the stored value into the separate
    `decimal_separator` argument of `export_fundingrequests_to_csv`; the field is **not** added to
    `FundingRequestSearchParams`. This plan does not adopt `CsvFormat`, snapshot storage or the
    shared CSV producer. The newer `specs/csv-format-preference.md` removes the dropdown and the
    stored key later; those amendments must land with that CSV work, not here.

## Work slices

All slices are complete.

1. **Params refactor** — done (`fundingrequests/forms.py`): extract
   `search_params(*, date_override=…) -> fq.FundingRequestSearchParams`; `search_criteria()`
   delegates and returns `(fq.build_criteria(params), sort_order)`. Call sites that need only
   criteria use `fq.build_criteria(form.search_params())`; export call sites use
   `export_fundingrequests_to_csv(params, decimal_separator=…)`. `decimal_separator` is a separate
   argument, not a field of `FundingRequestSearchParams`. This contract is fixed here so slices 2,
   3 and 5 do not invent their own spellings. No behavior change; statistics compare path keeps
   working.
2. **Persistence cutover + legacy normalizer + mapper gate + period line — done.**
   `_generate_csv_from_filters` switches to
   `FundingRequestListFilterForm(normalized, labels=list(Label.objects.all()),
   contracts=list(Contract.objects.all()), vocabularies=GlobalPreferences.preloaded()).search_params()`
   and passes the stored `decimal_separator` as the separate argument to
   `export_fundingrequests_to_csv`; `normalize_stored_filters` handles both vocabularies, and its
   **docstring carries the sunset intent** (from decision 3): it is a compatibility waypoint whose
   conversion core is the body a future data migration should run over
   `FundingRequestCSVExport.filters`, at which point the shim, its dual-vocabulary tests and the
   CSV→DTO dependency are deleted. The CSV mapper's funding-source gate moves from the singular
   `params.funding_source` to any-of over the selection list (decision 3). The `period_text`
   property and the list-row template read land here, so the old and new keys render before any
   new-vocabulary write. Unit tests assert a legacy row normalizes and regenerates
   byte-identically. The still-live old create page keeps writing old-vocabulary rows, but its
   direct `export_fundingrequests_to_csv(dto)` call (`fundingrequest_csv_views.py:154`) is adapted
   to `export_fundingrequests_to_csv(dto.to_params(), decimal_separator=dto.decimal_separator)`;
   only the old create page's storage vocabulary remains old until slice 3. The singular
   funding-source fallback keeps its invoice gate correct during this interim.
3. **Create page htmx region, panel and URL-based POST — done.** New page view and region view under
   `exports/views/fundingrequest_csv_views.py`, templates under `apps/templates/exports/`:
   the page renders an Export Parameters card (title, decimal separator, period fields) above a
   filter card containing the complete shared filter layout. Cancel/Generate sit at the page
   bottom. The region uses `ListRegionMixin` with `list_url_name=<create URL>`, overrides
   `_push_url` with the whitelist (decision 5), swaps the sidebar contents, chips, period fields,
   and the create-state card (count plus first ten preview rows) OOB. The search input stays in
   the toolbar form; the shared trigger and `hx-include` carry it into the region GET and the
   pushed URL. Add the optional `filter_hx_include_extra` string to the shared layout so the
   create page includes `#id_title`, `#id_decimal_separator`, and `#csv-period-form`;
   list/reporting pass nothing. The POST form omits `action`, so the browser resolves it against
   the live document URL at submit time; no JS listener. The handler
   binds `FundingRequestListFilterForm(request.GET, labels=list(Label.objects.all()),
   contracts=list(Contract.objects.all()), vocabularies=GlobalPreferences.preloaded())` directly
   (the stored-row normalizer is not applied) and validates `title`/`decimal_separator` with the
   dedicated `FundingRequestCSVExportCreateForm` bound to `request.POST`; those two values come
   from POST **only** (GET copies are prefill and are ignored for persistence and validation). It
   persists the new-vocabulary `filters` via
   `persisted_filter_params(request.GET, decimal_separator=cleaned["decimal_separator"])`, generates
   via `export_fundingrequests_to_csv(params, decimal_separator=…)`, and redirects. Title is required;
   both period bounds are required on POST only (decision 4). Strictness is per binding: the
   POST-time filter form is the strict instance; the GET render/region form stays lenient. Period
   errors stay on the sidebar date widget; the panel owns title/decimal errors only. The
   browser-level parity test proves action resolution. The p95 ≤ 500 ms count gate remains a
   deployment measurement; no new production-sized p95 was recorded in this pass. **This slice
   does not ship before slice 5's detail reader**: the first new-vocabulary write and the CSV
   detail reader are one deploy unit.
4. **Links — done.** One shared `export_link` partialdef in
   `fundingrequests/fundingrequest_list.html`, rendered as **CSV export** on the funding-request
   list and included by the reporting page, via `listfilters.filter_carry_url` (decision 10;
   strip set `DISPLAY_STATE_PARAMS | {"sort_by"}`). Both region responses re-render the anchor
   OOB. The list→statistics link was already implemented.
5. **Chip-builder params refactor + detail filter rows — done** (decision 9): `ChipBuilder`, both
   `build_filter_summary` variants and `remove_value_url` switch from `request` to
   `params: QueryDict`; existing callers pass `request.GET` (list, reporting, invoices **and the
   create page/region added in slice 3** — their rendered chips must stay identical).
   `partials/filter_active_filters.html` gets two call shapes instead of a flag: region pages keep
   htmx anchors; the detail page omits the region URL and renders plain hrefs. The shipped CSV
   detail page renders normalized stored filters as key/value rows (`_applied_filter_rows`), not
   chips; the reuse link is the create URL with normalized params minus title. Drop the CSV call
   sites of `build_applied_filters` and `create_redo_url`; keep both functions and
   `build_filter_summary_context` for OpenCost. Pin `period_text` for both vocabularies on the
   list row. **Paired with slice 3**: CSV detail reads the persisted filters from the first
   new-vocabulary row.
6. **Cleanup (CSV path only) — done.** `FundingRequestFilterForm`,
   `current_filters_from_post`, `parse_current_filters_to_context`-for-CSV and the export-specific
   use of `exports/generate_export_form.html` become dead for the CSV create page. The filter
   fragments (`fundingrequests/forms/*.html`), the form itself and the services stay — OpenCost's
   generate page still uses them (`opencost/views.py:27-33,195-236`). Remove only what no
   remaining caller uses. The shipped cleanup also removed the CSV export-side singular
   `params.funding_source` bridge; the field itself stays for OpenCost and the query layer. Two
   couplings constrain the deletion: (a) `filter_form.py` imports
   `MULTI/SINGLE_VALUE_FILTER_FIELDS`/`filter_field_label` from `filter_display.py`, and the DTO
   imports `FilterCleanedData` from `filter_form.py` under `TYPE_CHECKING` — a cycle, and since
   the normalizer keeps the DTO alive on the CSV side, the trio moves or stays **as a unit**;
   (b) `tests/exports/test_export_reuse_filter.py` imports `assert_current_filter(s)` from
   `tests/opencost/helpers.py` (helpers parsing the old form's prefill markup) — the rewritten
   CSV reuse tests get their own assertions instead, and the helpers stay OpenCost-only.
7. **Tests — done** (see below).

## Preview count

Computed in the create region — the same request already validates the form and builds criteria —
as one extra `fq.search(*fq.build_criteria(form.search_params())).count()`, but only when the form
has no errors and both period bounds are present. Otherwise the region renders the explicit
“set a period” / “fix filters” state and no number (decision 12). `fq.search()` applies
`.distinct()` itself, so the count matches the fetched request set. It refreshes automatically on
every filter change through the shared htmx triggers; there is no Apply button. Wording stays
request-scoped (“N requests match”) — the detail page's `record_count` counts CSV rows, and
flatteners emit multiple rows per request, so the two numbers legitimately differ.

The automatic count is a performance commitment. Merge gate: p95 ≤ 500 ms server-side for the
complete create-region request at a production-sized dataset. Dev baseline: 2,755 funding
requests, `fq.search(...).count()` ~12 ms warm / ~48 ms cold. If the region misses, add
URL-keyed count caching and a 500 ms debounce; do not reintroduce a button.

## Risks / notes

- The persistence vocabulary is now the sidebar's GET names. That is the point (one schema), but
  it makes the `filters` JSON less self-describing than the typed DTO — mitigated by the detail
  page rendering it through the same form/chips, so display can never drift from the schema.
- Legacy compatibility lives in the normalizer (the explicit requirement): both vocabularies
  must stay accepted, like `DateRangeField`'s aliases. The conversion must round-trip (legacy
  dict → normalized → `search_params()` → same criteria as the old `dto.to_params()` path).
  Assert byte-identical regen on a legacy row in the normalizer tests, not just key mapping.
- Read-time compat is not rollback-free — it scopes the breakage. If the release is reverted
  after the new write path has run, the old DTO reader (`extra="ignore"`, `dto/filters.py:50`)
  hits form-vocabulary rows written by the new code: overlapping keys (identical names, same
  value formats) still validate, the new facets are ignored, the date range is lost, and a
  list-valued `funding_source` raises a pydantic `ValidationError` (DTO field is scalar) → regen
  **500s** for exports created while the new code was live; re-deploying heals them. It is *not*
  a silently unfiltered CSV — the overlapping keys keep filtering. (The migration alternative
  breaks regen for *all* exports on rollback and needs a lossy reverse migration — see decision
  3's sunset note.) Pin with a test asserting the old reader's behavior on a realistic
  form-vocabulary row: partial filters retained, dates lost, `funding_source` list →
  `ValidationError`.
- The statistics page's display-state params (`tab`, `compare*`, `resolution`) and the list
  page's `sort_by`/`page` must not leak into the create URL (helper strips them).
- No `filter_native` flag is added. The only shared-partial change is one optional
  `filter_hx_include_extra` string on `filter_layout.html`; list/reporting/invoices pass nothing
  and render unchanged. The create region must swap the sidebar form's contents OOB, not the form
  element, because htmx binds its `change from:#filter-sidebar-form` trigger to that element.
- `_push_url` must not inherit `request.GET` verbatim: page/sort/per_page, display state and
  remote-search helper keys must be stripped, or they reach the URL and stored filters. Title and
  `decimal_separator` are explicitly included; `search_term` stays because the toolbar form is in
  the region request's `hx-include`.
- The POST form must not carry a server-rendered action: `request.get_full_path()` or a static
  `{% url %}` goes stale on the first htmx push and silently exports the arriving filters. Omitting
  `action` resolves against the live document URL at submit time, and POST keeps that URL's query.
  Pin it in `uitests`, not a Django request test: change period A to B in the sidebar, click
  Generate, and assert the stored filters and CSV carry B.
- Accepted timing window: Generate during an in-flight region request posts the last completed
  pushed URL. The preview shown is that same completed state, so no submit guard is added.
- The automatic count runs the shared criteria pipeline on every interaction. Its cost is
  unmeasured until the performance gate in decision 12 is run; do not promise live updates before
  that measurement.
- `decimal_separator` riding inside `filters` is deliberate during the interim (regen fidelity);
  regen must not feed it into the form (unknown key → ignored harmlessly). It is passed as a
  separate argument to `export_fundingrequests_to_csv`, never added to
  `FundingRequestSearchParams`. `specs/csv-format-preference.md` removes both later.

## Follow-up (out of scope, sequenced next)

The reuse ceiling here is set by what this plan deliberately fences off: `exports/services/filter_form.py`
(136 lines), `exports/services/filter_display.py` (182 lines) and the filter sections of
`exports/generate_export_form.html` survive only because OpenCost's generate page still consumes
them (`opencost/views.py:27-33,195-236`) — this plan removes the CSV export's private filter
schema but cannot delete that machinery. The step that turns this plan's +170 net negative is
moving OpenCost's generate page onto the same shared sidebar and form. Its date semantics differ
(invoice date via `Q(date__range=…)`, `invoices/invoice_query.py:96`, versus
`FundingRequest.request_date`), so it needs its own period field — not its own schema. After
that, `filter_form.py`, `filter_display.py` and `generate_export_form.html` become deletable and
`ExportFiltersDto.from_form_data` loses its last caller (its two callers today:
`fundingrequest_csv_views.py:134` and `opencost/views.py:210`). **`ExportFiltersDto` itself
survives**: the read-time normalizer depends on `model_validate`, the field definitions and
`_csv_list` for as long as pre-cutover rows exist (the compat requirement in decision 3) — only
the eventual row migration from decision 3's sunset note retires that dependency. Deleting the
DTO in this follow-up would silently break regeneration of every pre-cutover export and
OpenCost report row.

OpenCost divergence inventory for that follow-up (verified in `opencost/data_aggregation.py`):

1. **Period applied in three places, none of them `request_date`.** Invoices filter on
   `Invoice.date` + hardcoded `PaymentStatus.Paid` (`:238-244`); contract attachment is bounded
   by year (`contract_year__gte=start_date.year`, `:147-149`); the request-side criteria
   explicitly strip the range (`without_date_range()`, `:346`). OpenCost keeps its own date
   plumbing — the sidebar supplies values, not criteria. Additionally, `OpenCostReport` carries
   **real model columns** `period_start`/`period_end` (written at generate,
   `report_service.py:79-83`; read by the detail/list templates `report_detail.html:27`,
   `report_list_item.html:46`, the transformer's period lookup
   `transformers/contract.py:88-92`, and the invoice-list links). Unifying the persisted JSON
   vocabulary leaves that column write/read path standing — the follow-up must decide whether
   the columns keep being derived from the (now form-vocabulary) filters or become a small
   extraction from the normalized params.
2. **Facet leakage is a semantic decision, not wiring.** The request-side intersection
   (`_get_filtered_fundingrequest_publication_ids`, `:342-354`) already honors the facets
   OpenCost's current form exposes (`processing_status`, `publication_type`, `payment_methods`,
   `open_access_type`, `publication_states`, `labels`, `funding_source`,
   `generate_export_form.html:39-47`). The sidebar would make ~10 more facets reachable
   (`subject_area`, `publication_type_concept`, `license`, `institution`, `journal`, `publisher`,
   `funder`, `cost_type`, `exclude_labels`, `invalid_contract_years`) — each silently constrains
   the publication set behind an invoice-scoped report. Deciding which are meaningful **is** the
   work; the mechanism (`build_criteria`) is shared already.
3. **Funding source changes cardinality and join path.** Today the singular
   `params.funding_source` narrows the **invoice** query (`report_service.py:92`); the sidebar's
   multi-valued field lands on `funding_sources` → request-side criteria only. The integration
   must map the sidebar value to both sides or accept changed report membership.
4. **`contract_name` → `params.contract_id`** needs a direct rename once the DTO bridge is gone.
5. **Shared in OpenCost's favour:** both bounds required (`report_service.py:72-75`) matches
   decision 4's rule; `payment_status` and `decimal_separator` are not rendered for OpenCost
   today (`opencost/views.py:246-247`) and stay out — `decimal_separator` is in fact inert in the
   whole OpenCost pipeline (nothing in `data_aggregation.py`/`transformers/` reads it; it exists
   in the shared params only for `export_service._format_money_value`).
6. **Storage cutover is OpenCost-safe by construction**: OpenCost's regenerate never reads its
   stored filters (pinned by `tests/opencost/test_regenerate_service.py` — stale filters survive
   untouched), nothing in `exports/` reads `OpenCostReport`, there are no cross-FKs, no shared
   signals (the only signal is CSV-internal, `exports/signals.py`), no admin/management-command/
   fixture writers of either `filters` column, and the chip infrastructure
   (`listfilters.py`/`fundingrequests/filters.py`) is not imported by `opencost/` at all. The
   dominant OpenCost hazard is slice 6's cleanup touching shared services prematurely — hence
   "remove only what no remaining caller uses". `contract_year` is currently dead on **both**
   create pages (the old form has the field but `generate_export_form.html` renders no input);
   it goes live only via the sidebar.

## Diff and line-count accounting

**Repo-wide diff estimate** (tests ≈ 65% of it):

| Slice | Content | Net ± | Churn |
|---|---|---|---|
| 1 | `search_params()` refactor (`fundingrequests/forms.py:728-769`) | +5 | ~45 |
| 2 | Normalizer (~38 incl. sunset docstring) + regen cutover + mapper gate + `period_text` | +55 | — |
| 3 | Create region (~80) + page/panel templates (~80) + URL-based POST + count | +170 | — |
| 4 | Link helper + 2 template links | +26 | ~40 |
| 5 | Chip-builder params refactor + detail chips + period-display fix; delete CSV call sites of `build_applied_filters`/`create_redo_url` | −20 | ~100 |
| 6 | CSV cleanup in views | −25 | — |
| **Production + templates** | | **≈ +200 / −45** | **~185** |
| Tests | new ≈ +435 (normalizer, create view incl. redisplay, both-bounds, rollback, POST/URL parity, auto count, link helper, regen, mapper gate, period display); rewritten ≈ −380 (`fundingrequest_csv/test_views.py` ~300, `test_export_reuse_filter.py` ~80) | **≈ +435 / −380** | **~815** |

**Total ≈ 1,050 lines** (range 950–1,150). The CSV cutover deletes almost no test code — it adds
coverage and rewrites the CSV view/reuse tests; `test_filter_form.py`, `test_export_filters_dto.py`
and `test_applied_filters.py` stay in place (their subjects survive as OpenCost code).

**CSV-pipeline-attributable active lines** (the reuse result; attribution of the shared files is
a judgment split):

| Before | Lines | | After | Lines |
|---|---|---|---|---|
| Create view + `_export_form_context` + `_generate_csv_from_filters` | ~70 | | Create view (GET + POST + count + context) | ~130 |
| CSV share of `filter_form.py` | ~70 | | Page template + panel partial | ~110 |
| CSV share of `filter_display.py` | ~80 | | `normalize_stored_filters` (mandated compat) | ~38 |
| CSV share of `ExportFiltersDto` | ~80 | | `period_text` property | ~10 |
| `generate_export_form.html` | ~70 | | Link-helper share | ~10 |
| Applied-filters/period template blocks | ~15 | | Detail chips block | ~10 |
| **Total before** | **≈ 385** | | **Total after** | **≈ 310** |

Net **≈ −75 to −90** on the pipeline's own active lines — while gaining the ten facets, the
match count and the deep-linking. The "after" column contains no schema, no form, no prefill
plumbing and no display projection: all of it is the shared `FundingRequestListFilterForm` +
sidebar machinery. The repo-wide diff reads positive only because the shared halves
(`filter_form.py`, `filter_display.py`, `generate_export_form.html`) stay on disk for
OpenCost (follow-up section above); once OpenCost migrates, those die entirely and the repo-wide
count turns clearly negative too. The DTO is the exception: it survives as the normalizer's
legacy decoder until the row migration in decision 3's sunset note. If the shared-file
attribution is contested, the narrow
defensible statement: the CSV pipeline's privately-owned filter machinery goes from ~140 lines to
~0, replaced by ~60 lines of panel/UI, with the normalizer (+38) as the only mandated addition.

## Test plan

Run in the django container; DB suites are parallel via xdist (`--reuse-db`, no schema change and
no data migration → no `--create-db`):

```
docker exec -w /app coda_local_django uv run pytest tests/exports tests/reporting tests/opencost tests/fundingrequests tests/invoices -q
```

(`tests/reporting` and `tests/opencost` are in the list because slice 1 touches the compare path
and the cleanup slice changes what OpenCost imports.)

The POST/URL parity case is browser behavior and runs under `uv run poe uitests`, not the pytest
command above. AGENTS.md warns that `poe uitests` (and any LiveServer/transactional run) wipes
the fixture-seeded rows from the reused test DB; after it, rerun DB suites with `--create-db` or
the next run fails with `...LinkType.DoesNotExist`-style errors that look like code regressions.

- Legacy normalization: stored rows in the old DTO vocabulary normalize to the form vocabulary —
  including one with a scalar `funding_source`, one with a comma-joined multi-value field, and
  one without `decimal_separator` (asserting no `"."` gets stamped in), plus an empty-`filters`
  row passing through unchanged; after normalization, regen
  produces a byte-identical CSV for each (the round-trip test per the risk note — this is also
  what proves the singular→list funding-source criteria rewrite). A row already in the new
  vocabulary passes through unchanged, and detail-page chips render for both vocabularies. Keep
  `tests/opencost/test_report_service.py`'s legacy-format pin (comma-joined `payment_status`,
  string `contract_name`) unchanged — it is the second load-bearing proof of the DTO decoding the
  normalizer reuses.
- Mapper funding-source gate: an export created with a `funding_source` selection attaches only
  invoices carrying that funding source (the `mappers.py` gate, not just the criteria) — created
  CSV must equal a legacy-vocabulary export of the same filters, per request invoice rows
  included.
- Rollback failure mode (documents the coupling constraint): the old DTO reader against a
  realistic form-vocabulary row — overlapping keys still validate, new facets ignored, date range
  lost, list-valued `funding_source` raises `ValidationError` (regen 500s, not silently
  unfiltered). Proves why the normalizer and the regen cutover share a deploy unit.
- Both-bounds requirement (decision 4, POST-only enforcement): POST with only `start_date`
  (and again with only `end_date`) → full-page re-render with the date error in the widget's
  inline slot (no chip — `filter_errors` has no template reader), no export row created; POST
  with both bounds → export created, persisted JSON carries both `start_date` and `end_date`.
  Landing-GET is lenient: a pristine empty GET renders clean (no spurious required error) and the
  region shows the explicit “set a period” state with no count; a one-sided landing also shows no
  count (decision 12), and POST is the authority that rejects it.
- Form refactor: `search_criteria()` output unchanged for a representative GET param set,
  including the reporting `date_override` path.
- Create page GET: a list-page querystring (incl. `labels`, `search_term`,
  `start_date`/`end_date`, a subject-area facet) prefills the shared sidebar, the title rides the
  URL, and the count includes the `search_term` criterion. The region request and pushed URL carry
  the toolbar search input via the shared `hx-include`; no native association flag is involved.
- Automatic count: a filter change (sidebar and search) updates the create-state card (count plus
  preview rows) inside `#csv-create-region` without a reload; `preview_count` is distinct from the
  chip `filter_count`; an invalid filter or missing/one-sided period renders the explicit state
  with no number, not an unfiltered total. The create page renders the shared chip row; the shared
  empty active-filters wrapper is accepted (no cross-page guard).
- Shared layout: with `filter_hx_include_extra` empty, list/reporting/invoices render unchanged;
  the create page's real region request carries title and decimal separator, so both survive in
  the pushed URL. A network-level assertion verifies the include, not just the attribute string.
- **POST/URL parity (the load-bearing `uitests` case)**: in a real browser, arrive with period
  A, change to period B and a search term via the sidebar, then click Generate. Assert the stored
  `filters` and generated CSV carry B and the search term, not A, and that the POST body contains
  no filter keys. Add a template assertion that the POST form carries no `action` attribute.
  A Django request test cannot cover this: empty-action resolution is browser behavior.
- Create POST contents: title is required; blank title re-renders with the error and echoes the
  posted title/decimal; stored `filters` are whitelisted (no `title`, CSRF, `journal_q`-style
  helper keys, `page`, `sort_by`); `decimal_separator` is stored during the interim. Detail page
  renders the persisted filters as chips; “reuse filters” re-prefills filters and
  `decimal_separator` but leaves the title blank; list item and detail period line render
  non-empty for both vocabularies (`period_text`).
- Persisted filters: `persisted_filter_params` emits the mixed shape — scalar `start_date`,
  `end_date`, `search_term`, `contract_name`, `contract_year`, `publication_type`,
  `invalid_contract_years`, `decimal_separator`; lists for labels, statuses, methods, states and
  facets. It preserves raw invalid values for chips, drops
  `title`/`compare*`/`compare_range`/`sort_by`/`page`/`per_page`/display/helper keys, and omits
  empty values. Detail chips/reuse normalize both shapes: new mixed scalars wrapped into a
  `QueryDict`, legacy rows via the DTO; `period_text` reads the new scalar keys.
- Title/decimal precedence: seed the URL with an old title/decimal, post a different title or a
  blank one; assert only the POST value validates and persists. A blank POST title rejects even
  when the URL carries an old title; a non-blank POST value wins over the URL's stale copy.
- Create form: blank/whitespace-only title invalid; >255 invalid; empty decimal cleans to
  `None`; invalid decimal choice invalid; both errors render inline in the panel; a valid POST
  stores only `title` and `decimal_separator` from the body.
- Labels: the create page offers a label with no attached requests; a POST with `labels`/
  `exclude_labels` restricts the CSV; a legacy row whose stored label no longer has requests
  still regenerates with that criterion and renders the chip.
- Links: **CSV export** appears in `page_actions` on both list and reporting pages through one
  shared partial, and both anchors re-render OOB with the current filters. The URL whitelist is
  authoritative after the strip: `compare*`/`compare_range`/`sort_by`/`page`/`per_page`/helper
  keys are absent; `search_term` survives.
- Count performance: the create-region count uses `fq.filtered`. The p95 ≤ 500 ms gate remains a
  deployment measurement; this implementation pass did not record a new production-sized p95.
- Clear all: the link is the bare create URL and resets filters, title and decimal separator.
- Normalizer routing: a new mixed row never reaches `ExportFiltersDto`; normalization preserves
  new-only keys (`institution`, `publisher`, `subject_area`, `invalid_contract_years`). A legacy
  row still takes the DTO path. This pins the period-key discriminator against `extra="ignore"`.
- Form-drift guard: enumerate `FundingRequestListFilterForm.base_fields`; exclude the display/URL
  partition explicitly (`compare*`, `compare_range`, `sort_by`, `page`, `per_page`, remote-search
  helper keys such as `journal_q`/`publisher_q`), and map `date_range` to its
  `start_date`/`end_date` widget params. Every remaining filter field must be in the same
  `SINGLE_VALUE_FILTER_PARAMS`/`MULTI_VALUE_FILTER_PARAMS` constants with the correct cardinality
  (not a third copy) and survive `persisted_filter_params -> normalize_stored_filters -> form
  binding`. A stale whitelist or normalizer key map fails instead of silently dropping a
  renamed/added filter. This guard covers storage/cardinality/normalization only; it does not
  touch the region view. The DTO is not included: it is a frozen legacy decoder.
- Create push URL: call the create region's `_push_url` with every filter plus display noise;
  parse the returned query and assert its key set is exactly `URL_FILTER_PARAMS`, with no
  `compare*`/`sort_by`/`page`/`per_page`/helper keys. This is the URL-side guard; the form-drift
  guard above never exercises `_push_url`.
- Regeneration: regen on a new-vocabulary row reproduces the original CSV file contents and
  honors the stored `decimal_separator`.
- Rewrite the existing tests that pin the old contract: `tests/exports/fundingrequest_csv/
  test_views.py` (both-dates POST flow, `filters["period_start"]` — and keep/extend the
  invalid-POST redisplay case: the posted title/decimal and the URL's dates are echoed back, per
  decisions 4 and 8). **Re-key its fixture rows to the form vocabulary** (~16 sites write
  legacy dicts) and **parametrize the regen/detail tests over both vocabularies** — otherwise the
  suite keeps passing through the normalizer alone and a new-vocabulary persistence regression
  (wrong key names, dropped whitelist, missing `decimal_separator`) ships green. The rewritten
  reuse tests assert prefill from the new page's markup, not the old form's.
  `test_filter_form.py`, `test_export_filters_dto.py` and
  `test_applied_filters.py` stay **in place**: their subjects (`FundingRequestFilterForm`,
  `ExportFiltersDto`, `build_applied_filters`) survive as OpenCost code. `test_export_reuse_filter.py`
  is rewritten (old form prefill markup; drops the `tests/opencost/helpers.py` import).
