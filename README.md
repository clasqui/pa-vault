# PEDRI

**PEDRI — Performance Evidence Documentation, Reasoning, and Insight** is a C++17 evidence store for performance analysis, with a Paraver capture extension and a local browser interface.

The hierarchy is **analysis → hint → behavior/effect group → evidence → views**. An analysis contains the investigation of one application, its code name/programming model/execution environment, and recommendations linked to one or more evidences. Core counts, compiler settings, and other experiment-specific metadata are intentionally not analysis fields. See [analyses and linked recommendations](docs/ANALYSES.md).

An evidence with one view is a single observation; an evidence with several views is a synced/comparative observation. Each view stores an exact copy of its Paraver CFG and optional image/data artifacts, together with an external reference to the original trace. Different views can reference different traces.

- Numerical histograms can also be stored as parsed labeled tables or validated one-cell scalar results, alongside their original exports. See [numerical table and comparison workflows](docs/NUMERICAL_WORKFLOWS.md).
- Saved CFG names, configured time ranges/durations, and event filters are returned as read-only `cfg_metadata` and displayed in the browser. The CFG remains authoritative; existing captures need no migration. See [configuration information and time-resolution limits](docs/CFG_METADATA.md).
- View color legends can be captured as immutable JSON with `--legend FILE`, alongside the CFG and snapshot. The browser displays categorical code swatches and gradient scales, with separate histogram control colors. See [legend export research, integration choices, and format](docs/LEGENDS.md).
- Move existing evidence with **Move evidence** in the browser inspector or `move EVIDENCE_ID --group GROUP_ID`. Native Paraver capture also lets you choose the destination hint and group before exporting. See [evidence destinations](docs/EVIDENCE_DESTINATIONS.md).
- Connect findings with directed **Evidence connections**, independently of their hint/group placement, and follow them in **Connections**. Branches, multiple parents, and cycles are supported. See [reasoning links](docs/EVIDENCE_LINKS.md).
- Evidence inspectors provide **Copy permalink** and a visible permalink for notes/reports. URLs restore the owning analysis and evidence on reload and browser Back/Forward. See [browser navigation](docs/BROWSER_NAVIGATION.md).
- Paraver **Run → Add views to existing PEDRI evidence…** selects an existing destination and preserves its title and placement; **Save evidence to PEDRI…** still creates new evidence. See [append capture](docs/EVIDENCE_APPEND.md).
- Numerical displays use representative precision, including at most two percentage decimals, with exact originals available in tooltips and exports. See [numerical presentation](docs/NUMERICAL_PRESENTATION.md).

## Build and test

Linux/POSIX is the currently implemented platform. Requires CMake ≥3.16, a C++17 compiler, OpenSSL and zlib development headers/libraries, and Python 3 with pytest for tests. SQLite and nlohmann JSON sources are vendored; building the vault does not download dependencies and does not require wxWidgets.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j
ctest --test-dir build --output-on-failure
```

The canonical executables are `pedri` and `pedri-web`; the core library is
`pedri_core`, with public headers under `include/pedri` and C++ namespace `pedri`.
`./build/pedri --help` and `./build/pedri --version` return JSON product identity
without opening a vault. `cmake --install build --prefix /your/prefix` installs
both executables.

`paramedir` is needed only for numerical regeneration. Set `PARAMEDIR=/absolute/path/to/paramedir` if it is not on `PATH`. The optional real-renderer acceptance test skips when `paramedir` is unavailable.

## Start a vault

The custom Paraver is built locally. Launch it with `./scripts/paraver-evidence.sh`
(close an old Paraver instance first to avoid single-instance forwarding).
See [custom build, launch, and GUI verification](docs/CUSTOM_PARAVER_BUILD.md).

```sh
export PEDRI_HOME="$HOME/performance-evidence"
./build/pedri init
./build/pedri analysis create --title 'Application performance analysis' \
  --code-name 'My application' --programming-model 'MPI + CUDA' \
  --execution-environment 'MareNostrum 5'
./build/pedri hint create --title 'Communication efficiency' \
  --justification 'Efficiency decreases when increasing the rank count'
./build/pedri group create --hint 'Communication efficiency' \
  --title 'Data movement structure'
```

Every CLI command returns JSON. Global `--vault DIRECTORY` overrides `PEDRI_HOME`; without an explicit home, the CLI normally uses `./pedri-data` (see compatibility below). Creating an analysis selects it as active; use `analysis use ANALYSIS_ID` to switch or pass `--analysis ANALYSIS_ID` explicitly on scoped commands. IDs printed by commands are opaque identifiers; use the actual returned ID rather than the illustrative placeholders below.

## Compatibility with existing installations

- `PEDRI_HOME` and `PEDRI_PARAVER` take precedence over the supported legacy
  `PA_VAULT_HOME` and `PA_VAULT_PARAVER` variables, respectively. Explicit
  `--vault` and `--paraver` options take precedence over environment variables.
- With no explicit home configured, the default is `./pedri-data`. If that new
  default does not exist and an old `./pa-vault-data` directory is present, PEDRI
  uses the old directory rather than creating a separate empty store.
- The branding change leaves the storage schema, record IDs, and managed assets
  unchanged; an existing store does not need a branding migration.
- Historical checkout and worktree paths in the verification notes are retained
  literally; those directories have not been renamed.

## Capture a saved Paraver view

```sh
./build/pedri capture \
  --title 'Long host-to-device copies' \
  --hint 'Communication efficiency' --group 'Data movement structure' \
  --trace /path/to/run.prv --cfg /path/to/current-view.cfg \
  --artifact /path/to/current-view.png --kind timeline \
  --notes 'Copies serialize the next kernel launch' --tags 'gpu,copies'
```

The CFG and artifact are copied into the vault; the trace is **not** copied. For a histogram, use `--kind histogram`. An artifact is optional, allowing CFG-first capture followed by numerical regeneration.

Append another view to the same evidence to build a synced/comparative observation:

```sh
./build/pedri capture --evidence EVIDENCE_ID --title 'Additional view' \
  --trace /path/to/another-run.prv --cfg /path/to/another-view.cfg \
  --artifact /path/to/another-view.png --kind timeline
```

This can capture memory-copy durations and sizes from one trace, or the same window across scalability runs. Appending does not overwrite the existing evidence title. It records related views; it does not impose a shared physical time origin across different traces.

## Consult and maintain evidence

```sh
./build/pedri list
./build/pedri list --type hint
./build/pedri list --type group
./build/pedri search 'copies'
./build/pedri show EVIDENCE_ID
./build/pedri edit EVIDENCE_ID \
  --notes 'Observed on both runs' \
  --tags 'gpu,copies,confirmed'
./build/pedri recommendation create --title 'Overlap independent copies' \
  --notes 'Supported by the observed transfer serialization' --evidences EVIDENCE_ID
./build/pedri list --type recommendation
./build/pedri history EVIDENCE_ID
./build/pedri verify
./build/pedri export --output analysis.json
./build/pedri open EVIDENCE_ID
# Or reopen one view only:
./build/pedri open EVIDENCE_ID --view VIEW_ID
```

Search matches evidence titles, notes, recommendations, and tags. Notes-only evidence can be created using `create --title TITLE --notes TEXT`. Hints and behavior groups can also be edited/deleted using `--type hint` or `--type group`; deleting a parent with children is refused. Deletion retains revision history and its managed files rather than immediately erasing evidence bytes.

To move a trace reference or explicitly accept a changed trace:

```sh
./build/pedri relink VIEW_ID --trace /new/path/to/run.prv
```

Trace changes are checked using file size and nanosecond modification time, not a full hash of potentially terabyte-scale traces. This detects ordinary changes, but does not prove unchanged trace contents when file metadata has been deliberately preserved. Keep the trace's `.pcf` and `.row` files beside it.

## Regenerate numerical evidence

```sh
./build/pedri regenerate EVIDENCE_ID
# Or choose a renderer explicitly:
./build/pedri regenerate EVIDENCE_ID --paramedir /path/to/paramedir
```

Regeneration invokes the real renderer with an argument vector, discovers its actual output files, and stores numerical results with executable/version/argument provenance. Existing captured images remain available. A failed generation leaves the previous evidence unchanged. Historical revisions retain earlier generated artifacts.

**Image regeneration is not implemented by paramedir.** It produces numerical timeline/histogram output, not screenshots. Capture images from Paraver's renderer, including through the supplied integration. Automated recreation of PNGs from CFGs is not claimed by this implementation.

## Browser interface

After initializing the vault:

```sh
./build/pedri-web --vault "$PEDRI_HOME" \
  --cli "$PWD/build/pedri" --port 8765
```

Open the loopback address printed by the server. The interface supports selecting/creating/editing analyses, analysis-level recommendations with evidence links, searching and filtering by hint/group, viewing saved images and CFG/data files, editing interpretations/tags, numerical regeneration, and reopening a whole evidence or individual view in Paraver. The native GUI opens on the web server's machine/graphical session. See [open-in-Paraver controls and launcher configuration](docs/OPEN_IN_PARAVER.md). Evidence capture and hint/group creation are available through the CLI and Paraver integration.

The browser uses a light theme and opens on a compact evidence library. Hints and
groups appear as a nested sidebar tree and as headings above stacked findings.
Expand several findings to preview them together; **Open details** opens the full
inspector, and **All evidence** returns to the stack. Numerical filters are folded
away until needed. Timeline views retain CFG/image links and a view-label editor,
but do not show numerical results or unit/metric/presentation controls. Histogram
and scalar views keep their numerical editors. Restart the web server and reload
the page after UI updates; the server reads its HTML at startup.

The server is local-only, not an authenticated remote service. It restricts operations to fixed CLI commands and managed evidence assets, checks browser origins and session tokens, and rejects symlink traversal. Requests are serialized, CLI operations have a 60-second web deadline (configurable with `--cli-timeout SECONDS`), and asset previews are limited to 32 MiB. On a deadline the server requests cooperative CLI cancellation, allowing renderer termination and transaction/staging cleanup before a bounded hard-kill fallback. Long regenerations should use the CLI directly.

## Paraver integration

The modified `wxparaver-4.12.0/` source tree contains the evidence capture extension. See [integration instructions](integrations/README.md) for its actual menu entries, build requirements, and handoff behavior. The reference `wxparaver-4.12-carm/` is left unchanged.

Adding the new application to `PATH` is necessary for Paraver to launch it:

```sh
export PATH="$PWD/build:$PATH"
export PEDRI_HOME="$HOME/performance-evidence"
# Launch the rebuilt Paraver from this environment.
```

An already-installed Paraver binary does not gain the feature merely because the source was edited; rebuild the modified frontend first.

## Storage, backup, and limitations

`vault.sqlite3` stores structured JSON records and immutable revisions. `objects/` stores managed CFG/image/data files with SHA-256 digests. Preserve the database and all objects together. The JSON export is a metadata export, **not** a self-contained backup of asset bytes or original traces. Back up the vault with no active writer; trace files need their own backup policy.

Schema-v1 vaults migrate to schema v2 with their hierarchy under **Imported analysis**. Existing recommendation text is retained and promoted to linked recommendations. Back up before upgrading, and do not open a migrated vault with an older executable.

This is a local, single-analyst implementation. Live bidirectional synchronization with Paraver, automatic atomic capture of all windows in a synchronization group, full trace/sidecar content addressing, remote multi-user access, and PNG regeneration are not provided.

See [architecture and design boundaries](docs/ARCHITECTURE.md) and the detailed [CLI contract](CORE_API.md).

## Dependencies and licensing

The modified Paraver sources retain their upstream license. SQLite is public domain; the vendored nlohmann JSON header carries its MIT license. OpenSSL is linked as a system dependency. No license is inferred for the new application code; choose a project license before redistribution.
