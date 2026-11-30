# Numerical evidence implementation contract

## Analyst-selected interpretation (user refinement)

The analyst explicitly chooses categorical **Table**, interval-bin **Histogram**, or **Single value** at collection; never infer presentation from column label syntax.

- Add `view.presentation`: `table` or `histogram`. CLI `capture --presentation table|histogram` and `edit-view --presentation table|histogram` persist it in revisions.
- A new numerical capture (`--data`) requires a presentation unless explicitly `--result scalar`. An explicit pending `--result table` also requires a presentation. Legacy artifact-only CFG captures and old records remain readable; absence is unclassified, not an implicit table.
- GUI choices: Table → `--result table --presentation table`; Histogram → `--result table --presentation histogram`; Single value → `--result scalar`. Gather all choices before staging/export/import so cancel causes no partial capture.
- Table retains categorical labels and renders a labeled table. Histogram retains ordered interval labels and renders a distribution plot, not a data table. Do not invent exact edges/variable-width densities from rounded Paraver labels; an ordered-bin plot must be labeled as such. Provide row selection for multiple object rows.
- Scalar display/comparison is separate; selecting a table or histogram must not be silently overridden merely because it contains one cell.
- Legacy numerical views without interpretation offer a metadata selector before rendering the matrix. Original asset access always remains available.

Additive extension of existing vault v1 JSON; old records must remain readable.

## CLI

- `capture ... [--artifact IMAGE] [--data NUMERICAL_EXPORT] [--result auto|table|scalar] [--label EXPERIMENT] [--unit UNIT] [--metric NAME] [--presentation table|histogram]`: --data is a separate managed numerical artifact, allowing a snapshot and numerical result in one transaction. Default result auto. Histogram data may be parsed automatically; unknown formats remain raw with a visible diagnostic under auto; explicit scalar must fail on unsupported/ambiguous/multi-cell data. --result scalar/table requires --data or subsequent regeneration (store requested mode if no data yet).
- Existing `regenerate ID` must parse actual renderer outputs and refresh structured results without dropping original captures, experiment labels or explicit unit/metric overrides. Scalar mode must validate across all result tables/planes, not choose the first cell or total. Timeline CSV/legend files are not histogram tables.
- `edit-view VIEW_ID [--label TEXT] [--unit TEXT] [--metric TEXT]` updates those fields and records a revision. Empty values can clear metadata. Scalar/table display units use explicit unit override else export-provided unit; never infer bytes from a bare number or convert unknown units.
- `compare EVIDENCE_ID` returns `{evidence_id, comparable:bool, issues:[], rows:[{view_id,label,trace,value,unit,metric,status,diagnostic}]}`. Every view produces a row; non-scalar or missing values are visible, not silently omitted. Different units/metrics must not be treated as directly comparable or converted silently. Labels default to trace filename.
- `search QUERY [--min-value N] [--max-value N] [--unit UNIT]` supports numeric filtering against parsed scalars. Existing text search behavior preserved. Numeric bounds must be finite, inclusive and validated. An empty QUERY permits numeric-only search. Multiple views: at least one scalar must meet all filters.

## View JSON

Optional metadata: `label`, `unit`, `metric`, `result_mode`.

`numerical` object:
```
{
  "status": "parsed|unsupported|ambiguous|missing",
  "diagnostic": "...",
  "tables": [
    {"columns": ["Device-to-host", "Host-to-device"],
     "rows": [{"label": "GPU 0", "values": [123, 456]}],
     "unit": "bytes", "statistic": "...", "plane": "...",
     "source_artifact": "objects/.../table.csv"}
  ],
  "scalar": {"value": 123, "unit": "bytes", "row_label": "...", "column_label": "...", "source_artifact": "objects/.../table.csv"}
}
```
`scalar` is null unless exactly one data cell exists across exactly one nonempty result table, after separating Paraver summary rows/columns from actual cells. Explicit table mode may leave scalar null even for 1x1. Keep row/column labels, planes, statistic and original numeric precision. Nonfinite or malformed cells cannot become scalars. Summary/total data must not be mistaken for the measurement. Fields absent in old views render as missing structured data, with original asset links still available.

## Paraver

Histogram `Save evidence to PEDRI…` exports raw numerical data from the already-computed current histogram using existing Output::dumpHistogram (selected plane, same hidden-column handling as Save Text), not a paramedir recomputation. Save CFG + snapshot + numerical export and pass --data, the explicitly chosen result/presentation flags listed above, and --label original window name plus trace identifier; pass units/metric only if reliably supplied by API. Preserve original files on failed import. Timelines retain existing behavior. No new SaveOptions ABI change is required beyond the initial evidence-capture extension; the numeric exporter adds an opt-in exact-precision setting.

## Browser

Render parsed numerical tables using textContent/DOM nodes, never innerHTML with exported content. Show scalar comparison table for grouped evidence, with label/value/unit/trace and source links; display incompatibility diagnostics and non-scalar rows. Let user edit per-view label/unit/metric through a fixed allowlisted API endpoint. Support numeric filter controls backed by CLI search flags. Do not claim data is measured when showing authored fixtures. Server continues existing CSRF/Origin/managed-asset protections and shell-free CLI dispatch.
