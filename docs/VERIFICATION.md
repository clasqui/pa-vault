# Verification notes

## PEDRI naming

- Product identity is **PEDRI — Performance Evidence Documentation, Reasoning,
  and Insight**. Release and the existing sanitizer-configured build produce
  `pedri`, `pedri-web`, and `libpedri_core.a`; stale pre-rename executable/library
  outputs and target directories were removed from those active build trees.
- All **29 CTest suites passed** with the private native SDK/modal tests and real
  `paramedir` enabled. Three unrelated opt-in cases remained skipped: original
  CFG/input checks and the core smoke fixture. The new naming tests cover browser
  identity, CLI help/version without store creation, vault-path/environment
  precedence, and native menu/dialog/command names. Log:
  `build/Testing/Temporary/LastTest.log`.
- A staged CMake installation contained `pedri` and `pedri-web`. Its actual HTTP
  server served the PEDRI page title and full product name. The CLI identity
  reports version `0.1.0`. Branding tests also passed against the sanitizer build.
- A disposable vault authored using the pre-rename executable produced identical
  JSON export and revision history after opening with `pedri`; both managed asset
  SHA-256 digests were unchanged and integrity verification returned no issues.
- The patched native GUI was rebuilt and installed; `make installcheck` passed.
  Build log: `build-custom/gui/pedri-rebuild.log`. Native helper/argv regressions
  passed. This rename verification did not repeat a complete interactive capture;
  the earlier full-capture evidence remains documented below. No analyst GUI was
  restarted and no real analysis store was renamed or migrated for branding.

## Evidence connections, permalinks, native append, and numerical presentation

- Integrated four independent implementation worktrees without commits. Release
  build and all **27 CTest suites passed**, including the new CLI/HTTP link,
  production-DOM navigation, Chromium SVG graph, numeric presentation, and native
  append suites. Three unrelated opt-in cases remained skipped (original-input
  tests and the optional core smoke fixture). Native SDK/modal tests and the real
  numerical renderer ran. Logs: `build/Testing/Temporary/LastTest.log`; parsed
  totals: `build/final-verification-summary.json`.
- A real Chromium session against the integrated HTTP server/CLI/SQLite showed
  four authored evidence nodes and three directed edges, including a cycle and an
  unlinked finding. UI link/unlink changes were independently read back through
  the CLI. Direct links restored an analysis different from the active analysis,
  without changing that active selection; Back/Forward and keyboard graph-node
  activation opened the intended records. At a 390px device width, the graph
  scrolled internally without whole-page horizontal overflow.
- The same browser/HTTP path displayed an authored scalar `12.345678901234 %` as
  `12.35 %`, retaining its exact value in a tooltip. Tests cover tables, scalar
  previews/comparisons, distribution ticks, wide integers, tiny/nonfinite/missing
  values, and a review-found zero-spelling regression (`.000`/`-.000`). Raw data
  and stored numerical values are unchanged.
- Actual isolated native GUI clicks in `../pa-vault-append/` appended histogram
  and timeline views to an existing evidence, preserved metadata/placement and
  active analysis, canceled before export without creating views/assets, and
  retained the Save-new workflow. The parent independently read the resulting
  two-view evidence with the integrated CLI, rechecked all recorded asset hashes,
  and verified vault integrity. See [append acceptance](EVIDENCE_APPEND.md) for
  artifacts and the unexercised simultaneous multi-view GUI boundary.
- Rebuilt and installed the main checkout's matching custom kernel, renderer,
  GUI, and tools with `scripts/build-custom-paraver.sh`; install checks passed.
  The standard launcher uses the updated project binary. Existing analyst GUI
  instances were not stopped. Disposable test server processes were stopped.
- With user approval, stale test CFG references to the absent CARM source tree
  now use the tracked `wxparaver-4.12.0` source fixtures.

## View legends

- Built the updated C++ core and passed all **19 CTest suites**: 224 test cases
  passed, 5 optional cases skipped (229 total). This run enabled the real custom
  `paramedir`; original-input opt-ins and two optional wx argv tests were not
  enabled. Log and programmatic counts:
  `build-custom/legend-verification/ctest-final.log` and `test-summary.json`.
- The native wx/kernel exporter probe compared captured RGB and labels against
  real Paraver constructors for categorical, linear/logarithmic/stepped/
  exponential, constant, overflow-range, histogram, and control-role cases.
  It reproduced the native gradient CSV final-range omission. This is actual
  model/extractor execution, not a screenshot palette inference.
- Imported the actual native probe JSON through `capture --legend`, independently
  read it through the real website API, and fetched its managed JSON download:
  HTTP 200, 14 legends, 4 positioned ramps, and visible approximation diagnostics.
  These are authored model probes, not measured application results or a GUI
  Save-evidence click. Desktop and 390-pixel mobile checks had no page overflow.
  Report/screenshot: `native-browser-checks.json`, `native-legend-mobile.png` in
  `build-custom/legend-verification/`.
- Production-DOM regression tests exercise code labels, exact wide codes, RGB
  allowlisting, search, missing legends, gradient samples, real artifact-descriptor
  download links, and native diagnostics arrays. CLI tests verify immutable bytes,
  read/history/export consistency, failed-import rollback, integrity failures,
  bounds, and regeneration preserving the captured palette.

- Actual **Run → Save evidence to PEDRI…** clicks succeeded for both a categorical timeline
  and a histogram with a linear semantic gradient plus categorical control colors,
  on isolated Xvfb/private HOME. Independently reran
  `tests/verify_legend_gui_results.py`: both captures retained matching JSON, CFG,
  PNG, sizes/checksums and exact labels/colors; histogram values remained
  `[4096, 2048]`. Vault integrity passed. This uses an authored transfer fixture,
  not research measurements. Acceptance report and success screenshots:
  `build-custom/legend-verification/native-gui-f1f3xtro/acceptance.json`,
  `step-09.png`, `step-23.png`.
- The full updated GUI is installed in the private project prefix; compiled and
  installed binary SHA-256 values match. User GUI/profile/vaults were untouched;
  test-owned GUI and Xvfb were stopped. Existing running instances must still be
  closed/relaunched by the analyst to use the updated capture path.
- Opened that actual GUI-captured histogram in the production website: its
  gradient, special colors, and code-color control legend were visible together;
  the original JSON download returned HTTP 200 and there were no runtime errors
  or horizontal overflow. Report and website screenshot:
  `build-custom/legend-verification/gui-captured-browser-checks.json` and
  `legend-website-panel.png`.

See [legend research and format](LEGENDS.md).

## Prior regression run (before view legends)

Release build: **214 tests passed** across sixteen CTest suites, with no skips: 64 CFG parser, 10 CFG CLI, 10 CFG UI, 6 native-kernel CFG oracle, 14 open-in-Paraver CLI, 7 open-in-Paraver web/DOM, and the existing 103 regression tests (25 core, 20 analysis/migration, 3 analysis workflows, 12 numerical, 3 user examples, 1 LaceLitho, 20 web, 4 UI layout, 14 Paraver source/native, 1 real-paramedir). Native tests used the private wx/Boost SDK. Optional real-input/native environments were enabled, including `PEDRI_LACELITHO_DIR`. Logs and programmatically counted totals are in `build-custom/open-paraver-verification/ctest-final.log` and `test-summary.json`. The prior CFG and UX runs remain in their respective verification directories.

The prior CFG-metadata UBSan verification run passed **178 tests across thirteen suites**, with no skips and `UBSAN_OPTIONS=halt_on_error=1`; that run predates open-in-Paraver. The separate Paraver source/native suite ran in release verification. The parser's standalone harness and native oracle are separate binaries; CLI acceptance exercises the instrumented core. Log: `build-custom/cfg-metadata-verification/ubsan-final.log`.

## Open-in-Paraver acceptance

- The CLI opens all saved evidence views or a selected view, grouping CFGs by trace. Preflight rejects missing/changed traces, corrupt/unsafe CFGs, foreign views/analyses, and notes-only evidence before launching. Tests verify literal hostile filenames, executable selection, detached lifetime, private logs, and unchanged database/managed assets.
- Website controls use a session/Origin-protected POST with ID-only arguments; browser requests cannot select arbitrary executables or files. Web/production-DOM tests cover request scoping, disabled controls, duplicate clicks, stale acknowledgements, failures, and unsaved editor preservation. Both CLI and web suites are registered in CTest.
- `tests/verify_open_paraver_gui.py` actually loaded the matching custom GUI on a private Xvfb display and HOME. CLI single-view, HTTP all-view, and HTTP selected-view cases showed the expected timeline/histogram titles associated with the correct traces. Interleaved views from two traces reopened correctly; original vault records, revisions, settings, and managed bytes remained unchanged. Native report and screenshot: `build-custom/open-paraver-verification/native-xhyku6mz/report.json` and `all-views.png`.
- Actual browser clicking was separately checked with an explicitly authored process-routing probe, not presented as GUI proof. The control dispatched all four saved views, retained unsaved notes and dirty state, left stored notes unchanged, and had no page overflow at 390 pixels. Probe arguments and browser results are retained in `build-custom/open-paraver-verification/browser-launch-probe.json` and `browser-checks.json`. The native GUI proof is the separate three-case test above; only test-owned GUI/server processes were stopped.

## CFG-derived metadata acceptance

- CLI capture/read/edit/regeneration/relink/remove-view responses, lists, searches, exports, and historical snapshots expose read-only `cfg_metadata` from each snapshot's own verified managed CFG. SQL records/revisions remain unchanged by enrichment; schema stays v2, and exported files match returned JSON.
- Compared configured names, ranges, time units, and filter IDs/operators against the actual matching kernel's `CFGLoader`, including absolute ns/us/ms, relative bounds, obsolete end tags, composed windows, and histogram Alltrace/Allwindow limits. The original LaceLitho CFG and trace were read without modification.
- The real LaceLitho header declares `507702271 ns`, while the actual loaded trace ends at `507734452 ns`. Header-derived ranges are explicitly estimates rather than a false exact reconstruction; the report is retained in `legacy-and-native-verification.json`.
- A copy of the real preserved schema-v1 fixture migrated while retaining all six original revisions and all three managed assets, with original fields preserved apart from expected ownership/type additions. Derived fields were absent from stored SQL bodies; the original baseline stayed schema v1 and integrity checks passed.
- Actual browser QA covered a real custom-GUI transfer capture, an absolute timeline, a relative histogram, the original LaceLitho configuration, and a composed timeline. Names/ranges/filters were visible, CFG sections were read-only, timeline numerical editors remained absent, and composed views showed inherited references rather than a synthetic All filter. Five distinct cases recorded no runtime errors; 390-pixel layout had no horizontal overflow. Results: `browser-checks.json`. Earlier visual captures: `histogram-configuration.png`, `mobile-research-configuration.png`; a later screenshot capture timed out, so final post-review confirmation used DOM checks rather than claiming a new image.
- Independent review reproduced quadratic dependency merging, label-expansion amplification, and a composed-window default-filter rendering bug. Indexed merging, 4 MiB inherited-copy/8 MiB response budgets, bounded selected-function nesting, and derived-filter handling now have regressions. Invalid UTF-8 no longer breaks JSON after capture commit; a year-2300 trace timestamp regression also verified the fix for sanitizer-detected nanosecond overflow. Wide configured event-ID text survives JSON/JavaScript transport.

All CFG verification artifacts above are under `build-custom/cfg-metadata-verification/`. See [metadata design and limits](CFG_METADATA.md).

## Browser UX acceptance

- The actual browser reported a light color scheme and background `rgb(246, 247, 249)`. An authored five-finding fixture showed two hints, three nested groups, and five collapsed main-area summaries measuring 45 pixels high each.
- Two evidence summaries expanded simultaneously; images were added lazily on expansion. **Open details** opened the full inspector; filtering reduced the stack to three matching findings without replacing an active inspector. Dirty-navigation guards remain covered by DOM regression tests.
- A real timeline detail page showed its CFG link, no numerical warning/comparison, and no unit/metric/presentation selectors. Its view-label edit was saved through the UI and independently read back with the CLI, without adding numerical metadata. Mixed-view regression tests retain the histogram controls and check that hidden timeline metadata is never cleared by a label save.
- Desktop and 390-pixel-wide browser checks had no horizontal page overflow; tested interactions recorded no runtime errors. Screenshot: `build-custom/ux-verification/light-workspace.png`. The data used for these UI checks is explicitly authored test data, not measured application findings.

## Analysis-container acceptance

- Schema-v2 analyses own all hints/groups/evidences and first-class recommendations. Tests cover independent same-title hierarchies, persisted selection, explicit scoping, cross-analysis parent/append/view/link refusal, atomic relinking, referenced-evidence deletion protection, and recommendation-aware evidence search.
- A preserved real schema-v1 executable created a disposable legacy vault with an actual CFG, real GUI PNG, real paramedir CSV, old recommendation text, and a historically deleted evidence. Opening a copy with the new executable preserved all three managed assets and all six original revisions (with additive ownership/type metadata), retained evidence IDs/trace references, promoted the live recommendation, and passed integrity checks. The original disposable baseline remained schema v1. Report: `build-custom/analysis-verification/migration-verification.json`.
- Actual browser QA created an application analysis with code/model/environment metadata, saved one recommendation linked to two findings, verified the stored record independently with the CLI, switched to a separate empty analysis, and checked that evidence detail displayed linked recommendations rather than an editable evidence-local recommendation box. A bootstrap regression caught and fixed fetching the analysis list before lazy default-analysis creation.
- The entire custom GUI was rebuilt/installed after the integration change. On an isolated display, the real destination chooser selected a different analysis from the active CLI default. Capture stored its CFG, PNG, and categorical values `4096`/`2048` in the selected analysis, left the active analysis unchanged, and left its evidence list empty. Report and screenshots: `build-custom/analysis-verification/gui-capture-verification.json`, `destination.png`, and `gui-capture-result.png`.
- Core counts, compilers, flags, and other experiment settings were deliberately not added to the analysis record. Existing real-renderer workflows still compare experiments within one analysis and preserve their original inputs.
- Independent review reproduced a double-migration race and loss of access to deleted-child histories after analysis deletion. Schema/active-default checks now repeat under the write lock, analysis deletion protects retained child revisions, and integrity verification checks historical ownership/type/link consistency. Five regression tests include concurrent processes and seven injected-corruption subcases; the final release and sanitizer runs above include these fixes.

Review regressions now cover export refusal for database/object targets and symlink/hardlink aliases, atomic external export, rejected typo/duplicate/incompatible options, and browser-deadline cancellation that kills/reaps the renderer and preserves evidence/history while removing staging.

## Exercised directly

- Built the C++ core and browser server using GNU C++ and CMake on Linux.
- Ran the core regression suite with UndefinedBehaviorSanitizer and `UBSAN_OPTIONS=halt_on_error=1`; no sanitizer failure was reported.
- Ran the browser HTTP regression suite: search/edit/read-back, managed assets, symlink/FIFO rejection, Host/Origin/session checks, and core integration.
- Ran `tests/test_real_paramedir.py` against the installed real renderer (`paraver-kernel 1.0 Build 20260630`). The authored tiny trace and supplied CUDA CFG generated nonempty CSV output and metadata that passed vault integrity verification.
- Separately imported an existing `nsys2prv` kernel test trace into a temporary vault and regenerated it with real paramedir. It produced a 403-byte CSV plus a 65-byte legend CSV, with renderer version/arguments recorded.
- Built and installed the entire patched Paraver GUI and matching kernel/API/renderer into `build-custom/install`, plus standard trace tools and CFGs. Both installcheck targets passed. Native wxWidgets tests also passed, including literal hostile arguments, create/append ID handling, and a 1 MiB JSON response.
- Exercised the real GUI capture on an isolated Xvfb display and private profile: categorical Device-to-host/Host-to-device values `4096`/`2048` were stored with their CFG, raw CSV, and valid PNG. Read-back, integrity, and custom-renderer regeneration preserved the values, CFG, and snapshot. See [custom build details](CUSTOM_PARAVER_BUILD.md). Fixed the actual interpretation-dialog assertion by using a required placeholder rather than the unsupported negative selection index.
- Opened the running browser interface, selected evidence, inspected CFG/numerical-output links, saved analysis notes, and independently read the same evidence back using the CLI. The stored notes matched the browser edit.

Tests that use a fixture executable explicitly identify it as such. These test argument preservation and failure behavior; they do not claim to measure Paraver numerical correctness. The separate real-paramedir test exercises the actual renderer.

## Numerical and interpretation acceptance

- The analyst must choose categorical table, interval-bin histogram, or scalar at numerical capture. This is stored independently of the Paraver window kind; even a 1x1 categorical matrix remains a table when selected.
- Actual authored Paraver traces validated the two-column Device-to-host/Host-to-device table, explicit rejection of multi-cell scalars, and per-trace scalar comparisons. Raw exports and CFG bytes were preserved, and summary rows were separated from data.
- Real LaceLitho `pct_time_gc.cfg` produced GC-window percentages 4.1693580013 and 4.8721545137 for the 1024 and 2048 FoA traces. `duration-2dh.cfg` produced a labeled distribution parsed successfully despite nonfinite summary cells. Config hashes and trace size/mtime remained unchanged.
- The 512 FoA trace lacks events needed by the GC configuration. `paramedir` returned zero without an output file; it was not treated as a successful evidence result. No input repair was attempted.
- Browser validation rendered the real duration data as an SVG distribution with no numerical table, switched it to a categorical table through the interpretation editor, and read back the saved choice. Pure table/histogram evidence hides the irrelevant scalar-comparison section. A separate GC comparison displayed the original scalar spellings and trace labels.
- Histogram charts provide a responsive overview of all ordered bins with exact value/label tooltips and object-row selection. Equal visual bin widths are disclosed; precise numeric edges or density normalization are not inferred from formatted labels.
- Leading-zero, plus-sign, fixed-point, and exponent spellings of exact int64/uint64 values preserve integer values before floating conversion; lexical strings remain available to JavaScript. Quoted tabs do not confuse CSV/TSV delimiter selection.
- The complete GUI linked and an actual categorical-table capture succeeded. Native tests cover explicit-choice cancellation, selected-plane export, exact export precision and output-write failures. Other synced/derived GUI cases retain their source/native test coverage but were not all exercised interactively.

## Boundary of these results

Numerical regeneration is tested, not PNG regeneration. The browser interface is a loopback single-user tool, not a remote service. Synthetic test traces are test inputs, not measured performance findings. The modified Paraver frontend has its own integration tests/build instructions; consult `integrations/README.md` for the exact GUI verification scope and any unavailable prerequisites.
