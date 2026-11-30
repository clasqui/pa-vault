# Add views to existing PEDRI evidence from Paraver

The patched native **Run** submenu now has two independent actions, available
for timelines, histograms, and window-browser selections:

- **Save evidence to PEDRI…** retains the existing create-new-evidence workflow.
- **Add views to existing PEDRI evidence…** appends to a selected, already-existing
  evidence. It does not ask for a replacement title or new hint/group.

## Append workflow

1. Choose the views, including offered visible synchronization-group members.
2. Select the vault if neither `PEDRI_HOME` nor legacy `PA_VAULT_HOME` is set, then explicitly confirm the
   destination analysis. This does **not** change the globally active analysis.
3. Select existing evidence. Each row shows its **title [ID] — hint [ID] /
   behavior/effect group [ID]**. Repeated titles remain separate destinations.
   The required placeholder does not select an evidence implicitly. An analysis
   with no evidence is rejected without creating anything; use Save first.
4. For each histogram, explicitly choose categorical table, interval histogram,
   or single value, just as in Save. Timelines do not ask for numerical intent.
5. The existing exporter captures authoritative CFGs, snapshots, live legends,
   and current histogram data. Import runs synchronously with literal argv.

Append preserves the evidence ID, title, analysis, group, parent hint, notes,
recommendations, tags, existing views, and existing managed bytes. Every view
import receives the selected **`--analysis`, `--evidence`, `--hint-id`, and
`--group-id`**, including the first view. Changing placement is a separate Move
operation, never an implicit side effect of append.

Canceling view/analysis/evidence/interpretation selection happens before staging
or export, so it cannot create orphan evidence or managed assets. The append
selector only reads; it never creates hints/groups. Save retains its explicit
hierarchy-creation path.

## Stale destinations and failures

The existing CLI validates the explicit evidence and strict destination IDs
inside each capture write transaction, before staging managed assets. A deleted
or foreign evidence, deleted hint/group, or evidence moved after selection is
rejected, without changing records, revisions, or managed objects. Deleted IDs
cannot be interpreted as new parent titles. No `src/core.cpp` change is required.

A multi-view capture is **not an all-or-nothing transaction across all views**:
if a later import fails, earlier successful imports remain, as in Save. The
error dialog identifies the evidence and retains exported originals for manual
recovery. This is distinct from cancellation before export, which leaves no
capture files. Refresh/reselect the destination after a concurrent move; use
Move separately if placement should change.

## Isolated native build

The integrated main checkout was also rebuilt with
`./scripts/build-custom-paraver.sh`, including matching kernel/GUI installation
and install checks. The standard `./scripts/paraver-evidence.sh` launcher now uses
the updated binary at `build-custom/install/bin/wxparaver.bin`. Restart old GUI
instances to use the new menu; running analyst instances were not terminated.

The tested worktree build reused the original checkout's existing matching
SDK/kernel and unchanged GUI objects read-only. It neither runs make/install in
the reference tree nor modifies the analyst's installed/running GUI.

```sh
python3 scripts/build-worktree-paraver.py \
  --reference /home/mclasca/Documents/BePPP/deries/pa-vault
./scripts/paraver-evidence.sh
```

The helper checks unchanged GUI sources/headers and public kernel headers before
object reuse; it is intentionally a narrow GUI-only worktree build, not a
replacement for the normal full build. It refuses an identical worktree/reference
and refuses to replace a different pre-existing worktree GUI. Build commands and
output are retained under `build-custom/append-native/`.

Verified native binary:

```text
/home/mclasca/Documents/BePPP/deries/pa-vault-append/build-custom/append-native/wxparaver.bin
```

`build-custom/install/bin/wxparaver.bin` resolves to that worktree-local binary;
the normal worktree launcher uses it. Kernel/runtime resources remain read-only
links to the matching original build. A normal launch can still forward to an
already-running old Paraver unless single-instance mode is disabled. Verification
used private HOME/Xvfb with single-instance mode disabled and Wayland unset.

## Tests and actual verification

Test-first source/selector assertions were observed failing before the append
implementation. With the existing private SDK enabled, these suites passed:

- `test_native_evidence_append.py`: **3 tests**. Source integration contract;
  actual wx modal selection on private Xvfb (duplicate titles, placement display,
  empty hierarchy, placeholder/cancel, malformed/foreign placement); production
  native import-loop execution against the real CLI (two views appended to the
  same pre-existing ID; metadata preservation; moved/deleted/foreign refusal,
  with complete export, database bytes, and managed-object bytes unchanged).
- `test_native_evidence_destination.py`: **1 test**, preserving Save's actual wx
  hierarchy-selection, explicit creation, and cancellation behavior.
- `test_paraver_integration.py`: **15 tests**, preserving the existing native
  capture/export/interpretation/argv/create-then-append contracts.
- `test_analysis.py`: **30 tests**, including transactional strict destinations.

These helper/transport tests are **not** the complete GUI proof. Separately,
actual native menu clicks on private Xvfb appended a categorical histogram and
then a timeline to a pre-existing notes-only evidence in an analysis different
from the active analysis. Independent readback verified:

- Same evidence ID/title/analysis/placement, preserved notes/tags and original
  first view; active analysis unchanged and its evidence list empty.
- Histogram columns `Device-to-host`, `Host-to-device`, values `4096`, `2048`,
  explicit table interpretation, raw CSV, PNG, CFG, and live legend.
- CFG/artifact SHA-256 and size agreement; nontrivial PNG dimensions; parsed CFG
  metadata and available captured legends; vault integrity succeeds.
- Canceling the actual histogram interpretation dialog before the first import
  left the pre-existing evidence with no views, no managed objects, and no
  staging exports.
- The original **Save evidence to PEDRI…** action created a separate timeline evidence
  through its title/analysis/hint/group dialogs.

Artifacts: `build-custom/append-native/gui/acceptance.json`,
`histogram-readback.json`, `cancel-readback.json`, native logs, and the action log
and screenshots referenced by `session.json`. Screenshots `step-02.png` and
`step-07.png` show the two menu actions and the evidence/placement selector;
`step-10.png` and `step-13.png` show actual append acknowledgements.
The GUI test did not exercise a simultaneous multi-view append or scalar/bin
capture; those retain the shared control flow covered by native tests.

Re-run the helper/native tests from the worktree:

```sh
SDK=/home/mclasca/Documents/BePPP/deries/pa-vault/.deps/paraver/root/usr
export PEDRI_WX_CONFIG="$SDK/lib/x86_64-linux-gnu/wx/config/gtk3-unicode-3.2"
export PEDRI_WX_PREFIX="$SDK" PEDRI_XVFB="$SDK/bin/Xvfb"
export PEDRI_BIN="$PWD/build/pedri"
export LD_LIBRARY_PATH="$SDK/lib/x86_64-linux-gnu:$SDK/lib/x86_64-linux-gnu/sdl2-classic"
export PEDRI_WX_CXXFLAGS="$($PEDRI_WX_CONFIG --prefix="$SDK" --cxxflags) -I$SDK/include"
export PEDRI_WX_LIBS="$($PEDRI_WX_CONFIG --prefix="$SDK" --libs)"
python3 -m unittest discover -s tests -p 'test_native_evidence*.py'
python3 -m unittest discover -s tests -p test_paraver_integration.py
python3 -m unittest discover -s tests -p test_analysis.py
```

`tests/verify_append_gui_capture.py` starts a disposable native session with
`--start --reference PATH`, records X11 actions via `--action ...`, saves the
first histogram readback with `--checkpoint`, verifies the pre-export
cancellation with `--check-cancel`, and validates the final two-view append plus
Save regression with `--verify`. Use `--stop` to terminate only its owned GUI and
Xvfb processes. Retain/archive the previous `build-custom/append-native/gui/`
artifacts before starting a fresh session. It needs the existing reference
`verification/profile-setup` helper and the authored fixture's tracked
`wxparaver-4.12.0` CFG path; no substitute toolchain or download is used.

The integrated CMake configuration registers `native_evidence_append` alongside
`native_evidence_destination`. No commits were made.
