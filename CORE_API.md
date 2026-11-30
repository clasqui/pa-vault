# PEDRI core CLI contract (schema v2)

Binary: `build/pedri`. C++17 SQLite core. All commands print one JSON value; errors print `{"error":"..."}` to stderr and exit nonzero. `--json` accepted anywhere. `--vault DIR` anywhere, otherwise `$PEDRI_HOME` (legacy `$PA_VAULT_HOME` fallback), otherwise `./pedri-data` (reuse existing `./pa-vault-data` if the new default is absent). Options may appear before or after the command, but each may occur at most once. Unknown or command-incompatible options, missing values, and missing/extra positional arguments are rejected before opening the vault. A valued option consumes its next argv element literally, including text beginning with `--`.

- `--help` / `--version` (standalone) -> JSON product identity with `name: "PEDRI"`, `description: "Performance Evidence Documentation, Reasoning, and Insight"`, and the build version. Help also includes `usage` and `documentation`. Neither opens or creates a vault.
- `init` -> `{vault, schema_version:2}`
- `analysis create --title TITLE [--code-name NAME] [--programming-model TEXT] [--execution-environment TEXT] [--notes TEXT]` -> analysis object; selects it as active.
- `analysis current` -> active analysis object; provides a lazy default analysis when required for an unconfigured vault.
- `analysis use ANALYSIS_ID` -> selected analysis object; persists the active analysis.
- `recommendation create --title TITLE --evidences ID[,ID...] [--notes TEXT] [--analysis ANALYSIS_ID]` -> recommendation object with a nonempty, same-analysis evidence-link set.
- `hint create --title TITLE [--justification TEXT]` -> hint object
- `group create --title TITLE [--hint ID_OR_TITLE | --hint-id HINT_ID]` -> behavior object. `--hint-id` requires an existing same-analysis hint inside the creation transaction; missing/deleted IDs never become titles or create replacement hints.
- `capture --title TITLE --trace TRACE --cfg CFG [--artifact FILE] [--data NUMERICAL_EXPORT] [--result auto|table|scalar] [--presentation table|histogram] [--label EXPERIMENT] [--unit UNIT] [--metric NAME] [--kind timeline|histogram] [--hint TITLE_OR_ID | --hint-id HINT_ID] [--group TITLE_OR_ID | --group-id GROUP_ID] [--evidence ID] [--notes TEXT] [--recommendations TEXT] [--tags a,b]` -> evidence object, appends view to existing evidence when ID supplied. Image and numerical exports are imported together atomically. Result defaults to auto; a requested scalar/table without data is pending regeneration. Numerical matrices require explicit presentation (see below).
- `list [--type analysis|evidence|hint|group|recommendation]` -> array (default evidence); analysis listings include all analyses.
- `show ID [--type analysis|evidence|hint|group|recommendation]` -> object
- `search QUERY [--min-value N] [--max-value N] [--unit UNIT]` -> evidence array (title, notes, recommendations, tags). Numeric bounds must be finite and inclusive, with minimum <= maximum. Empty QUERY enables numeric-only search; one scalar view must satisfy all numeric/unit filters together.
- `edit-view VIEW_ID [--label TEXT] [--unit TEXT] [--metric TEXT] [--presentation table|histogram]` -> containing evidence and a revision. Empty label/unit/metric strings clear overrides; clearing unit restores export-provided units, not guessed units. Presentation cannot be empty.
- `compare EVIDENCE_ID` -> `{evidence_id,comparable,issues:[],rows:[{view_id,label,trace,value,unit,metric,status,diagnostic,...}]}`. Every view appears, including tables and missing/unsupported results (`value:null`). Labels default to trace filename. Only scalar rows with matching, specified units and metrics are comparable. No automatic unit conversion occurs. Scalar rows also provide `source_artifact` and exact `value_text` when available.
- `edit ID [--type analysis|evidence|hint|group|recommendation] [--title TEXT] [--notes TEXT] [--recommendations TEXT] [--tags a,b] [--justification TEXT] [--code-name NAME] [--programming-model TEXT] [--execution-environment TEXT] [--evidences ID[,ID...]]` -> object; metadata fields apply to their corresponding record types. Recommendation relinking validates the whole set atomically.
- `delete ID [--type analysis|evidence|hint|group|recommendation]` -> `{deleted:ID}` (parent deletion refused while children exist; an analysis is also retained while deleted-child revisions exist; evidence deletion refused while a recommendation cites it)
- `history ID` -> revision array, including deleted evidence
- `verify` -> `{ok, issues:[...]}`; nonzero when damaged
- `export [--output FILE]` -> complete JSON snapshot (also written when output given). Output must be outside the vault: internal paths (including directory-symlink aliases) and external symlink/hardlink aliases to vault files are rejected, including managed objects retained only through revisions. An external target is replaced atomically using a flushed temporary sibling; write failure preserves the old target and removes the temporary file. Replacement does not follow a final symlink.
- `regenerate ID [--paramedir EXECUTABLE] [--timeout SECONDS]` -> evidence; runs every view with argv `[paramedir,trace,cfg,output]`, no shell; defaults executable `$PARAMEDIR` or `paramedir`, timeout 120 seconds per process. Discovers nonempty generated files (including automatic `.csv`/legend suffixes) in isolated staging; saves all outputs. Preserves imported images; replaces prior generated artifacts only after every view succeeds. Regeneration produces numeric data, **not screenshots**. During regeneration, SIGTERM/SIGINT request cooperative cancellation: the core kills and reaps the active paramedir process group, rolls back the revision, and cleans uncommitted objects/staging before exiting nonzero; previous signal handlers are restored on return.
- `relink VIEW_ID --trace PATH` -> containing evidence; explicitly accepts a moved/changed trace and records its new stat metadata in a revision.
- `create --title TITLE [--notes TEXT] [--recommendations TEXT] [--tags a,b] [--hint ID_OR_TITLE] [--group ID_OR_TITLE]` -> notes-only evidence with zero views; use capture --evidence to add views later.
- `move EVIDENCE_ID --group GROUP_ID [--hint HINT_ID] [--analysis ANALYSIS_ID]` -> updated evidence object. Moves an existing evidence to an existing group in the selected analysis, using **IDs only**, never title resolution or parent creation. The group's parent hint must exist in the same analysis; optional `--hint` must identify that exact parent. Evidence, group, and hint ownership are validated inside one write transaction. Only `group_id` and `updated_at` change; the evidence ID, ordered views, metadata, recommendation links, and all managed assets are preserved. A successful change adds one evidence revision with operation `move`. Moving to the current group validates all supplied destinations but returns the unchanged evidence without a timestamp or revision update. Missing/foreign/wrong-type IDs and mismatched hints fail atomically; no hint, group, recommendation, or lazy default analysis is created. Explicit `--analysis` does not change the active selection.
- `remove-view VIEW_ID` -> containing evidence, with removed bytes retained through revisions.
- `link SOURCE_ID --to TARGET_ID [--analysis ANALYSIS_ID]` / `unlink SOURCE_ID --to TARGET_ID [--analysis ANALYSIS_ID]` -> updated source evidence. Directed links support branching, multiple parents, and cycles; self-links and foreign/missing endpoints are rejected transactionally. Duplicate adds and absent removals are no-ops. Links do not change hierarchy placement or views. Evidence deletion is refused while live incoming/outgoing links remain. See `docs/EVIDENCE_LINKS.md` for history, integrity, and HTTP contracts.
- `open EVIDENCE_ID [--view VIEW_ID] [--paraver EXECUTABLE]` -> launch acknowledgement, not an edited evidence. Opens all saved views by default, or one view belonging to that evidence. Checks scope, unchanged trace fingerprints, and managed CFG integrity before launching; groups CFGs by trace, stages exact `.cfg` copies under `launches/`, and detaches an argv-based GUI process with a log. Supports `--analysis` without changing active selection. No records/revisions or managed asset bytes are modified. Executable precedence: explicit option, `PEDRI_PARAVER` (legacy `PA_VAULT_PARAVER` fallback), available project custom launcher, then `wxparaver` on PATH. See `docs/OPEN_IN_PARAVER.md`.

Capture also accepts `--hint-id HINT_ID` and `--group-id GROUP_ID` as strict alternatives to `--hint` and `--group`. Each ID-only option conflicts with its matching legacy option, even when the values are identical. ID-only lookup requires an existing, correctly typed, same-analysis record and validates the group's parent relationship inside the capture write transaction; it never resolves the supplied ID as a title or creates a replacement for a deleted destination. A group ID alone infers its existing parent hint. Legacy title/ID capture and default-parent creation remain supported for legacy destination options.

For `capture --evidence ID`, **every explicitly supplied destination** (ID-only or legacy title/ID) must resolve to the evidence's current hint/group. Resolution occurs inside the existing write transaction, before managed-object staging, and never creates parents on append. A stale destination after an inter-import move, missing/deleted/foreign/wrong-type destination, ambiguous legacy title, or mismatched parent is rejected without changing records, history, or assets. Appending without destination options retains legacy behavior and the current placement. Use `move` separately to change placement.

Analysis object: `{id,title,code_name,programming_model,execution_environment,notes,created_at,updated_at}`. Recommendation: `{id,analysis_id,title,notes,evidence_ids:[],created_at,updated_at}`. Analysis metadata deliberately excludes experiment-level core counts/compiler/flags.

Scoped commands accept `--analysis ANALYSIS_ID`; otherwise the persisted active analysis is used. Hints, groups, evidences, and recommendations have `analysis_id`, and all hierarchy/evidence links must share that owner. Repeated titles in different analyses are independent. Foreign IDs are rejected, not silently recreated. Exports contain schema version 2, the selected analysis metadata, its hints/groups/evidence/recommendations, and scoped revisions. Legacy schema-v1 records are assigned to an imported analysis transactionally, preserving existing data/history and promoting evidence-local recommendation text to linked records. See `docs/ANALYSES.md`.

Evidence object: `{id,analysis_id,title,group_id,notes,recommendations,tags:[],views:[],leads_to:[],created_at,updated_at}`; `leads_to` contains destination evidence IDs and defaults to an empty array in legacy responses without rewriting history. `recommendations` is legacy compatibility text, not the new recommendation collection. View: `{id,kind,trace:{path,size,mtime,mtime_ns},cfg:{path,size,hash},artifacts:[{path,size,hash}],provenance:{...}}`. Managed paths are relative to vault root; traces are external absolute references. A synced evidence is simply an ordered views array (different traces allowed). Hints `{id,analysis_id,title,justification,...}` and groups `{id,analysis_id,title,hint_id,...}` form Analysis > Hint > Behavior > Evidence > View. Missing parents are created within the selected analysis with default titles. Revisions snapshot changed records. Imported CFG/artifacts are copied, immutable and retained for revision history. SQLite DB is `vault.sqlite3`, managed bytes under `objects/`.

UI should invoke CLI argument arrays, parse stdout JSON, never execute shell command strings. UI resolves managed paths relative to vault root and only serves verified contained paths. JSON timestamps are UTC ISO8601. IDs opaque strings.

## Captured color legends

`capture` also accepts `--legend FILE`, a version-1 structured legend JSON file.
It is imported atomically with the other view assets, retains its exact bytes as
an immutable artifact with `role:"legend"`, and requires no schema migration.
Read responses expose `view.legend` with `status`, `legends`, `diagnostic`, and
`source_artifact` when available. Historical views use their own retained asset;
this read model is not an editable field or a new stored revision. Colors and
labels are captured, not inferred from CFGs or screenshots. See `docs/LEGENDS.md`
for categorical/gradient entries and website behavior.

## Derived CFG information

Returned views also have read-only `cfg_metadata`: `{parser_version,status,
diagnostics:[],source_cfg_hash,source_cfg_path,summary,windows:[],histograms:[]}`.
It is computed from each view's verified managed CFG when returning responses,
including historical snapshots and exported JSON files; it is not persisted in
SQLite or accepted as an editable field. Existing records need no migration.

`summary` identifies one configured result when possible (`selection:exact`), or
reports `ambiguous`/`none` without guessing. It supplies `kind`, `name`, a
`time_range`, and configured `event_types`; individual windows retain their
names, level, display unit, parent references, and event filters/operators.
Histograms retain their control/data references, statistic, and analysis limits.

`time_range` carries `start`, `end`, `duration`, `unit`, `basis`, and `status`.
Unavailable quantities are null, not zero. Header-derived relative/full-trace
quantities are explicitly estimated: Paraver's loaded trace end may extend beyond
its declared header. Display units are not assumed to be trace-time units or
numerical-result units. Missing/changed traces and malformed or corrupt CFGs yield
diagnostics while the evidence remains consultable. See `docs/CFG_METADATA.md` for
the interpretation and integrity boundaries.

Lexical `start_text`, `end_text`, and `duration_text` describe the numeric
quantities in the range unit; original fractional tokens use
`relative_start_text`/`relative_end_text`. Wide configured integer event IDs also
provide `id_text`/`id_texts` for lossless browser display. Derived windows have
inherited type references, not an independent synthetic `All` event filter.
Metadata expansion/response limits yield an unavailable summary and diagnostic
without altering the saved CFG or making the containing evidence unreadable.

## Structured numerical evidence (unchanged numerical contract)

Views may add `label`, `unit`, `metric`, `presentation`, `result_mode`, and `numerical` without changing the database schema. Old records without these fields remain valid and compare as missing structured data. Numerical raw exports remain immutable entries in `artifacts` (`role:"numerical"` for imported numerical data); `source_artifact` always refers to a managed artifact path.

The analyst must explicitly select `--presentation table` (categorical matrix) or `--presentation histogram` (ordered bins) when capturing `--data` unless `--result scalar`, and whenever requesting `--result table` even pending regeneration. Presentation is never inferred from labels. A presentation forces effective `result_mode:table`, including 1x1 matrices and explicit/default auto mode; contradictory scalar plus presentation is rejected. Editing presentation likewise selects table mode and clears any derived scalar. Scalar captures require no presentation. Legacy records without presentation remain unclassified, not guessed. No physical bin edges or units are inferred from formatted column strings.

`numerical` is `{status,diagnostic,tables:[],scalar:null|{value,value_text,unit,row_label,column_label,source_artifact}}`. Status is `parsed`, `unsupported`, `ambiguous`, or `missing`. Tables contain `{columns:[],rows:[{label,values:[],value_texts:[]}],summary_rows:[],unit,export_unit,statistic,plane,source_artifact}`. `unit` is effective (explicit override else export unit); `export_unit` preserves original units so clearing an override is reversible. Metric uses the explicit view override, else the table statistic. Saved Paraver `Analyzer2D.Statistic` supplies a statistic when the export omits it, but never implies a physical unit.

Supported inputs are Paraver histogram CSV (actually tab-separated, selected or all planes, horizontal or vertical) and ordinary labeled CSV/TSV (first row column labels, first column row labels). Quoted CSV records and escaped quotes are supported. Optional standalone metadata lines `# unit: ...`, `# metric: ...` / `# statistic: ...`, and `# plane: ...` describe user exports. No bytes/unit inference is performed. Timeline and legend outputs are not histogram tables. Unsupported or malformed auto/table inputs remain raw with a diagnostic; explicit scalar rejects them atomically.

Paraver summary blocks following the data separator (`Num. Cells`, `Total`, `Average`, `Maximum`, `Minimum`, `StDev`, `Avg/Max`) are stored separately, never counted as observations. A nonfinite summary (e.g. Paraver's `-nan` for Avg/Max of an empty bin) has JSON value null and its original `value_texts` entry; nonfinite measurement cells cannot become scalars. Exactly one valid measurement cell across exactly one nonempty table yields a scalar, unless result mode is explicitly table. More than one cell/table/plane never silently selects a first cell or total.

Integer JSON values within int64/uint64 range are kept exact, including fixed-point integers beyond 2^53. Floating JSON values use the vendored JSON number representation; `value_texts` / scalar `value_text` and raw artifacts retain the original decimal spelling and precision. Browser displays should prefer lexical text to avoid JavaScript integer rounding.

Regeneration reparses all current generated result artifacts, replacing structured results only after every view succeeds. It preserves imported images/data, labels, unit/metric overrides, and old managed objects referenced by revisions. Unknown generated result formats stay raw with diagnostics under auto/table; unsupported, invalid, ambiguous or multi-cell scalar regeneration rolls back the entire revision and cleans uncommitted objects. Existing security, trace-relink, cancellation and rollback guarantees still apply.
