# Evidence connections and browser navigation

The **Connections** button supplements (does not replace) the hint/group hierarchy.
It displays a spatial SVG graph with one focusable node per evidence record and
visible directed arrow edges from source to destination. Nodes use a deterministic
ID-sorted circular layout, independent of API order and safe for cycles, branches,
multiple parents and unlinked findings. Reciprocal edges curve apart. Click a node
or focus it with Tab and press Enter/Space to inspect the finding. Full titles are
available through accessible names, tooltips and the detailed adjacency cards below.
The graph scrolls within its own width-bounded, at most 560px-high viewport; it does
not widen the page. Node labels use textContent, never HTML. Detailed cards retain
full labels, incoming/outgoing counts, clickable destinations and unavailable links.

The graph includes unlinked evidence and ignores search/numerical/group filters,
which continue to apply to the hierarchy and Evidence library. Rendering never
recurses through edges, so cycles and rootless components remain finite and usable.
Missing destinations are explicitly marked unavailable instead of hidden.

## Editing connections

In the evidence inspector, **Evidence connections** offers:

- Clickable incoming evidence and outgoing destinations.
- **Link to evidence in this analysis** / **Add link**.
- **Remove link to …** for each outgoing destination.

The destination selector excludes the source itself, existing outgoing links, and
foreign-analysis records. The server remains authoritative about ownership,
existence and self-link rejection. Cycles, branches, and multiple parents are
allowed. Existing evidence without `leads_to` is treated as having no outgoing
links. Connections do not change hierarchy placement or recommendation links.

Writes use the existing form-encoded, session-protected API:

```text
POST /api/link    id=SOURCE&to=DESTINATION&analysis=ANALYSIS
POST /api/unlink  id=SOURCE&to=DESTINATION&analysis=ANALYSIS
```

Both return the updated source evidence (including `leads_to`). Successful updates
refresh the inspector and in-memory graph source. Duplicate submissions are
suppressed. Failed updates retain dirty forms; dirty forms require confirmation
before a successful connection change may replace them. Responses from an older
inspector or analysis cannot replace the current inspector or status.

## Permalinks

Evidence links use stable IDs, not display titles or current-analysis defaults:

```text
/#analysis=ANALYSIS_ID&evidence=EVIDENCE_ID
/#analysis=ANALYSIS_ID&view=connections
/#analysis=ANALYSIS_ID&view=library
/#analysis=ANALYSIS_ID&view=overview
```

Opening evidence pushes an address into browser history. Reload, Back and Forward
restore the linked analysis and evidence. A permalink to a different analysis
selects that analysis **in this browser** and explicitly scopes API reads/writes;
it does not call `analysis-use` or change the server's current analysis. Selecting
an analysis manually retains the pre-existing `analysis-use` behavior and updates
the browser address to that analysis's library.

Each inspector includes **Copy permalink** and an always-visible **Evidence
permalink** anchor. When clipboard permission or the API is unavailable, the anchor
remains usable for copying through the browser's link context menu.

Malformed, unknown, deleted, foreign-analysis, and duplicate-parameter links fail
with a visible error and no unrelated evidence inspector. Unsaved edits require
discard confirmation for route navigation; cancellation restores the last accepted
address. Superseded loads and connection acknowledgements cannot replace newer
navigation.

## Verification

Run the production JavaScript DOM suites (Node required):

```sh
python -m unittest discover -s tests -p test_browser_navigation.py
python -m unittest discover -s tests -p test_ui_layout.py
python -m unittest discover -s tests -p test_connection_graph_chromium.py
python -m unittest discover -s tests -p '*_ui.py'
python -m unittest discover -s tests -p test_open_paraver_web.py
```

The navigation suite evaluates `web/index.html`, including a complete production
bootstrap with a current-analysis/permalink-analysis mismatch and history events.
It covers branches/cycles/multiple parents, unlinked/legacy evidence, literal text,
link/unlink payloads and outcomes, dirty cancellation/failure, stale responses,
copy fallback, and invalid links. Its fetch fixtures and DOM stand-ins do not prove
backend graph persistence. The optional Chromium suite (google-chrome, chromium or
chromium-browser executable required) exercises actual SVG rendering, focus,
click/keyboard activation, arrow geometry, empty/singleton/self-cycle handling,
missing destinations and bounded scrolling at desktop/narrow window sizes. It
uses local fixtures rather than a running backend.
