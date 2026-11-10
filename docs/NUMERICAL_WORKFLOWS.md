# Numerical evidence: tables and scalar comparisons

The vault stores original numerical exports as immutable assets **and** a parsed representation for consulting and comparing results. The saved CFG remains linked to its trace. Parsing is not a replacement for the original file.

## Choose the interpretation explicitly

At capture time choose **Table**, **Histogram**, or **Single value**. The tool does not infer that a label is categorical or a bin interval from its spelling.

- **Table**: `--result table --presentation table`. Display categorical column/row labels and values as a table, even if the result happens to contain only one cell.
- **Histogram**: `--result table --presentation histogram`. The same underlying numerical matrix is interpreted as ordered interval bins and displayed as a distribution plot, with an object-row selector where needed. It is not rendered as a categorical table. The current ordered-bin plot does not claim exact proportional bin widths or density normalization from rounded interval labels.
- **Single value**: `--result scalar`. Validate exactly one measured cell and use the scalar comparison presentation.

New non-scalar numerical captures require an explicit presentation. Old records without one remain readable and offer an interpretation selector rather than being guessed. To change a recorded interpretation, use the browser selector or `edit-view VIEW_ID --presentation table|histogram`; this is revisioned and does not alter the original export.

## Single-trace table

For an already exported Paraver table:

```sh
./build/pa-vault capture \
  --title 'Bytes by transfer direction' \
  --hint 'Communication efficiency' --group 'Data movement structure' \
  --trace /path/to/run.prv --cfg /path/to/transfer-bytes.cfg \
  --kind histogram --data /path/to/transfer-bytes.csv \
  --result table --presentation table --unit bytes --metric 'Transfer volume'
```

Add `--artifact /path/to/transfer-bytes.png` to save a snapshot in the same import. `--data` and `--artifact` have distinct roles and may be supplied together. Existing artifact-only evidence remains readable.

The browser renders data rows and column labels as a table. A Paraver `.csv` can in fact be tab-delimited and can contain trailing tabs, a summary section, or several histogram planes; filename suffix alone does not determine the grammar. Summary rows are not additional measured objects or candidate scalar values.

The patched Paraver **Run → Save evidence…** action captures numerical histogram output directly from its computed state, alongside the CFG and snapshot. It does not need to recompute the histogram with paramedir during capture. This menu requires rebuilding the modified Paraver sources; editing the sources does not modify an existing installed binary.

## One scalar per trace

Capture each view using a histogram CFG that really produces one data cell:

```sh
./build/pa-vault capture \
  --title 'Communication volume across runs' \
  --trace /path/to/run-A.prv --cfg /path/to/scalar-A.cfg \
  --kind histogram --result scalar --label 'Run A' \
  --unit bytes --metric 'Transfer volume'
```

Use the returned evidence ID for subsequent views:

```sh
./build/pa-vault capture --evidence EVIDENCE_ID \
  --title 'Additional run' \
  --trace /path/to/run-B.prv --cfg /path/to/scalar-B.cfg \
  --kind histogram --result scalar --label 'Run B' \
  --unit bytes --metric 'Transfer volume'

./build/pa-vault regenerate EVIDENCE_ID
./build/pa-vault compare EVIDENCE_ID
```

If the numerical exports already exist, supply `--data FILE` for each capture and consult the comparison without regeneration. A single shared CFG is allowed when applicable to every trace, but each view retains its own copy.

Explicit scalar mode rejects a result with multiple data cells/planes or unsupported/malformed numerical data. It never selects the first value, averages across columns, or substitutes a summary total. Without `--data`, scalar capture records the desired mode; the one-cell check occurs when regeneration produces data.

## Labels, units, metrics, and filtering

```sh
./build/pa-vault edit-view VIEW_ID \
  --label '16 GPU experiment' --unit bytes --metric 'Transfer volume'

./build/pa-vault search '' --min-value 1024 --max-value 8192 --unit bytes
```

The browser also exposes per-view metadata editing and numerical filters. Labels identify experiments; units identify quantity scales; metrics identify what was measured. Equal units alone do not make different statistics equivalent. Incompatible or incomplete comparisons are reported rather than silently converted or merged. Filtering bounds are inclusive and apply to one scalar view satisfying all supplied constraints.

Units are not guessed from a bare number. For example, `Average value` in a histogram does not establish whether the data represents bytes, time, or a counter. Set the appropriate units/metric explicitly when the exporter lacks them. Numeric filtering does not perform automatic unit conversion.

## Regeneration and precision

Regeneration uses the saved trace/CFG, refreshes numerical results, and retains metadata overrides and original captures. Existing failure-atomic updates, revision history, trace-change checks, and cancellation behavior continue to apply. PNG regeneration remains outside paramedir's numerical-export functionality.

The parser preserves the original export bytes. Any precision already lost by the producing exporter cannot be reconstructed by parsing. Consult the integration protocol for the capture export's precision policy; externally installed paramedir versions can have their own output-precision limits.

## Verification fixtures

`tests/numerical_fixture.py` authors tiny Paraver traces with one transfer per direction. `tests/test_user_examples.py` uses the **real paramedir** to generate a two-column table and a one-cell result per trace. Those are explicitly synthetic test inputs, not application performance measurements. They validate labeled data preservation, exclusion of summary rows, strict scalar extraction, comparative grouping, metadata editing, numerical filtering, and incompatible-unit warnings.
