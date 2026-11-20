#!/usr/bin/env python3
"""Narrow GUI-only build using an existing matching SDK/kernel, read-only.

No configure, make, install, or writes run in the reference checkout. Only the
changed popupmenu translation unit is rebuilt; all other GUI sources MUST match.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--reference', type=Path, required=True)
a = p.parse_args()
reference = a.reference.resolve()
if reference == ROOT:
    raise SystemExit('Use a separate worktree: reference install must remain read-only')
source = ROOT / 'wxparaver-4.12.0/src/wxparaver'
old_source = reference / 'wxparaver-4.12.0/src/wxparaver'
old_build = reference / 'build-custom/gui'
out = ROOT / 'build-custom/append-native'
out.mkdir(parents=True, exist_ok=True)
makefile = old_build / 'src/Makefile'
variables = dict(re.findall(r'^([A-Za-z_][A-Za-z_0-9]*)[ \t]*=[ \t]*(.*)$', makefile.read_text().replace('\\\n', ''), re.M))

def value(name):
    text = variables[name]
    for _ in range(15):
        if '$(' not in text:
            return text
        text = re.sub(r'\$\((\w+)\)', lambda m: variables.get(m[1], ''), text)
    raise RuntimeError('recursive make variable: ' + name)

objects = shlex.split(value('wxparaver_bin_OBJECTS'))
for path in (source / 'include').glob('*.h'):
    if path.name != 'popupmenu.h' and path.read_bytes() != (old_source / 'include' / path.name).read_bytes():
        raise SystemExit('Unchanged-object reuse refused: header ' + path.name + ' differs from reference')
for obj in objects:
    if obj == 'popupmenu.o':
        continue
    cpp = obj[:-2] + '.cpp'
    if (source / 'src' / cpp).read_bytes() != (old_source / 'src' / cpp).read_bytes():
        raise SystemExit('Unchanged-object reuse refused: ' + cpp + ' differs from reference')
# Public model/ABI must match the installed kernel exactly.
kernel = ROOT / 'wxparaver-4.12.0/src/paraver-kernel'
for directory in ('api', 'include'):
    for path in (kernel / directory).glob('*.h'):
        old = reference / path.relative_to(ROOT)
        if path.read_bytes() != old.read_bytes():
            raise SystemExit('Kernel ABI reuse refused: ' + str(path))
flags = shlex.split(' '.join(value(n) for n in ('DEFS', 'AM_CPPFLAGS', 'CPPFLAGS', 'AM_CXXFLAGS', 'CXXFLAGS')))
# Prefer this worktree's changed header; config.h remains the matching build's.
flags = ['-I' + str(source / 'include'), '-I' + str(source / 'icons'), '-I' + str(old_build)] + flags
compile_command = ['g++', *flags, '-c', str(source / 'src/popupmenu.cpp'), '-o', str(out / 'popupmenu.o')]
link_command = ['g++', *shlex.split(' '.join(value(n) for n in ('AM_CXXFLAGS', 'CXXFLAGS', 'AM_LDFLAGS', 'LDFLAGS'))),
                '-o', str(out / 'wxparaver.bin'),
                *[str(out / obj if obj == 'popupmenu.o' else old_build / 'src' / obj) for obj in objects],
                *shlex.split(value('wxparaver_bin_LDADD')), *shlex.split(value('LIBS'))]
with (out / 'build.log').open('w') as log:
    for command in (compile_command, link_command):
        log.write(shlex.join(command) + '\n'); log.flush()
        result = subprocess.run(command, cwd=out, stdout=log, stderr=subprocess.STDOUT)
        if result.returncode:
            raise SystemExit('Native build failed; see ' + str(out / 'build.log'))
# A local runtime prefix uses the new binary and read-only resource/library links.
prefix = ROOT / 'build-custom/install'
(prefix / 'bin').mkdir(parents=True, exist_ok=True)
for path in (reference / 'build-custom/install').iterdir():
    if path.name != 'bin' and not (prefix / path.name).exists():
        (prefix / path.name).symlink_to(path, target_is_directory=path.is_dir())
for path in (reference / 'build-custom/install/bin').iterdir():
    target = out / 'wxparaver.bin' if path.name == 'wxparaver.bin' else path
    local = prefix / 'bin' / path.name
    if path.name == 'wxparaver.bin' and local.exists() and local.resolve() != target.resolve():
        raise SystemExit('Refusing to replace an existing different GUI: ' + str(local))
    if not local.exists():
        local.symlink_to(target)
sdk = ROOT / '.deps/paraver/root/usr'
sdk.parent.mkdir(parents=True, exist_ok=True)
if not sdk.exists():
    sdk.symlink_to(reference / '.deps/paraver/root/usr', target_is_directory=True)
cli = ROOT / 'build/pa-vault'
cli.parent.mkdir(exist_ok=True)
if not cli.exists():
    cli.symlink_to(reference / 'build/pa-vault')
(out / 'build-report.json').write_text(json.dumps({'binary':str(out / 'wxparaver.bin'),
    'sha256':hashlib.sha256((out / 'wxparaver.bin').read_bytes()).hexdigest(), 'reference':str(reference),
    'compile':compile_command, 'link':link_command, 'unchanged_objects_reused':len(objects)-1}, indent=2))
print(out / 'wxparaver.bin')
