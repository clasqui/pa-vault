# Performance-analysis evidence architecture

## Domain

A vault contains application analyses. Each analysis organizes its evidence as
**Analysis → Hint → behavior/effect group → evidence → views** and also owns a set
of recommendations linked to those evidences.

- An analysis is the container for investigating one application. Its basic metadata is the code name, programming model, and execution environment (where it ran), plus a title and notes. Multiple analyses can coexist in one vault.
- A hint records a question or suspected inefficiency and optional justification. Absence of justification is valid: an observation can start an investigation.
- A group names a behavior/effect, such as “data movement structure”, rather than forcing a classification by tool or file type.
- Evidence records an observation and its interpretation: title, notes, and tags.
- A view binds a trace reference, a saved Paraver CFG, and captured artifacts. One view is single evidence; multiple views constitute synced/comparative evidence. Views can reference different traces. Grouping views expresses an analytical relationship, not an assertion that different experiments share a wall clock.
- A recommendation is a separate analysis-owned conclusion or proposed action, with a title and notes. Its nonempty evidence-link set can contain one or several evidences. Several recommendations can cite the same evidence. Links may not cross analyses; evidence referenced by a recommendation cannot be deleted until the link is removed or changed.

Core counts, compiler versions, compilation flags, and other experiment settings
do **not** belong to the analysis metadata. Runs with different settings can be
compared within one analysis. Trace/experiment-level metadata remains a separate
design discussion; this change does not introduce it.

Every hint, group, evidence, and recommendation has one owning `analysis_id`.
Hierarchy links must agree with that owner. Repeated hint/group titles in separate
analyses do not merge their records. The active analysis is a convenience default
for the CLI; explicit analysis IDs scope browser and integration operations.

The saved CFG is authoritative for the visualization configuration. An image or numerical table is a captured result, not a substitute for the CFG. Do not try to reconstruct Paraver configuration by scraping screenshots or translating only the visible time bounds.

CLI/API responses expose a read-only `cfg_metadata` interpretation of each view's
managed CFG: names, configured ranges, filters, dependency windows, and histogram
settings. This is a derived read model, not a second editable SQLite record;
existing records and historical snapshots gain the summary without rewriting
assets, revisions, or the schema. Relative/full-trace ranges based only on a trace
header are explicitly estimates, since Paraver can extend the effective trace end
beyond the declared header. See [CFG metadata](CFG_METADATA.md).

## Storage boundaries

Structured metadata belongs in SQLite. Imported CFGs and captured image/data files are managed vault assets. User-supplied filenames are not used to construct arbitrary storage paths. The original large trace is referenced rather than copied. This keeps a vault small but means regeneration requires access to the trace and its accompanying Paraver metadata files (`.pcf`, and `.row` where used).

Schema-version migration assigns pre-analysis records to an imported analysis
without rewriting CFGs, artifacts, or trace references. Legacy evidence-local
recommendation text is preserved and promoted to linked recommendation records.
Historical revisions and retained artifact bytes remain available. New analyses
are independent containers, not new filesystem vaults.

Keep the metadata database and managed assets together when backing up or moving the vault. Moving the trace independently requires explicitly updating its reference. Captured artifacts must remain consultable even when the original trace is unavailable.

File digests identify captured bytes and permit integrity verification. Hashes are not a claim of scientific reproducibility: changed traces, changed PCF labels, different Paraver versions, or changed rendering preferences can change results. Regeneration should record the renderer version, executable, arguments, exit status, diagnostics, and retain previous successful results.

## Paraver capture boundary

The integration extends the existing external-tool/context-menu architecture instead of patching CFG semantics. It must handle timeline and histogram entry points. Export uses Paraver's CFG serialization so derived-window dependencies, filtering, object selections, zoom, semantic functions, and histogram settings remain under Paraver's control. Snapshot export uses Paraver's existing rendering implementation.

The handoff to `pa-vault` is an argv-based process invocation, not a shell command assembled from trace names or annotations. Import copies the CFG and artifact before temporary capture files are removed. Failed handoffs preserve capture files and display diagnostics so the analyst can recover them.

Capture chooses a destination analysis before export and passes that explicit
analysis ID on every imported view. Choosing another capture destination does not
silently change the global active analysis or reassign an existing evidence.

For comparative evidence, append independently captured views to the same evidence identifier. This supports both multiple windows from one trace and the same analysis applied to different traces without requiring all traces to be open in the same Paraver process. It does not provide atomic live cross-window synchronization or normalize time origins across traces.

## Regeneration

`paramedir` evaluates a saved CFG against its trace and produces numerical output. Use the real executable and explicit output paths. Its numeric-data path is distinct from Paraver's image renderer: **paramedir does not recreate a screenshot**. Preserve the imported PNG while adding regenerated data; replacing an image with a text file is not image regeneration. GUI/image regeneration requires a suitable Paraver rendering environment and is not implied by successful numerical regeneration.

Execute each renderer in a private working directory. An unsuccessful renderer must not replace the last successful artifact. Make stale/missing traces and corrupt assets visible; never silently fall back to a different trace or CFG.

## Interface and trust

The C++ command-line application is the storage boundary and emits structured JSON suitable for other integrations. The optional local browser interface delegates metadata operations to that CLI. It is not a remote, multi-user service: bind only to loopback, restrict requested files to managed assets, and require a session token for state-changing requests.

SQLite provides transactional metadata updates, but database and filesystem transactions are distinct. Verify the implementation's cleanup and recovery behavior before treating the vault as crash-proof or using concurrent writers across a network filesystem. Back up the vault with no active writer, or use SQLite-aware backup tooling together with a consistent asset snapshot.

## Reference integration

The supplied CARM variant and `champ-hub/carm-paraver` demonstrate launch from the timeline Run menu, external results returned through the RunScript console, and an explicit Time Sync update of the viewed time range. These are useful interaction precedents, but CARM's hardware-counter eligibility checks and roofline configuration are not evidence-storage requirements. Evidence capture must be available for traces without CARM counters.
