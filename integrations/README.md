# Paraver integration

The local `wxparaver-4.12.0` source adds **Run → Save evidence to PEDRI…** to timeline,
histogram and window-browser context menus. It exports the current CFG and
snapshot through Paraver's existing routines and imports them using `pedri`.
Histograms additionally export the already-computed selected-plane numerical
table, with raw floating-point precision, as a separate `--data` artifact;
timelines keep their existing CFG/snapshot protocol.

**Run → Add views to existing PEDRI evidence…** reuses the same capture/export workflow,
but selects an existing evidence instead of asking for a new title/hierarchy.
Every import pins the selected evidence, analysis, hint, and group IDs; it never
implicitly moves the evidence. See [append workflow and verification](../docs/EVIDENCE_APPEND.md).

## Use

The matching custom kernel and GUI are installed in `build-custom/install`.
Launch from the project root with `./scripts/paraver-evidence.sh`; close an old
Paraver instance first to avoid forwarding to an unpatched GUI. See
[the custom build notes](../docs/CUSTOM_PARAVER_BUILD.md).

1. Build and install the vault CLI, and put its build/install directory on the
   `PATH` inherited by Paraver.
2. Set `PEDRI_HOME` to your initialized vault directory, or choose the vault
   when prompted.
3. Rebuild **both Paraver kernel and GUI** from this patched source. Do not mix
   the patched GUI with an older installed kernel: the CFG save-options API has
   an additional serialization-only field.
4. Open a trace and configure a timeline or histogram. Right-click and choose
   **Run → Save evidence to PEDRI…**, select synchronized views if offered, enter a title,
   and confirm the destination analysis. The active analysis is initially
   selected, but another analysis can be chosen without changing that default.
   Canceling this choice stops before CFG/image/data export. Browser
   multiselections can also be captured together.
5. For **each selected histogram**, explicitly choose **Table — categorical
   labels**, **Histogram — interval bins**, or **Single value**. There is no
   preselected interpretation. Labels and cell counts do not infer your intent.
   Canceling any interpretation dialog aborts the entire selection before any
   staging, export, or import. Timelines need no interpretation choice.

Table sends `--result table --presentation table`; Histogram sends
`--result table --presentation histogram`; Single value sends `--result scalar`
without `--presentation`. The core importer validates the selected interpretation;
Single value does not silently select or aggregate a multi-cell matrix.

```sh
export PATH="$PWD/build:$PATH"
export PEDRI_HOME="/absolute/path/to/vault"
# Launch the rebuilt Paraver from this environment.
```

No application registration or `pedri --version` probe is required. CARM
counters and CARM's Time Sync feature are not used. The CARM reference source
is unchanged.

See [the export protocol](paraver-export-protocol.md) for exact arguments,
create-then-append JSON behavior, synchronized capture, temporary-file recovery,
build verification, and known limits. For **Save evidence to PEDRI…**, the first import
omits `--evidence`; later views append using the actual ID returned by that import.
For **Add views to existing PEDRI evidence…**, every import supplies the selected existing evidence ID.

Every import also passes the explicitly chosen `--analysis ID`. Analyses are
created/edited in the browser or CLI; Paraver does not invent application metadata.
Create an application analysis before capturing, or fill the metadata on the
default/imported analysis later. Recommendations belong to the analysis and cite
one or more saved evidences, not individual trace files.

## Tests

```sh
python tests/test_paraver_integration.py -v
```

This works without pytest. Native process/protocol tests run when `wx-config`
is available, or when `PEDRI_WX_CXXFLAGS` and `PEDRI_WX_LIBS` specify header
and library flags; otherwise that one native test is explicitly skipped.
The modified GUI, CFG serializer and numerical exporter translation units were
successfully compiled to object files using scratch-extracted development headers.
Native stream tests also verify raw precision and open/late-write failures;
legacy preference/ten-decimal defaults are preserved. Native protocol tests
exercise all three interpretation argument mappings; a scripted-dialog harness
executes the production preflight control flow for whole-batch cancellation and
timeline skipping, without displaying actual dialogs. The complete GUI was then
built and exercised separately on an isolated display: the real capture dialogue
saved a CFG, PNG, and labeled numerical table, and the custom renderer regenerated
the same values. The final regression rerun passed all 69 tests with no skips.
See `build-custom/verification/` and the custom build notes for the precise scope.
