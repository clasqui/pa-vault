# Analyses and linked recommendations

## Model

A vault can contain several independent application analyses:

```text
Vault
└── Analysis: code name, programming model, execution environment
    ├── Hint
    │   └── Behavior/effect group
    │       └── Evidence
    │           └── One or more views: trace + CFG + captured results
    └── Recommendation
        └── Links to one or more evidences from this analysis
```

The analysis is the workspace for investigating one application. Use its title
for the investigation name, `code_name` for the application, `programming_model`
for MPI/OpenMP/CUDA/etc., and `execution_environment` for where it ran. All fields
can be edited as the analysis develops; migrated data starts without invented
application metadata.

Core counts, compilers, compilation flags, and other per-experiment settings are
intentionally **not** analysis fields. Different runs remain comparable inside
one analysis. Trace-level experiment metadata is not implemented by this change.

Recommendations are first-class analysis records, not free-text properties of
individual evidence records. A recommendation has a title, notes, and a nonempty
set of evidence IDs. Several recommendations may cite the same evidence, and a
recommendation may cite several evidences, including comparative/multi-view ones.
Cross-analysis links are rejected. Deleting cited evidence is refused until its
recommendation links are removed or changed.

## CLI workflow

```sh
./build/pa-vault analysis create \
  --title 'Application communication investigation' \
  --code-name 'My application' \
  --programming-model 'MPI + CUDA' \
  --execution-environment 'MareNostrum 5'
./build/pa-vault analysis current
./build/pa-vault list --type analysis
```

Creating an analysis selects it as the active CLI analysis. Its returned `id` is
an opaque identifier, not the title. Switch with `analysis use ANALYSIS_ID`.
Existing capture, hint, group, evidence, regeneration, and search commands use the
active analysis by default. Pass `--analysis ANALYSIS_ID` to operate explicitly in
another analysis without changing that default.

```sh
./build/pa-vault hint create --analysis ANALYSIS_ID \
  --title 'Communication efficiency' --justification 'Poor scaling'
./build/pa-vault group create --analysis ANALYSIS_ID \
  --hint 'Communication efficiency' --title 'Data movement structure'
./build/pa-vault capture --analysis ANALYSIS_ID \
  --title 'Serialized transfers' --hint 'Communication efficiency' \
  --group 'Data movement structure' \
  --trace /path/to/run.prv --cfg /path/to/view.cfg --artifact /path/to/view.png
./build/pa-vault recommendation create --analysis ANALYSIS_ID \
  --title 'Overlap independent transfers' \
  --notes 'The transfer structure and duration comparison support this change' \
  --evidences EVIDENCE_ID_1,EVIDENCE_ID_2
```

Use actual returned IDs in place of the uppercase placeholders. Recommendation
links accept a comma-separated set of evidence IDs, not view IDs or trace names.

```sh
./build/pa-vault list --type recommendation --analysis ANALYSIS_ID
./build/pa-vault edit RECOMMENDATION_ID --type recommendation \
  --analysis ANALYSIS_ID --notes 'Refined action' --evidences EVIDENCE_ID_2
./build/pa-vault edit ANALYSIS_ID --type analysis --code-name 'Renamed application'
./build/pa-vault export --analysis ANALYSIS_ID --output /path/outside/vault/analysis.json
```

Duplicate hint/group titles in separate analyses remain separate. Supplying a
foreign analysis's parent or evidence ID is an error, not a request to silently
create another record. Nonempty analyses and hierarchy parents cannot be deleted.
An analysis also remains while its deleted children have retained revisions, so
those histories and their managed files stay addressable. There is no destructive
history-purge operation in this workflow.
Exports are scoped metadata snapshots; they still do not include artifact bytes
or original trace files.

## Browser and Paraver

The browser has an analysis selector and analysis metadata editor, plus an
analysis-level recommendation editor with evidence links. Switching analyses
changes the hierarchy, evidence/search results, and recommendations together.
Opening an evidence shows the recommendations that cite it.

Paraver's **Run → Save evidence…** asks for the destination analysis before
exporting files. The selected analysis ID is passed on every view import. This
choice does not silently change the CLI's active analysis.

## Existing vaults

Schema-v1 vaults are migrated transactionally to schema v2 when opened. Their
existing hierarchy is assigned to **Imported analysis**, preserving identifiers,
CFGs, images, raw numerical exports, trace references, and historical revisions.
Nonempty old evidence-local recommendation text is retained and promoted to
analysis-owned recommendations linked to the original evidence. Unknown future
schemas remain rejected rather than rewritten.

For old scripts that do not select an analysis, the active analysis supplies the
scope. A fresh vault can lazily create **Default analysis** for these commands,
so an evidence is never outside an analysis. For new workflows, explicitly
create/select the application analysis instead of relying on that placeholder.

Back up an existing vault before upgrading: preserve `vault.sqlite3` and all
`objects/` files together with no writer active. Do not open a schema-v2 vault
with the older executable. Legacy `--recommendations` CLI text remains a
compatibility path; use first-class recommendation records in new workflows.
