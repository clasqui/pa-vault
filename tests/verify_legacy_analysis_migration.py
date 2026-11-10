"""Exercise migration using a real preserved schema-v1 executable and artifacts.

Usage: python tests/verify_legacy_analysis_migration.py prepare|verify
Only writes the disposable build-custom/analysis-verification fixtures.
"""
import collections
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

from numerical_fixture import ROOT, make_transfer_fixture

OUT = ROOT / 'build-custom/analysis-verification'
OLD = OUT / 'pa-vault-legacy-v1'
NEW = ROOT / 'build/pa-vault'
BASE = OUT / 'baseline-v1'
DEST = OUT / 'migrated-vault'


def cli(binary, vault, *args):
    r = subprocess.run([str(binary), '--vault', str(vault), *map(str, args)],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def schema(vault):
    with sqlite3.connect(f'file:{vault / "vault.sqlite3"}?mode=ro', uri=True) as db:
        return db.execute('PRAGMA user_version').fetchone()[0]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare():
    assert schema(BASE) == 1
    assert cli(OLD, BASE, 'list') == [], 'Preparation requires an empty disposable v1 vault'
    trace, cfg = make_transfer_fixture(OUT / 'legacy-inputs')
    renderer = ROOT / 'build-custom/install/bin/paramedir'
    prefix = trace.parent / 'data'
    subprocess.run([str(renderer), '-npr', str(trace), str(cfg), str(prefix)], check=True,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    image = ROOT / 'build-custom/verification/startup.png'
    e = cli(OLD, BASE, 'capture', '--title', 'Legacy transfer evidence', '--trace', trace,
            '--cfg', cfg, '--kind', 'histogram', '--result', 'table', '--presentation', 'table',
            '--data', prefix.with_suffix('.csv'), '--artifact', image,
            '--recommendations', 'Overlap independent copies', '--notes', 'Legacy observation')
    cli(OLD, BASE, 'edit', e['id'], '--notes', 'Updated legacy observation')
    deleted = cli(OLD, BASE, 'create', '--title', 'Deleted historical evidence',
                  '--recommendations', 'Retain this recommendation in history')
    cli(OLD, BASE, 'delete', deleted['id'])
    exported = cli(OLD, BASE, 'export')
    (OUT / 'baseline-export.json').write_text(json.dumps(exported, indent=2))
    hashes = {str(p.relative_to(BASE)): digest(p) for p in (BASE / 'objects').rglob('*') if p.is_file()}
    (OUT / 'baseline-asset-hashes.json').write_text(json.dumps(hashes, indent=2))
    print(json.dumps({'baseline_schema': schema(BASE), 'evidence_id': e['id'],
                      'deleted_evidence_id': deleted['id'], 'managed_assets': len(hashes)}, indent=2))


def verify():
    assert schema(BASE) == 1
    assert not DEST.exists(), 'Use a fresh migration destination'
    shutil.copytree(BASE, DEST)
    before = json.loads((OUT / 'baseline-export.json').read_text())
    hashes = json.loads((OUT / 'baseline-asset-hashes.json').read_text())
    active = cli(NEW, DEST, 'analysis', 'current')
    assert active['title'] == 'Imported analysis'
    assert schema(DEST) == 2
    after = cli(NEW, DEST, 'export', '--analysis', active['id'])
    assert [e['id'] for e in after['evidence']] == [e['id'] for e in before['evidence']]
    for record_type in ['hints', 'groups', 'evidence']:
        for old in before[record_type]:
            current = next(o for o in after[record_type] if o['id'] == old['id'])
            assert current['analysis_id'] == active['id']
            assert current['type'] == {'hints': 'hint', 'groups': 'group', 'evidence': 'evidence'}[record_type]
            assert {k: v for k, v in current.items() if k not in ('analysis_id', 'type')} == old
    old_revisions = collections.Counter(json.dumps(r, sort_keys=True) for r in before['revisions'])
    stripped = []
    for r in after['revisions']:
        r = dict(r)
        r['snapshot'] = {k: v for k, v in r['snapshot'].items() if k not in ('analysis_id', 'type')}
        stripped.append(json.dumps(r, sort_keys=True))
    retained = collections.Counter(stripped)
    assert not (old_revisions - retained), 'A historical revision was lost or rewritten beyond ownership metadata'
    assert hashes == {str(p.relative_to(DEST)): digest(p) for p in (DEST / 'objects').rglob('*') if p.is_file()}
    recs = after['recommendations']
    assert any(r['notes'] == 'Overlap independent copies' and r['evidence_ids'] == [before['evidence'][0]['id']] for r in recs)
    assert cli(NEW, DEST, 'verify', '--analysis', active['id'])['ok']
    assert cli(NEW, DEST, 'analysis', 'current')['id'] == active['id']
    assert len(cli(NEW, DEST, 'list', '--type', 'analysis')) == 1
    assert schema(BASE) == 1, 'The preserved baseline must remain schema v1'
    report = {'migration': 'schema 1 -> 2', 'source': 'Actual preserved schema-v1 executable',
              'analysis_id': active['id'], 'managed_assets_unchanged': len(hashes),
              'historical_revisions_retained': sum(old_revisions.values()),
              'linked_recommendations': len(recs), 'integrity_ok': True}
    (OUT / 'migration-verification.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    {'prepare': prepare, 'verify': verify}[sys.argv[1]]()
