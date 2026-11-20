# Directed evidence reasoning links

Evidence may lead to other evidence within its owning analysis. This graph is
complementary to the existing Analysis → Hint → Behavior → Evidence → Views
hierarchy: links never move records, replace hierarchy parents, or merge views.
Branching, multiple parents, and directed cycles are supported. A self-link is
rejected. Clients traversing the graph must track visited evidence IDs.

## JSON and compatibility

Every returned evidence has `leads_to`, an array of target evidence IDs:

```json
{"id":"source-id","analysis_id":"analysis-id","leads_to":["target-id"]}
```

The array is an insertion-ordered set, not a ranked inference. Incoming edges
are derived from other records' `leads_to` arrays; no separate parent field is
stored. New evidence persists an empty array. Legacy schema-v2 evidence and
revision snapshots without the field are interpreted as `[]` when returned.
Read-back normalization does not rewrite stored records/history or create
revisions. No database schema migration is needed.

`list`, `show`, `search`, mutation responses, history snapshots, and exports
(including `export --output`) expose this field. Existing IDs, hierarchy,
metadata, ordered views, trace references, recommendation citations, and managed
asset bytes are preserved by link mutations.

## CLI

```text
pa-vault link SOURCE_ID --to TARGET_ID [--analysis ANALYSIS_ID]
pa-vault unlink SOURCE_ID --to TARGET_ID [--analysis ANALYSIS_ID]
```

Both commands return the updated source evidence. Destination is a literal
existing evidence ID, never a title. Default scope is the active analysis;
explicit `--analysis` does not change the active selection. A fresh vault
without a selected/existing analysis cannot lazily create a default analysis as
a side effect of either operation.

Source and target must both be live evidence in the selected analysis. Both
are loaded and validated inside one `BEGIN IMMEDIATE` write transaction,
including on duplicate add or absent remove. Missing, deleted, foreign-analysis,
wrong-type, and self endpoints fail without changing records/history/assets.

A changed edge set updates only the source's `leads_to` and `updated_at`, and
adds one source revision with operation `link` or `unlink`. Targets are not
revised. Adding an existing edge or removing an absent edge is a no-op: no
changed timestamp, revision, or stored-body rewrite. Other evidence changes,
including moves and view appends, retain the edge set.

## HTTP

`POST /api/link` and `POST /api/unlink` accept only URL-encoded form fields:

- `id`: source evidence ID, required
- `to`: target evidence ID, required
- `analysis`: optional explicit analysis ID

The response is the updated source JSON. These endpoints use the existing
Host/Origin, cross-site request rejection, session CSRF token, body bounds,
content type, duplicate-field rejection, field allowlist, and argv-based CLI
execution protections. IDs must use letters, digits, `_`, or `-`, and meet the
existing nonempty/length/option-prefix rules. Paths, shell commands, executable
selection, and arbitrary CLI fields are not accepted. GET returns 405;
malformed requests return 400; ownership/endpoint violations return 422.

## Deletion and integrity

**Deletion is rejected while any live incoming or outgoing reasoning edge
exists.** Unlink those edges explicitly first. The edge check and deletion run
in the same write transaction, so deletion cannot race a new link into a dangling
live endpoint. Existing recommendation-citation deletion protection still
applies. Refusing deletion avoids silently changing another analyst's reasoning
or synthesizing multiple revisions from a delete request.

Unlinking does not erase historical links. After unlinking, an endpoint may be
deleted, and its addressable retained history still explains prior links.
`verify` validates live links against live evidence and historical links against
retained live/deleted identities, including same-analysis ownership, correct
type, array shape, uniqueness, and absence of self-links. Cycles are valid and
are not integrity errors.

## Tests and integration

```sh
cmake -S . -B build-links -DCMAKE_BUILD_TYPE=Release
cmake --build build-links -j4
PA_VAULT_BIN="$PWD/build-links/pa-vault" \
  python3 -m unittest discover -s tests -p 'test_evidence_links*.py' -v
```

`test_evidence_links.py` exercises the actual CLI/SQLite path, revisions,
branching/cycles, idempotence, invalid endpoints/rollback, retained legacy
snapshots, asset/hierarchy preservation, concurrent additions, and verification.
`test_evidence_links_web.py` runs the actual HTTP server with the actual CLI,
checks committed state by independent CLI reads, and exercises security/scoping.
Set `PA_VAULT_WEB_BIN` only when the web executable is not beside `PA_VAULT_BIN`.

Both suites are registered in CTest as `evidence_links` and `evidence_links_web`.
