# wxParaver evidence export protocol

The integration is in `wxparaver-4.12.0`, not the CARM reference tree. It adds
**Run → Save evidence…** for timelines, histograms, and window-browser multiple
selections. It does not depend on CARM counters, suitable-app detection, or its
Time Sync file format.

## CLI boundary (important for importer implementers)

Each selected view invokes the following **argument vector**, not a shell:

```text
pa-vault --vault DIRECTORY capture --title TITLE --trace ABSOLUTE_TRACE
  --cfg ABSOLUTE_CFG --artifact ABSOLUTE_IMAGE --kind timeline|histogram
  --hint ORIGINAL_WINDOW_TITLE [--group TITLE] [--evidence EXISTING_ID]
  # Histogram only:
  --data ABSOLUTE_TABLE_CSV --result table|scalar --label "ORIGINAL_WINDOW_TITLE [TRACE_FILENAME]"
  [--presentation table|histogram]  # mandatory for table, absent for scalar
  [--metric CURRENT_STATISTIC] [--unit API_UNIT_LABEL]
```

- `pa-vault` is resolved from Paraver's inherited `PATH`.
- The vault directory comes from inherited `PA_VAULT_HOME`; otherwise a directory
  chooser is shown. Paths passed to the CLI are absolute.
- **The first call omits `--evidence`.** The GUI reads the created evidence's
  top-level `id` string from capture's JSON stdout. Subsequent calls append
  views with `--evidence RETURNED_ID`. An invented ID is never passed. Nested
  view IDs, escaped strings and notes are skipped when reading the top-level ID.
- Each view has its own CFG and image. All commands for a selection use the same
  title and evidence ID. `--hint` is that view's unmodified original title.
  More than one selected view also receives `--group TITLE`.
- The image suffix and encoding follow the existing timeline/histogram save
  preference; do not assume PNG.
- Return zero only after the CFG, image and (for a histogram) numerical table
  have been copied into durable vault storage. Nonzero, including failure to
  start, means staging must be retained.
- Trace files are references; the exporter does not copy or alter them.
- No shell quoting is applied: the `wxExecute(const wxChar *const *argv, ...)`
  overload passes literal arguments. Quotes, whitespace, Unicode, newlines,
  dollar signs, and shell metacharacters are not interpreted.

## Grouping and consistency

The view chooser combines browser-selected windows with visible timeline and
histogram members of their synchronization groups, deduplicates them, and lets
the user choose a subset (all are selected initially). This does not create or
modify synchronization groups. A single ungrouped window needs no view chooser.
After selecting views/title/vault, each selected histogram has an explicit
interpretation dialog identifying its original window title. No interpretation
is preselected. The choices and exact CLI mappings are:

| Analyst choice | CLI arguments |
| --- | --- |
| Table — categorical labels | `--result table --presentation table` |
| Histogram — interval bins | `--result table --presentation histogram` |
| Single value | `--result scalar` (no `--presentation`) |

Every interpretation must be resolved **before any staging directory, CFG,
snapshot, numerical export, or CLI import**. Canceling any dialog (or accepting
without a selection) aborts the whole batch and discards preceding choices.
Timelines never prompt and keep their existing capture protocol. A label that
looks like an interval is not evidence of histogram intent; categorical labels
likewise do not select table intent automatically.

All selected views must have finished calculation/redraw. All CFGs and snapshots
are exported before the first import. Imports run synchronously with wx event
processing disabled; this intentionally blocks the GUI while importing.

Each CFG uses the existing `CFGLoader::saveCFG` dependency traversal, which saves
derived parents, control/data/extra-control windows, functions, filters, and
object selections. Timeline limits are saved as absolute begin/stop times, not
whole-trace or relative limits. Histogram limits and gradient are not reset.

Stock CFG encodes a histogram's analysis interval through its control timeline.
A histogram may have been computed before that timeline was moved. The new,
optional `SaveOptions::timelineTimeRanges` override therefore serializes the
histogram's actual begin/end interval in its exported control timeline without
mutating the live view. The CFG remains compatible with stock Paraver.
This changes the C++ `SaveOptions` layout: **rebuild the kernel and GUI together;
do not link the patched GUI against pre-existing installed kernel libraries.**

## Histogram numerical data

The numerical path uses `Output::createOutput(TOutput::TEXT)` and the existing
`dumpHistogram(model, filename, true, model->getHideColumns(), true, false, false)`.
The last `false` disables recalculation: this traverses the already-computed
histogram, not paramedir, and never re-executes its parents. The selected ordinary
or communication plane, current statistic, horizontal/vertical orientation,
computed object selection, existing semantic column mapping and hidden-column
handling are those supported by **Save Text → selected plane**. Row labels come
from the histogram's computed selection, not a newly applied timeline selection.
A plane with no exportable values produces an empty file and is rejected.

Despite its `.csv` suffix, Paraver TextOutput writes **tab-delimited** text,
including trailing tabs, optional plane labels and blank lines separating the
matrix and totals. The raw file retains Paraver's labeled `Num. Cells`, `Total`,
`Average`, `Maximum`, `Minimum`, `StDev`, and `Avg/Max` summaries. The importer must
separate summary sections/columns from actual measurement cells; they must not
make a one-cell histogram appear multi-cell or become measurements themselves.
The analyst's explicit result/presentation choice is forwarded without inference
from labels or cell count. The GUI does not pick a first cell, synthesize a
scalar, aggregate a matrix, or interpret summary values. A Single value choice
on a non-scalar export is rejected by the importer and retains staging for
recovery; it does not silently discard data. Raw numerical export is identical
for all three choices, including an explicitly chosen one-cell Table.

The snapshot remains the displayed presentation. Numerical export is the raw
statistical matrix, not a pixel/viewport extract: scrolling, zoomed pixel
aggregation/draw modes, visual totals-only presentation, colors, thousands
separators and on-screen decimal/scientific formatting do not redefine its data.
A totals-only screen can therefore have underlying object rows in its export,
just as with Save Text. Summary interpretation and unsupported/ambiguous format
diagnostics belong to the importer; the original export is always retained.

Evidence explicitly enables the additive `TextOutput::setHistogramExactPrecision`
option. It uses general formatting and `numeric_limits<TSemanticValue>::max_digits10`
(17 significant digits for the current double type), preserving finite binary64
values on decimal round-trip, including tiny values that fixed decimals round to
zero. This does not create precision absent from the computed histogram. It also
enables stream errors on open, buffered write and close, so even a nonempty
partial write fails the capture. Legacy Save Text and paramedir calls **do not**
enable this option: preference precision and the existing `-npr` fixed ten-decimal
behavior are unchanged. Regenerating later with an installed paramedir is thus
not guaranteed to preserve the capture's numerical precision. The new option
changes TextOutput's C++ object layout; rebuild kernel and GUI together, as
already required by the CFG SaveOptions change. No additional SaveOptions field
is introduced for numerical export.

`--metric` is the model's exact `getCurrentStat()` string. `--unit` is sent only
when `getUnitsLabel(getCurrentStat())` returns a nonempty string on an ordinary
histogram. Derived histograms omit unit overrides because their kernel API
inherits a parent's units even for products/ratios, which is not a reliable
dimensional label. For example,
`Average value` supplies no units: the exporter must **not** infer bytes from
an event name or integer values. The raw label/unit are not normalized or
converted. The experiment label combines the original window name with the
trace filename; users with identically named traces in different directories may
need to edit labels for disambiguation. The full trace reference remains separate.

The mutable filename returned by the exporter is used, rather than assuming its
requested suffix stayed unchanged. CFG, snapshot and numerical outputs must exist
and be nonempty before import. Numerical paths are made absolute. Any export
exception, absent/empty output or CLI failure retains the entire staging directory.
Each histogram sends one `--artifact` image and one `--data` table, never duplicate
`--artifact` options. Timeline commands do not gain numerical/metadata options.

## Staging and failure recovery

A uniquely named private (0700 on Unix) temporary directory contains
`view-1.cfg`, `view-1.<image suffix>`, `view-1.csv` (histogram only), etc.
It is removed only after every CLI
call returns zero. An export/import failure reports its retained directory and
evidence ID. If earlier imports succeeded, they remain in the vault; this is not
an atomic multi-view transaction. Retry only missing imports with the reported
ID, or inspect existing evidence before retrying an entire batch. Do not delete
staging until recovery succeeds.

## Validation and limits

```sh
/usr/bin/pytest tests/test_paraver_integration.py -q
```

The dependency-free runner is also supported:

```sh
python tests/test_paraver_integration.py -v
```

The structural regression tests were exercised RED before each implementation
slice. The optional native test compiles the actual argv-launch fragment and
checks literal argument round-tripping plus child exit statuses 0 and 7 using an
explicit argv-recording fixture. It also compiles the actual production import
loop and JSON ID reader, and exercises a two-call fixture that rejects an
invented first ID and requires the returned ID on append. The actual production
histogram metadata argument block is compiled into this harness: it verifies
literal numerical paths/labels, metric/unit forwarding, a single `--data`,
all three explicit result/presentation mappings (including no presentation for
scalar), and unchanged timeline arguments. A separate native harness executes
the actual production interpretation-preflight block with scripted dialog
stand-ins: it checks three independent histogram choices, timeline skipping,
canceling the second histogram, and accepting without a selection. It verifies
that neither canceled case reaches staging. This proves control flow, not
interactive widget behavior. Independent native tests
exercise the exact production stream setup for significant-digit round-trips
(including tiny/large doubles), unchanged legacy precision defaults, failed file
opening and late `/dev/full` write failure. These are stream/protocol tests with
an authored metadata fixture, not execution of a live GUI histogram. The wx test uses
`wx-config`, or `PA_VAULT_WX_CXXFLAGS` and `PA_VAULT_WX_LIBS` when set.

The complete patched GUI and matching kernel/API/renderer are now built into
`build-custom/install`, using a private Boost/wxWidgets/SDL SDK extracted under
`.deps/paraver/root` without system installation. An actual isolated GUI session
saved a CFG, valid PNG, and raw categorical table through the real capture menu;
read-back and custom-renderer regeneration preserved the expected fixture values.
The final 69-test regression run passed without skips. This GUI test covers one
categorical histogram capture, not every possible derived/synchronized case.
See [build and verification details](../docs/CUSTOM_PARAVER_BUILD.md). Structural
tests and object compilation alone are still not treated as GUI proof.

CFG4D linked-property metadata follows the existing single-window CFG-save
behavior (CFG4D mode is off); this integration does not add a new linked-property
manager. Derived histogram parent configurations follow Paraver's existing CFG
traversal. A separate evidence CFG is generated for each explicitly captured
view, so synchronized views with distinct intervals retain independent ranges.
