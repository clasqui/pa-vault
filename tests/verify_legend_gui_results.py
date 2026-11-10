"""Assert real GUI captures by independently reading the disposable vault CLI.
Run with system Python (Pillow), after verify_legend_gui_capture.py GUI actions.
"""
import hashlib
import json
from pathlib import Path
import subprocess
from PIL import Image
from numerical_fixture import ROOT

base = ROOT / 'build-custom/legend-verification'
state = json.loads((base / 'gui-session.json').read_text())
out = Path(state['out'])
vault = out / 'vault'

def cli(*args):
    result = subprocess.run([str(ROOT / 'build/pa-vault'), '--vault', str(vault), *args], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)

records = cli('list', '--type', 'evidence')
assert len(records) == 2, len(records)
checks = []
for listed in records:
    evidence = cli('show', listed['id'])
    (out / ('independent-cli-show-' + evidence['id'] + '.json')).write_text(json.dumps(evidence, indent=2) + '\n')
    assert len(evidence['views']) == 1
    view = evidence['views'][0]
    artifacts = [view['cfg'], *view['artifacts']]
    for artifact in artifacts:
        path = vault / artifact['path']
        assert path.resolve().is_relative_to(vault.resolve())
        data = path.read_bytes()
        assert len(data) == artifact['size']
        assert hashlib.sha256(data).hexdigest() == artifact['hash']
    legend_artifact, = [a for a in view['artifacts'] if a.get('role') == 'legend']
    raw = json.loads((vault / legend_artifact['path']).read_text())
    assert view['legend']['status'] == 'available'
    assert raw['version'] == 1 and raw['legends'] == view['legend']['legends']
    assert view['legend']['source_artifact'] == legend_artifact
    png, = [a for a in view['artifacts'] if a['path'].endswith('.png')]
    assert (vault / png['path']).read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
    image = Image.open(vault / png['path']).convert('RGB')
    assert image.width > 100 and image.height > 50
    pixels = image.getcolors(image.width * image.height)
    counts = {'#%02x%02x%02x' % rgb: count for count, rgb in pixels}
    legends = raw['legends']
    if view['kind'] == 'timeline':
        assert legends[0]['kind'] == 'categorical'
        assert [(e['value'], e['label'], e['color']) for e in legends[0]['entries']] == [
            ('0','End','#000000'), ('1','Device-to-host','#0000ff'), ('2','Host-to-device','#ffffff')]
        assert counts['#0000ff'] > 100 and counts['#ffffff'] > 100
    else:
        gradient, = [l for l in legends if l['kind'] == 'gradient']
        assert gradient['role'] == 'semantic' and gradient['scale'] == 'linear'
        assert (gradient['min'], gradient['max']) == ('2048','4096')
        assert len(gradient['entries']) == 21
        assert [(e['value'],e['label'],e['color'],e['position']) for e in (gradient['entries'][0],gradient['entries'][-1])] == [
            ('2048','2,048','#00ff00',0),('4096','4,096','#0000ff',1)]
        control, = [l for l in legends if l['role'] == 'control']
        assert [(e['value'],e['label'],e['color']) for e in control['entries']] == [
            ('1','Device-to-host','#0000ff'),('2','Host-to-device','#ffffff')]
        assert counts['#00ff00'] > 100 and counts['#0000ff'] > 100
        table, = view['numerical']['tables']
        assert table['columns'] == ['Device-to-host','Host-to-device']
        assert table['rows'][0]['values'] == [4096,2048]
    checks.append({'evidence_id':evidence['id'], 'kind':view['kind'], 'managed_legend':legend_artifact,
                   'png':png['path'], 'png_dimensions':list(image.size),
                   'pixel_counts':{c:counts.get(c,0) for c in ['#000000','#0000ff','#ffffff','#00ff00']},
                   'artifact_checksums_verified':True,'exact_colors_and_labels_verified':True,
                   'legend_roles':[l['role'] for l in legends]})
assert cli('verify') == {'ok':True,'issues':[]}
assert state['probe']['exit_code'] == 0 and '1 passed' in state['probe']['stdout']
(out / 'gui-session.json').write_text(json.dumps(state, indent=2)+'\n')
report = {'ok':True,'native_gui_capture_count':len(checks),'checks':checks,'probe':state['probe'],
          'home':state['env']['HOME'],'display':state['env']['DISPLAY'],
          'timeline_success_screenshot':str(out/'step-09.png'), 'histogram_success_screenshot':str(out/'step-23.png'),
          'action_transcript':str(out/'gui-session.json'), 'raw_report':str(out/'report.json'),
          'fixture':'authored transfer trace, not measured research input'}
(out / 'acceptance.json').write_text(json.dumps(report, indent=2)+'\n')
print(json.dumps(report, indent=2))
