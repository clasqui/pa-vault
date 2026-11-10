# Saved CFG information

## Storage decision

The managed Paraver CFG remains the source of truth for a view's configuration.
`cfg_metadata` is a **read-only, derived response field**, not an independently
editable copy in SQLite. This avoids conflicting names, event filters, or zoom
ranges, and exposes information from existing captures without a schema migration
or changes to their revisions or managed asset bytes.

The evidence title and editable view label remain analyst annotations. A CFG's
window/histogram name is shown separately; editing an annotation does not rewrite
the CFG.

## CLI and browser

View objects returned through the CLI/API include `cfg_metadata`. This applies to
capture/edit responses, lists and searches, evidence details, exports, and retained
history. Historical configurations are interpreted from each historical view's
own CFG, not from the latest revision's configuration. Exported JSON files include
the same information as the command response.

Use the existing commands, for example:

```sh
build/pa-vault --vault /path/to/vault show ev-EXISTING-ID
build/pa-vault --vault /path/to/vault list --type evidence
build/pa-vault --vault /path/to/vault export --output /path/to/evidence.json
```

The browser shows a **Saved configuration** section alongside each view. It
includes the configuration name, configured start/end/duration, event-type filters
with available labels and numeric IDs, and histogram statistic where applicable.
Additional configured windows and dependencies can be inspected without opening
raw provenance JSON. Configuration information is not a numerical-result editor:
timelines still do not expose unit, metric, or presentation editing controls.

Browser durations automatically select ns, µs, ms, or s, with up to six
significant digits. The original duration and native unit remain available on
hover and unchanged in CLI/API metadata; start/end bounds keep their native
unit. Estimated durations retain the `≈` marker.

The response includes:

- A parser version, CFG hash/path, status, and diagnostics.
- A summary when a single configured window or histogram can be identified.
- All configured timelines, including closed dependency windows and derived-window
  parent references.
- All configured histograms, including their control/data window references,
  statistic, and analysis-limit mode.
- Configured event-type/value filters, operators, and available CFG labels.

A multi-window CFG does not necessarily identify a single visible result. The
summary reports ambiguity rather than arbitrarily selecting the first window;
the individual configurations remain available.

## Interpreting time correctly

Three quantities are deliberately separate:

1. A timeline's `window_units` controls its display unit.
2. Absolute CFG time bounds use the trace's time unit, obtained from its header
   when available (`ns`, `us`, or `ms`; an unsuffixed header uses microseconds).
3. The numerical result's analyst-supplied unit may be bytes, percent, seconds,
   or another quantity and is not inferred from the CFG time range.

For histograms, **Alltrace** refers to the trace interval, whereas **Allwindow**
uses the control timeline's configured interval. A data window can have a different
zoom. The obsolete `window_end_time` tag is not an authoritative stop time;
Paraver ignores it. Relative-time tags are interpreted in configuration order.

Trace headers are read without loading the trace into Paraver. Both ordinary and
gzip-compressed traces are supported, with bounded header reads. Missing or changed
trace references do not prevent names, dependencies, filters, and raw relative
fractions from being returned. Unknown units or unresolved times are explicit,
not silently replaced with zero or a presumed unit.

**A declared trace-header duration is not necessarily Paraver's effective loaded
trace duration.** Paraver can extend the trace end when records exceed the header's
end time. Header-derived relative/full-trace ranges are therefore estimates and
are marked as such in the API and browser. Exact configured absolute bounds are
kept separate from these estimates. Loading a potentially large trace solely to
populate a browser summary is intentionally avoided.

These fields describe configuration, not a guarantee that every event type
occurred or that the captured result contains all records from that interval.
Range operators such as `[x,y]` or `>=` are displayed as filters, not misrepresented
as an exhaustive list of event types. Labels are taken from the saved CFG; absent
labels do not cause numeric IDs to be discarded.

Configured integer IDs wider than JavaScript's safe integer range additionally
carry `event_types[].id_text` and `event_type_filter.id_texts`. Browser rendering
uses those original decimal tokens rather than rounded JSON numbers. Returning a
configured token is not validation that Paraver accepts it: the current kernel's
event-type domain is uint32.

## Integrity and compatibility

Metadata is derived only from an in-vault managed CFG whose descriptor and checksum
are valid. Missing, corrupt, unsupported, or oversized CFGs produce diagnostics
instead of making the evidence record unreadable. The captured image/data and
original CFG download remain separate assets; the normal `verify` command still
checks vault integrity.

Parsing is bounded independently of the input-file cap: inherited event/label
copies have a total 4 MiB expansion budget, metadata responses are capped at
8 MiB, and selected-function nesting is bounded before scanning its entries.
Exceeding a limit returns an unavailable summary with a diagnostic, never a
truncated event set presented as complete. Dependency deduplication uses indexed
IDs rather than repeated linear scans.

No new editable database columns or schema version are introduced. A future
search index or persistent cache should be disposable and keyed by CFG hash,
parser version, and any trace context used to resolve time—not treated as another
source of truth.

## Verification

`tests/test_cfg_metadata_parser.py`, `tests/test_cfg_metadata_cli.py`, and
`tests/test_cfg_metadata_ui.py` cover parsing, response/storage boundaries, and the
production browser rendering. `tests/test_cfg_metadata_oracle.py` optionally
compiles `tests/cfg_kernel_oracle.cpp` against the matching custom Paraver kernel
and compares configured names, time ranges, and filter IDs/operators with the
real `CFGLoader`. Set `PA_VAULT_LACELITHO_DIR` to also verify the original user CFG
and trace without changing either input.
