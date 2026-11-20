"""Append integration contracts; real wx destination test uses private Xvfb.
Run with the SDK variables documented in EVIDENCE_APPEND.md.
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
GUI = ROOT / 'wxparaver-4.12.0/src/wxparaver'


class NativeAppend(unittest.TestCase):
    def test_append_menu_and_preflight_share_capture_without_title_or_parent_creation(self):
        source = (GUI / 'src/popupmenu.cpp').read_text()
        self.assertIn('Add views to existing evidence...', source)
        self.assertIn('ID_MENU_APPEND_EVIDENCE', (GUI / 'include/popupmenu.h').read_text())
        body = source[source.index('void gPopUpMenu::OnPopUpSaveEvidence('):source.index('void gPopUpMenu::OnPopUpRunApp(')]
        self.assertIn('event.GetId() == ID_MENU_APPEND_EVIDENCE', body)
        self.assertIn('if( !append )', body[:body.index('wxString vault;')])
        self.assertLess(body.index('selectExistingEvidence('), body.index('std::vector< int > interpretations'))
        self.assertLess(body.index('selectExistingEvidence('), body.index('CreateTempFileName'))
        self.assertIn('!append && !selectEvidenceHierarchy(', body)
        self.assertLess(body.index('wxString evidence;'), body.index('selectExistingEvidence('))
        self.assertIn('wxT( "--hint-id" ), hint, wxT( "--group-id" ), group', body)

    def test_native_append_import_loop_uses_existing_id_on_every_view_and_rejects_stale_scope(self):
        from test_paraver_integration import function
        source = (GUI / 'src/popupmenu.cpp').read_text()
        body = function(source, 'void gPopUpMenu::OnPopUpSaveEvidence(')
        loop = function(body, 'for( auto command : commands )')
        parser = function(source, 'static wxString evidenceIdFromCaptureOutput(')
        wx_config = os.environ.get('PA_VAULT_WX_CONFIG') or shutil.which('wx-config')
        if not wx_config:
            self.skipTest('wxWidgets SDK required')
        config = [wx_config]
        if os.environ.get('PA_VAULT_WX_PREFIX'):
            config.append('--prefix=' + os.environ['PA_VAULT_WX_PREFIX'])
        flags = shlex.split(subprocess.check_output([*config, '--cxxflags'], text=True))
        libs = shlex.split(subprocess.check_output([*config, '--libs', 'base'], text=True))
        cli = Path(os.environ.get('PA_VAULT_BIN', ROOT / 'build/pa-vault')).resolve()
        with tempfile.TemporaryDirectory(prefix='append-import-', dir=os.environ.get('TMPDIR')) as folder:
            root = Path(folder)
            cpp = root / 'import.cpp'
            cpp.write_text('#include <wx/init.h>\n#include <wx/process.h>\n#include <wx/sstream.h>\n#include <vector>\n'
                '#define _(s) wxString::FromUTF8(s)\nstatic wxString evidenceIdFromCaptureOutput(const wxString &json)' + parser + '\n'
                'void capture(int argc,char **raw,bool &failed){\n'
                'wxString evidence=wxString::FromUTF8(raw[1]);\n'
                'auto fail=[&](const wxString &reason){failed=true;};\n'
                'std::vector<wxString> command;for(int i=2;i<argc;++i)command.push_back(wxString::FromUTF8(raw[i]));\n'
                'std::vector<std::vector<wxString>> commands{command,command};\n'
                'for(auto command:commands)' + loop + '\n}\n'
                'int main(int argc,char **argv){wxInitializer init;if(!init)return 99;bool failed=false;capture(argc,argv,failed);return failed ? 7 : 0;}\n')
            binary = root / 'import'
            built = subprocess.run(['g++', '-std=c++17', *flags, str(cpp), '-o', str(binary), *libs], capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            vault = root / 'vault'
            def command(*args):
                r = subprocess.run([str(cli), '--vault', str(vault), *map(str,args)], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stderr)
                return json.loads(r.stdout)
            a = command('analysis', 'current')['id']
            h = command('hint', 'create', '--title', 'Original hint')
            g = command('group', 'create', '--hint-id', h['id'], '--title', 'Original group')
            e = command('create', '--title', 'Keep title', '--notes', 'Keep notes', '--tags', 'keep', '--group', g['id'], '--hint', h['id'])
            trace = root / 'trace.prv'; trace.write_text('test trace')
            cfg = root / 'view.cfg'; cfg.write_text('test cfg bytes')
            args = [str(cli), '--vault', str(vault), 'capture', '--analysis', a, '--title', 'Ignored append title', '--trace', str(trace), '--cfg', str(cfg), '--hint-id', h['id'], '--group-id', g['id']]
            def run(expected, evidence=None, tail=None):
                r = subprocess.run([str(binary), evidence or e['id'], *(tail or args)], capture_output=True, text=True, timeout=20)
                self.assertEqual(r.returncode, expected, r.stderr)
            run(0)
            current = command('show', e['id'])
            self.assertEqual(len(current['views']), 2)
            for key in ('id','analysis_id','group_id','title','notes','tags','created_at'):
                self.assertEqual(current[key], e[key])
            other = command('group', 'create', '--hint-id', h['id'], '--title', 'Moved group')
            command('move', e['id'], '--group', other['id'])
            def snapshot():
                return (command('export', '--analysis', a), (vault / 'vault.sqlite3').read_bytes(),
                        {str(p.relative_to(vault)):p.read_bytes() for p in (vault / 'objects').rglob('*') if p.is_file()})
            before = snapshot()
            cfg.write_text('MUST NOT import rejected bytes')
            run(7) # moved after selection: stale strict placement
            self.assertEqual(snapshot(), before)
            command('delete', e['id'])
            before = snapshot()
            run(7) # deleted evidence
            self.assertEqual(snapshot(), before)
            command('delete', g['id'], '--type', 'group')
            before = snapshot()
            run(7) # deleted group must not be recreated from its ID
            self.assertEqual(snapshot(), before)
            b = command('analysis', 'create', '--title', 'Foreign analysis')
            foreign = command('create', '--title', 'Foreign evidence')
            before = snapshot()
            run(7, foreign['id'])
            self.assertEqual(snapshot(), before)
            self.assertEqual(command('analysis', 'current')['id'], b['id'])

    def test_real_wx_existing_evidence_selection_and_cancel(self):
        source = (GUI / 'src/popupmenu.cpp').read_text()
        self.assertIn('static bool selectExistingEvidence(', source, 'append requires an existing-evidence destination selector')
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
        helpers = source[source.index('static wxString evidenceIdFromCaptureOutput('):source.index('static TScaleImageType evidenceScaleType')]
        with tempfile.TemporaryDirectory(prefix='native-append-', dir=os.environ.get('TMPDIR')) as folder:
            root = Path(folder)
            cpp = root / 'append.cpp'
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
#include <fstream>
#include <iostream>
''' + helpers + r'''
struct App : wxApp {bool OnInit() override{return true;}};
wxIMPLEMENT_APP_NO_MAIN(App);
std::string mode; int dialogs=0;
struct Driver : wxTimer {
 void Notify() override {
  for(auto node=wxTopLevelWindows.GetFirst();node;node=node->GetNext()) {
   auto *dialog=wxDynamicCast(node->GetData(),wxSingleChoiceDialog);
   if(!dialog || !dialog->IsModal())continue;
   ++dialogs; assert(dialog->GetSelection()>=0);
   std::ofstream labels(std::getenv("LABEL_LOG"));
   wxListBox *list=nullptr;
   for(auto *child:dialog->GetChildren())if(auto *box=wxDynamicCast(child,wxListBox))list=box;
   assert(list); for(unsigned i=0;i<list->GetCount();++i)labels<<list->GetString(i)<<"\n";
   dialog->SetSelection(mode=="placeholder" ? 0 : 2);
   dialog->EndModal(mode=="cancel" ? wxID_CANCEL : wxID_OK); return;
  }
 }
};
int main(int argc,char **argv) {
 wxEntryStart(argc,argv);assert(wxTheApp->CallOnInit());
 wxString analysis=wxString::FromUTF8(argv[2]);mode=argv[3];
 auto query=[&](const std::vector<wxString> &tail,wxString &output) {
  assert(tail[0]==wxT("list")); // append selection must not create anything
  std::vector<wxString> command{wxString::FromUTF8(argv[4]),wxT("--vault"),wxString::FromUTF8(argv[1])};
  command.insert(command.end(),tail.begin(),tail.end());std::vector<const wxChar*> args;
  for(auto &arg:command)args.push_back(arg.c_str());args.push_back(nullptr);
  wxProcess p;p.Redirect();long status=wxExecute(args.data(),wxEXEC_SYNC|wxEXEC_NOEVENTS,&p);
  wxStringOutputStream s;p.GetInputStream()->Read(s);output=s.GetString();
  if(mode=="foreign" && tail[2]==wxT("evidence"))output=wxT("[{\"id\":\"ev-foreign\",\"title\":\"same\",\"analysis_id\":\"other\",\"group_id\":\"g\"}]");
  if(mode=="broken" && tail[2]==wxT("evidence"))output=wxT("[{\"id\":\"ev-broken\",\"title\":\"same\",\"analysis_id\":\"")+analysis+wxT("\",\"group_id\":\"missing\"}]");
  return status==0;
 };
 Driver driver;driver.Start(15);wxString evidence,title,hint,group,error;
 bool selected=selectExistingEvidence(nullptr,analysis,query,evidence,title,hint,group,&error);
 driver.Stop();std::cout<<(selected ? "ok" : "cancel")<<"|"<<evidence<<"|"<<title<<"|"<<hint<<"|"<<group<<"|"<<dialogs<<"|"<<(!error.IsEmpty())<<"\n";
 wxTheApp->OnExit();wxEntryCleanup();
}
''')
            binary = root / 'append'
            built = subprocess.run(['g++', '-std=c++17', *flags, str(cpp), '-o', str(binary), *libs], capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            home = root / 'home'; home.mkdir()
            rd, wr = os.pipe()
            display = subprocess.Popen([xvfb, '-displayfd', str(wr), '-screen', '0', '1024x768x24', '-nolisten', 'tcp'], pass_fds=(wr,), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            os.close(wr)
            try:
                with os.fdopen(rd) as channel:
                    number = channel.readline().strip()
                self.assertTrue(number)
                env = {**os.environ, 'HOME': str(home), 'DISPLAY': ':' + number, 'GDK_BACKEND': 'x11', 'LABEL_LOG': str(root / 'labels')}
                env.pop('WAYLAND_DISPLAY', None)
                vault = root / 'vault'
                def command(*args):
                    run = subprocess.run([str(cli), '--vault', str(vault), *args], capture_output=True, text=True)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    return json.loads(run.stdout)
                analysis = command('analysis', 'current')['id']
                def run(mode):
                    result = subprocess.run([str(binary), str(vault), analysis, mode, str(cli)], env=env, capture_output=True, text=True, timeout=20)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return result.stdout.strip().split('|')
                self.assertEqual(run('empty'), ['cancel', '', '', '', '', '0', '1'])
                h = command('hint', 'create', '--title', 'same hint')
                g = command('group', 'create', '--hint-id', h['id'], '--title', 'effect')
                for _ in range(2):
                    command('create', '--title', 'Repeated λ ; $(literal)', '--group', g['id'], '--hint', h['id'])
                records = command('list', '--type', 'evidence')
                before = command('export')
                chosen = records[1]
                self.assertEqual(run('select'), ['ok', chosen['id'], chosen['title'], h['id'], g['id'], '1', '0'])
                labels = (root / 'labels').read_text()
                for record in records:
                    self.assertIn(record['title'] + ' [' + record['id'] + ']', labels)
                self.assertIn(h['title'] + ' [' + h['id'] + ']', labels)
                self.assertIn(g['title'] + ' [' + g['id'] + ']', labels)
                for mode in ('cancel', 'placeholder'):
                    self.assertEqual(run(mode), ['cancel', '', '', '', '', '1', '0'])
                for mode in ('foreign', 'broken'):
                    self.assertEqual(run(mode), ['cancel', '', '', '', '', '0', '1'])
                self.assertEqual(command('export'), before)
            finally:
                display.terminate(); display.communicate(timeout=10)


if __name__ == '__main__':
    unittest.main()
