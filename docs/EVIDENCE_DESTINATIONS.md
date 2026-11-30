# Evidence destinations

Evidence follows **Analysis → Hint → behavior/effect group → Evidence → Views**.
Destinations are always within one analysis; these controls do not transfer
records between analyses.

## Move an existing evidence

1. Open the evidence's details in the browser.
2. Expand **Move evidence**.
3. Select the destination hint, then one of its existing groups.
4. Click **Move**. If any editor has unsaved changes, confirm discarding them or
   cancel to retain the edits.

The current hint/group are initially selected. Selecting the current group is a
no-op, so the button stays disabled. A hint with no groups cannot receive evidence
until a group exists. A failed move retains unsaved edits.

Moving preserves the evidence ID, attached views, managed assets, notes, tags,
and recommendation links. The move is recorded in revision history. Previous
revisions retain their original destination. A missing destination, a destination
from another analysis, or a group/hint mismatch is rejected atomically.

The CLI equivalent uses existing identifiers, not titles:

```sh
build/pedri --vault VAULT move EVIDENCE_ID \
  --analysis ANALYSIS_ID --hint HINT_ID --group GROUP_ID
```

`--hint` is optional; when supplied, it verifies that the selected group belongs
to that hint. `--group` is required. The command does not create missing parents
or change the globally active analysis. Moving to the current destination does
not create an extra revision.

## Choose a destination when capturing from Paraver

In the patched Paraver GUI, use **Run → Save evidence to PEDRI…**. After choosing the
analysis and any required numerical interpretations, choose a destination hint
and behavior/effect group. Existing choices display IDs to distinguish duplicate
titles. The group choices are restricted to the selected hint.

You can also choose **Create new …** and enter a title. An empty hierarchy offers
that path with suggested titles `Unsorted` and `Ungrouped`. Canceling either
selection/title dialog does not export views or import evidence. New parents are
created only after both choices are confirmed; an import/export failure after
that can leave the explicitly created empty parents in the vault.

All selected views use the same explicit analysis, hint, and group. Subsequent
views append to the same newly created evidence rather than creating separate
findings. Capturing into another analysis does not change the vault's active
analysis.

Native imports use strict `--hint-id` and `--group-id` options; creating a new
group uses strict `--hint-id`. These cannot reinterpret a deleted selected ID as
a title and create a replacement. The core checks the confirmed destination
inside each write transaction. If another client moves evidence between view
imports, the stale append is rejected rather than silently following the move.
Already imported views remain saved, and the GUI retains export files on import
failure for diagnosis/recovery.

The CLI's legacy `--hint`/`--group` title-or-ID capture workflow is still supported.
When appending to evidence, any supplied destination must match its current
placement; omit destination options to append without that constraint. Do not
combine `--hint` with `--hint-id` or `--group` with `--group-id`.

These Paraver controls require rebuilding the patched GUI; an already running
older binary will not gain the new dialogs. Use an isolated test instance or
close the old instance before launching the rebuilt one, because single-instance
forwarding can otherwise send a launch to the older GUI.

## Verification

- Core tests cover preservation of evidence/views/assets/recommendation links,
  original and moved revision snapshots, ownership/missing-parent validation,
  rollback on a failed database write, and no-op moves.
- HTTP and production-DOM tests cover session/Origin protection, strict field
  validation, explicit analysis scope, dependent destination selectors, dirty
  edits, duplicate submits, refresh, and stale responses. A real browser move was
  independently read back through the CLI.
- Real wx dialog tests run under private Xvfb, including existing/new destinations,
  empty hierarchy, duplicate titles, invalid titles, cancellation, and foreign
  ownership rejection. Configure `PEDRI_WX_CONFIG`, `PEDRI_WX_PREFIX`, and
  `PEDRI_XVFB` when the SDK/tools are not on the normal search path.
- A complete native **Run → Save evidence to PEDRI…** capture was exercised on isolated
  HOME/Xvfb using the rebuilt GUI. It selected an existing hint/group in a
  non-active analysis and retained the globally active analysis. Independent
  readback checked the CFG, PNG, CSV, legend, sizes/checksums, and categorical
  values `4096` and `2048` from an authored synthetic fixture. Vault verification
  returned no issues. This is capture verification, not PNG regeneration.

Local GUI evidence and reproduction instructions are retained under
`build-custom/native-destination/`, including `FULL-CAPTURE-VERIFICATION.md` and
`full-capture-strict-id-verification/report.json`. The latter was rerun against
the final strict-ID binary after destination-race fixes. Independent code
re-review passed; the 15 CTest suites not blocked by the fixtures below passed.

The broader regression run is not fully green: `analysis_workflow`,
`numerical_cli`, `user_examples`, `real_paramedir`, and (when its native SDK is
available) `cfg_metadata_oracle` reference absent baseline
fixtures under `wxparaver-4.12-carm/`. Those unrelated fixture paths were not
changed by this feature.
