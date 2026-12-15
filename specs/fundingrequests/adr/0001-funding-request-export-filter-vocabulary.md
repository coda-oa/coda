# Funding-request export filters use the shared sidebar vocabulary

`FundingRequestCSVExport.filters` persists the funding-request list filter form's GET vocabulary
(`start_date`/`end_date`, multi-valued facets, and the interim `decimal_separator`) rather than the
typed `ExportFiltersDto` vocabulary (`period_start`/`period_end`, scalar `funding_source`,
comma-joined lists). The new shape is mixed: multi-valued filters as lists, single-valued filters
as scalars. Rows written before the cutover remain valid: one read-time normalizer maps the old
vocabulary onto the shared form vocabulary for regeneration, detail chips and reuse links, and
wraps the new scalars into a `QueryDict`; there is no data migration. The alternative — expanding
the DTO to every sidebar facet — would duplicate the schema and still need a second migration when
the export form adopts the shared form. Normalizing at read time keeps the old create page's writes
safe during the interim and makes rollback a scoped compatibility problem instead of a data-loss
problem.

## Considered Options

- **Data migration to the new vocabulary:** makes every row homogeneous, but the reverse mapping is
  lossy (the DTO cannot represent `institution`, `publisher`, `subject_area`,
  `invalid_contract_years` or multi-valued `funding_source`), so rollback would lose filters.
- **Extend `ExportFiltersDto` with the missing facets:** keeps typed persistence, but creates a
  second filter schema and mappings that the shared form already owns.
- **Read-time normalizer, no migration:** chosen. The normalizer is a compatibility waypoint, not a
  fixture; its conversion core is the body a later migration would run, after which the shim and
  the CSV dependency on the DTO can be deleted.

## Consequences

- The persisted JSON is shaped like the create page's URL, not like a typed document. Detail pages
  render it through the same form/chips, so display cannot drift from the schema.
- Old and new vocabulary rows coexist indefinitely until the sunset migration. Both must keep
  regenerating correctly; the normalizer's tests pin both.
- A rollback after the new write path has run leaves form-vocabulary rows for the old DTO reader.
  Overlapping keys still filter, the date range is lost, and a list-valued `funding_source` raises
  a validation error; this is why the normalizer and the regeneration cutover share a deploy unit.
- `ExportFiltersDto` survives as the legacy decoder and for OpenCost; it is not the CSV write
  schema.
