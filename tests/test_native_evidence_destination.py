"""Real wx modal destination dialogs on a private Xvfb display.

Set PA_VAULT_WX_CONFIG to a relocated wx config, PA_VAULT_WX_PREFIX to
its SDK prefix, PA_VAULT_XVFB to Xvfb, and PA_VAULT_BIN to the real CLI.
No analyst GUI or HOME is touched. This tests hierarchy selection, not capture.
"""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'wxparaver-4.12.0/src/wxparaver/src/popupmenu.cpp'


class NativeDestination(unittest.TestCase):
    def test_real_wx_hierarchy_selection_and_cancel(self):
        source = SOURCE.read_text()
        self.assertIn('static bool selectEvidenceHierarchy(', source,
                      'native capture needs a reusable hierarchy selection helper')
        wx_config = os.environ.get('PA_VAULT_WX_CONFIG') or shutil.which('wx-config')
        xvfb = os.environ.get('PA_VAULT_XVFB') or shutil.which('Xvfb')
        if not wx_config or not xvfb:
            self.skipTest('wxWidgets GUI SDK and Xvfb required')
        config = [wx_config]
        if os.environ.get('PA_VAULT_WX_PREFIX'):
            config.append('--prefix=' + os.environ['PA_VAULT_WX_PREFIX'])
        flags = shlex.split(subprocess.check_output([*config, '--cxxflags'], text=True))
        if os.environ.get('PA_VAULT_WX_PREFIX'):
            flags.append('-I' + os.environ['PA_VAULT_WX_PREFIX'] + '/include')
        libs = shlex.split(subprocess.check_output([*config, '--libs'], text=True))
        cli = Path(os.environ.get('PA_VAULT_BIN', ROOT / 'build/pa-vault')).resolve()
        self.assertTrue(cli.exists(), 'build the real CLI first')
        parsing = source[source.index('static wxString evidenceIdFromCaptureOutput('):source.index('struct EvidenceAnalysisChoice')]
        helper = source[source.index('struct EvidenceHierarchyChoice'):source.index('static TScaleImageType evidenceScaleType')]
        with tempfile.TemporaryDirectory(prefix='native-destination-', dir=os.environ.get('TMPDIR')) as folder:
            root = Path(folder)
            cpp = root / 'destination.cpp'
            cpp.write_text(r'''
#include <wx/wx.h>
#include <wx/choicdlg.h>
#include <wx/textdlg.h>
#include <wx/process.h>
#include <wx/sstream.h>
#include <boost/property_tree/json_parser.hpp>
#include <sstream>
#include <vector>
#include <cassert>
#include <iostream>
#include <fstream>
''' + parsing + helper + r'''
struct App : wxApp { bool OnInit() override { return true; } };
wxIMPLEMENT_APP_NO_MAIN(App);
struct Response { int choice; const char *text; };
std::vector<Response> script; size_t next=0;
struct Driver : wxTimer {
  void Notify() override {
    for(auto node=wxTopLevelWindows.GetFirst();node;node=node->GetNext()) {
      auto *window=node->GetData();
      auto *dialog=wxDynamicCast(window,wxDialog);
      if(!dialog || !dialog->IsModal()) continue;
      assert(next<script.size()); auto response=script[next++];
      if(response.choice==-2) { dialog->EndModal(wxID_CANCEL); return; }
      if(auto *choice=wxDynamicCast(dialog,wxSingleChoiceDialog)) {
        // Real wx controls must always have a valid initial selection.
        assert(choice->GetSelection()>=0);
        choice->SetSelection(response.choice);
      } else if(auto *text=wxDynamicCast(dialog,wxTextEntryDialog)) {
        assert(response.text); text->SetValue(wxString::FromUTF8(response.text));
      } else assert(false);
      dialog->EndModal(wxID_OK); return;
    }
  }
};
int main(int argc,char **argv) {
  wxEntryStart(argc,argv); assert(wxTheApp->CallOnInit());
  wxString vault=wxString::FromUTF8(argv[1]),analysis=wxString::FromUTF8(argv[2]);
  std::string mode=argv[3];
  if(mode=="existing") script={{1,nullptr},{0,nullptr}};
  if(mode=="fresh") script={{0,nullptr},{0,"Unsorted"},{0,nullptr},{0,"Ungrouped"}};
  if(mode=="new") script={{2,nullptr},{0,"New hint λ ; $(touch BAD)"},{0,nullptr},{0,"New effect"}};
  if(mode=="new-group") script={{0,nullptr},{1,nullptr},{0,"Effect in existing hint"}};
  if(mode=="cancel-group-title") script={{0,nullptr},{1,nullptr},{-2,nullptr}};
  if(mode=="blank-title") script={{2,nullptr},{0,"   "}};
  if(mode=="cancel-hint") script={{-2,nullptr}};
  if(mode=="cancel-group") script={{2,nullptr},{0,"Not created"},{-2,nullptr}};
  if(mode=="cancel-title") script={{2,nullptr},{-2,nullptr}};
  Driver driver; driver.Start(15);
  int queries=0;
  auto query=[&](const std::vector<wxString> &tail,wxString &output) {
    ++queries;
    if(tail.size()>1 && tail[0]==wxT("group") && tail[1]==wxT("create")) {
      assert(std::find(tail.begin(),tail.end(),wxT("--hint-id"))!=tail.end());
      assert(std::find(tail.begin(),tail.end(),wxT("--hint"))==tail.end());
    }
    std::vector<wxString> command{wxString::FromUTF8(argv[4]),wxT("--vault"),vault};
    command.insert(command.end(),tail.begin(),tail.end());
    std::vector<const wxChar*> args; for(auto &arg:command)args.push_back(arg.c_str()); args.push_back(nullptr);
    wxProcess process; process.Redirect();
    long status=wxExecute(args.data(),wxEXEC_SYNC|wxEXEC_NOEVENTS,&process);
    wxStringOutputStream result; process.GetInputStream()->Read(result); output=result.GetString();
    if(mode=="foreign") output=wxT("[{\"id\":\"foreign\",\"title\":\"Foreign\",\"analysis_id\":\"other\"}]");
    return status==0;
  };
  wxString hint,group;
  bool selected=selectEvidenceHierarchy(nullptr,analysis,query,hint,group);
  driver.Stop(); assert(next==script.size());
  std::cout << (selected ? "ok" : "cancel") << "|" << hint << "|" << group << "\n";
  wxTheApp->OnExit(); wxEntryCleanup();
}
''')
            binary = root / 'destination'
            built = subprocess.run(['g++', '-std=c++17', *flags, str(cpp), '-o', str(binary), *libs], capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            home = root / 'home'; home.mkdir()
            read_fd, write_fd = os.pipe()
            display = subprocess.Popen([xvfb, '-displayfd', str(write_fd), '-screen', '0', '1024x768x24', '-nolisten', 'tcp'], pass_fds=(write_fd,), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            os.close(write_fd)
            try:
                with os.fdopen(read_fd) as channel:
                    number = channel.readline().strip()
                self.assertTrue(number)
                env = {**os.environ, 'HOME': str(home), 'DISPLAY': ':' + number, 'GDK_BACKEND': 'x11'}
                env.pop('WAYLAND_DISPLAY', None)
                vault = root / 'vault'
                def command(*args):
                    result = subprocess.run([str(cli), '--vault', str(vault), *args], capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return json.loads(result.stdout)
                analysis = command('analysis', 'current')['id']
                def run(mode):
                    result = subprocess.run([str(binary), str(vault), analysis, mode, str(cli)], env=env, capture_output=True, text=True, timeout=20)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return result.stdout.strip().split('|')
                self.assertEqual(run('cancel-hint'), ['cancel', '', ''])
                self.assertEqual(command('list', '--type', 'hint'), [])
                selected = run('fresh')
                self.assertEqual(selected[0], 'ok')
                h = command('list', '--type', 'hint')[0]
                g = command('list', '--type', 'group')[0]
                self.assertEqual((h['title'], g['title']), ('Unsorted', 'Ungrouped'))
                self.assertEqual(selected[1:], [h['id'], g['id']])
                h2 = command('hint', 'create', '--title', 'Unsorted')
                g2 = command('group', 'create', '--title', 'Second effect', '--hint', h2['id'])
                hints = command('list', '--type', 'hint')
                # Existing choices preserve CLI order and use IDs, even with duplicate titles.
                expected_hint = hints[1]['id']
                expected_group = next(x['id'] for x in command('list', '--type', 'group') if x['hint_id'] == expected_hint)
                self.assertEqual(run('existing'), ['ok', expected_hint, expected_group])
                for mode in ('cancel-group', 'cancel-title', 'cancel-group-title', 'blank-title', 'foreign'):
                    before = command('export')
                    self.assertEqual(run(mode), ['cancel', '', ''])
                    self.assertEqual(command('export'), before)
                selected = run('new-group')
                self.assertEqual(selected[:2], ['ok', hints[0]['id']])
                self.assertEqual(command('show', selected[2], '--type', 'group')['title'], 'Effect in existing hint')
                selected = run('new')
                self.assertEqual(selected[0], 'ok')
                new_hint = command('show', selected[1], '--type', 'hint')
                new_group = command('show', selected[2], '--type', 'group')
                self.assertEqual(new_hint['title'], 'New hint λ ; $(touch BAD)')
                self.assertEqual(new_group['hint_id'], new_hint['id'])
                self.assertEqual(new_group['analysis_id'], analysis)
                self.assertEqual(command('analysis', 'current')['id'], analysis)
                self.assertFalse((root / 'BAD').exists())
            finally:
                display.terminate(); display.communicate(timeout=10)


if __name__ == '__main__':
    unittest.main()
