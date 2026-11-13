"""Source-level regressions for optional wxParaver integration (no GUI needed)."""
from pathlib import Path
import re
import json
import os
import shlex
import shutil
import subprocess

import unittest
import tempfile

ROOT = Path(__file__).resolve().parents[1]
GUI = ROOT / "wxparaver-4.12.0/src/wxparaver"


def function(text, signature):
    start = text.index(signature)
    brace = text.index("{", start)
    depth = 1
    end = brace + 1
    while depth:
        depth += (text[end] == "{") - (text[end] == "}")
        end += 1
    return text[brace:end]


def test_evidence_is_in_run_menu_for_timelines_histograms_and_multiselection():
    source = (GUI / "src/popupmenu.cpp").read_text()
    body = function(source, "void gPopUpMenu::buildPopUpRunApp()")
    assert '"Save evidence' in body
    assert "&gPopUpMenu::OnPopUpSaveEvidence" in body
    # The old external apps are timeline-specific, evidence must not be.
    assert body.index("ID_MENU_SAVE_EVIDENCE") < body.index("if( typeDataPopup")
    assert body.rindex("AppendSubMenu( popUpMenuRun") > body.rindex("\n  }")
    header = (GUI / "include/popupmenu.h").read_text()
    assert re.search(r"#define ID_MENU_SAVE_EVIDENCE\s+30122\b", header)
    assert "void OnPopUpSaveEvidence( wxCommandEvent &event );" in header


def test_capture_exports_real_cfg_and_snapshot_then_imports_synchronously():
    source = (GUI / "src/popupmenu.cpp").read_text()
    assert "void gPopUpMenu::OnPopUpSaveEvidence(" in source
    body = function(source, "void gPopUpMenu::OnPopUpSaveEvidence(")
    for call in ("CFGLoader::saveCFG(", "saveImageTimeline(", "saveImage("):
        assert call in body
    for field in ("timelineScaleRelative", "timelineBeginTimeRelative", "timelineAllTrace",
                  "histoAllTrace", "histoComputeGradient"):
        assert f"options.{field} = false;" in body
    assert "std::ofstream" in body
    assert "cfgFile.close()" in body
    assert "cfgFile.fail()" in body
    assert "wxEXEC_SYNC" in body
    assert "wxEXEC_NOEVENTS" in body  # avoid state changes during grouped import
    assert "wxExecute( argv.data()," in body  # argv overload: never shell parsing
    assert "std::vector< const wxChar * > argv" in body
    for token in ("pa-vault", "--vault", "capture", "--title", "--trace", "--cfg",
                  "--artifact", "--kind", "--hint-id", "--group-id", "--evidence"):
        assert f'"{token}"' in body
    assert "PA_VAULT_HOME" in body
    assert "wxDirDialog" in body
    assert "wxFileName::CreateTempFileName" in body
    assert "wxFileName::Rmdir" in body
    assert body.index("if( status != 0 )") < body.index("wxFileName::Rmdir")
    assert "retained" in body.lower()
    assert "TExternalAppID::CARM" not in body
    assert "getSuitableApps" not in body


def test_histogram_capture_exports_computed_selected_table_with_metadata():
    body = function((GUI / "src/popupmenu.cpp").read_text(), "void gPopUpMenu::OnPopUpSaveEvidence(")
    assert 'Output::createOutput( TOutput::TEXT )' in body
    assert 'setHistogramExactPrecision( true )' in body
    header = (ROOT / "wxparaver-4.12.0/src/paraver-kernel/api/textoutput.h").read_text()
    assert 'bool histogramExactPrecision = false;' in header
    assert 'output->setMultipleFiles( false )' in body
    assert 'output->dumpHistogram( model, numericalFile, true, model->getHideColumns(), true, false, false )' in body
    assert 'wxString::FromUTF8( numericalFile.c_str() )' in body  # exporter may change filename
    assert 'dataFile.GetSize()' in body
    assert 'dataFile.MakeAbsolute()' in body
    assert 'wxFileName( cfgPath ).GetSize()' in body
    for flag in ('--data', '--result', '--label', '--metric', '--unit'):
        assert f'"{flag}"' in body
    assert 'getCurrentStat()' in body
    assert 'getUnitsLabel(' in body
    assert 'model->isDerivedHistogram() ? wxString()' in body
    assert 'tracePath.GetFullName()' in body
    assert body.index('dumpHistogram(') < body.index('for( auto command : commands )')
    assert 'execute(' not in body
    assert 'paramedir' not in body


def test_histogram_interpretations_are_explicit_and_all_chosen_before_staging():
    body = function((GUI / "src/popupmenu.cpp").read_text(), "void gPopUpMenu::OnPopUpSaveEvidence(")
    start = body.index("std::vector< int > interpretations")
    end = body.index("// Resolve destination hint")
    choices = body[start:end]
    for label in ("Table — categorical labels", "Histogram — interval bins", "Single value"):
        assert label in choices
    assert "wxSingleChoiceDialog" in choices
    assert "viewName( views[ index ] )" in choices
    assert "std::holds_alternative< gTimeline * >" in choices
    assert "continue;" in choices  # timelines never prompt
    assert "interpretationDialog.ShowModal() != wxID_OK" in choices
    assert "interpretationDialog.GetSelection() <= 0" in choices
    assert re.search(r"if\( interpretationDialog.ShowModal\(\).*?return;", choices, re.S)
    assert "interpretations[ index ] = interpretationDialog.GetSelection() - 1" in choices
    assert start > body.index("views = chosen;")
    assert end < body.index("CreateTempFileName") < body.index("CFGLoader::saveCFG")
    assert end < body.index("dumpHistogram(") < body.index("for( auto command : commands )")
    arguments = function(body[body.index('std::vector< wxString > command{'):], "if( !timelineView )")
    assert 'wxT( "auto" )' not in arguments
    assert 'wxT( "--presentation" )' in arguments
    assert 'wxT( "scalar" )' in arguments


def test_native_interpretation_preflight_cancels_whole_batch_and_skips_timelines():
    """Execute production preflight control flow with scripted dialog responses.

    Dialog stand-ins avoid a display; this is not an interactive wx GUI test.
    """
    compiler = shutil.which("g++")
    if not compiler:
        raise unittest.SkipTest("C++ compiler not installed")
    body = function((GUI / "src/popupmenu.cpp").read_text(), "void gPopUpMenu::OnPopUpSaveEvidence(")
    preflight = body[body.index("std::vector< int > interpretations"):body.index("// Resolve destination hint")]
    with tempfile.TemporaryDirectory(prefix="pa-vault-choice-", dir=os.environ.get("TMPDIR")) as folder:
        cpp = Path(folder) / "choices.cpp"
        cpp.write_text(r'''
#include <vector>
#include <variant>
#include <string>
#include <cassert>
#define _(s) std::string(s)
constexpr int wxNOT_FOUND=-1, wxID_OK=1;
struct gTimeline {}; struct gHistogram {};
struct wxArrayString { std::vector<std::string> values; void Add(std::string s){values.push_back(s);} };
std::vector<int> answers; std::vector<std::string> prompts; size_t nextAnswer;
struct wxSingleChoiceDialog {
  int answer;
  wxSingleChoiceDialog(void *,std::string message,std::string,wxArrayString choices) {
    assert(choices.values == std::vector<std::string>({"Choose an interpretation (required)", "Table — categorical labels", "Histogram — interval bins", "Single value"}));
    prompts.push_back(message); answer=answers.at(nextAnswer++);
  }
  // wxSingleChoiceDialog requires a valid index, unlike wxListBox.
  void SetSelection(int n){assert(n>=0 && n<4);}
  int ShowModal(){return answer==-2 ? 0 : wxID_OK;}
  int GetSelection(){return answer;}
};
using View=std::variant<gTimeline*,gHistogram*>;
void collect(const std::vector<View> &views,bool &staged,std::vector<int> &chosen) {
  void *parent=nullptr;
  auto viewName=[](const View &){return std::string("Selected view");};
''' + preflight + r'''
  staged=true; chosen=interpretations;
}
int main(){
  gTimeline t; gHistogram h;
  const std::vector<View> views{&t,&h,&h,&t,&h};
  for(auto responses : {std::vector<int>{1,2,3},std::vector<int>{1,-2},std::vector<int>{1,0}}) {
    answers=responses; nextAnswer=0; prompts.clear(); bool staged=false; std::vector<int> chosen;
    collect(views,staged,chosen);
    if(responses.back()==3) {
      assert(staged); assert(chosen==std::vector<int>({-1,0,1,-1,2})); assert(prompts.size()==3);
    } else {assert(!staged); assert(chosen.empty()); assert(prompts.size()==2);}
  }
  answers={};nextAnswer=0;prompts.clear(); bool staged=false;std::vector<int> chosen;
  collect({&t},staged,chosen); assert(staged && prompts.empty() && chosen==std::vector<int>{-1});
}
''')
        binary = Path(folder) / "choices"
        built = subprocess.run([compiler, "-std=c++17", str(cpp), "-o", str(binary)], capture_output=True, text=True)
        assert built.returncode == 0, built.stderr
        run = subprocess.run([str(binary)], capture_output=True, text=True)
        assert run.returncode == 0, run.stderr


def test_native_histogram_raw_precision_round_trips_small_and_large_values():
    compiler = shutil.which("g++")
    if not compiler:
        raise unittest.SkipTest("C++ compiler not installed")
    source = (ROOT / "wxparaver-4.12.0/src/paraver-kernel/api/textoutput.cpp").read_text()
    body = function(source, "void TextOutput::dumpHistogram(")
    precision = body[body.index("outputFile << fixed;"):body.index("numPlanes  =")]
    with tempfile.TemporaryDirectory(prefix="pa-vault-precision-", dir=os.environ.get("TMPDIR")) as folder:
        cpp = Path(folder) / "precision.cpp"
        cpp.write_text('#include <sstream>\n#include <limits>\n#include <iomanip>\n#include <cstdlib>\n'
                       'using namespace std; using TSemanticValue=double;\n'
                       'struct ParaverConfig { static ParaverConfig *getInstance(){static ParaverConfig c;return &c;} '
                       'int getHistogramPrecision(){return 2;} };\n'
                       'int main(){ for(bool histogramExactPrecision : {false,true}) { '
                       'for(bool withPreferencesPrecision : {false,true}) { '
                       'for(double value : {1.2345678901234567, 1.2345678901234567e-100, 1.2345678901234567e100}) { '
                       'ostringstream outputFile;\n' + precision + '\noutputFile << value; '
                       'if(histogramExactPrecision && strtod(outputFile.str().c_str(),nullptr)!=value)return 1; '
                       'if(!histogramExactPrecision && value==1.2345678901234567 && '
                       'outputFile.str()!=(withPreferencesPrecision ? "1.23" : "1.2345678901"))return 2; '
                       '} } } return 0;}\n')
        binary = Path(folder) / "precision"
        built = subprocess.run([compiler, "-std=c++17", str(cpp), "-o", str(binary)], capture_output=True, text=True)
        assert built.returncode == 0, built.stderr
        run = subprocess.run([str(binary)], capture_output=True, text=True)
        assert run.returncode == 0, "raw histogram export must round-trip double precision, including tiny values"


def test_native_histogram_export_reports_open_and_late_write_failures():
    compiler = shutil.which("g++")
    if not compiler:
        raise unittest.SkipTest("C++ compiler not installed")
    body = function((ROOT / "wxparaver-4.12.0/src/paraver-kernel/api/textoutput.cpp").read_text(),
                    "void TextOutput::dumpHistogram(")
    # Exercise the real stream-opening setup and final close. /dev/full accepts
    # open but fails buffered writes, even if a nonempty partial file exists.
    opening = body[body.index('if( strOutputFile.rfind('):body.index('outputFile << fixed;')]
    with tempfile.TemporaryDirectory(prefix="pa-vault-write-", dir=os.environ.get("TMPDIR")) as folder:
        cpp = Path(folder) / "write.cpp"
        cpp.write_text('#include <fstream>\n#include <string>\nusing namespace std;\n'
                       'int main(int argc,char **argv){string strOutputFile=argv[1]; ofstream outputFile; '
                       'bool withPreferencesPrecision=false, histogramExactPrecision=true; '
                       'try {\n' + opening + '\noutputFile << string(100000,\'x\'); outputFile.close(); '
                       '} catch(const std::ios_base::failure &){return 0;} return 1;}\n')
        binary = Path(folder) / "write"
        built = subprocess.run([compiler, "-std=c++17", str(cpp), "-o", str(binary)], capture_output=True, text=True)
        assert built.returncode == 0, built.stderr
        bad = Path(folder) / "missing" / "table.csv"
        run = subprocess.run([str(binary), str(bad)], capture_output=True, text=True)
        assert run.returncode == 0, "histogram exporter must report failed open"
        if Path("/dev/full").exists():
            full = Path(folder) / "full.csv"
            full.symlink_to("/dev/full")
            run = subprocess.run([str(binary), str(full)], capture_output=True, text=True)
            assert run.returncode == 0, "histogram exporter must report late buffered write failure"


def test_capture_offers_visible_sync_group_members_without_changing_them():
    source = (GUI / "src/popupmenu.cpp").read_text()
    body = function(source, "void gPopUpMenu::OnPopUpSaveEvidence(")
    assert "getGroupWindows< Timeline >" in body
    assert "getGroupWindows< Histogram >" in body
    assert "getGTimelineFromWindow" in body
    assert "getGHistogramFromWindow" in body
    assert "wxMultiChoiceDialog" in body
    assert "SetSelections" in body
    assert "GetSelections" in body
    assert "std::find( views.begin(), views.end()," in body
    assert "getShowWindow()" in body
    assert "setSync" not in body
    assert "setWindowBeginTime" not in body
    assert "setWindowEndTime" not in body
    assert body.index("GetSelections") < body.index("CreateTempFileName")


def test_histogram_reopen_preserves_its_computed_interval_not_control_window_interval():
    # Stock CFG represents histogram limits by the control window. It may have
    # moved since the histogram was calculated. Override serialized values only.
    kernel = ROOT / "wxparaver-4.12.0/src/paraver-kernel/api"
    header = (kernel / "cfg.h").read_text()
    assert "timelineTimeRanges" in header
    source = (kernel / "cfg.cpp").read_text()
    for name in ("WindowBeginTime::printLine", "WindowStopTime::printLine"):
        body = function(source, f"void {name}")
        assert "options.timelineTimeRanges.find( *it )" in body
    gui = (GUI / "src/popupmenu.cpp").read_text()
    body = function(gui, "void gPopUpMenu::OnPopUpSaveEvidence(")
    assert "SaveOptions viewOptions = options;" in body
    assert "viewOptions.timelineTimeRanges" in body
    assert "getControlWindow()" in body
    assert "getBeginTime()" in body
    assert "getEndTime()" in body
    assert "CFGLoader::saveCFG( cfgFile, viewOptions," in body


def test_capture_rejects_views_with_pending_recalculation_or_redraw():
    body = function((GUI / "src/popupmenu.cpp").read_text(), "void gPopUpMenu::OnPopUpSaveEvidence(")
    assert "getReady()" in body
    assert "GetReady()" in body
    assert "getRecalc()" in body
    assert "getRedraw()" in body
    assert body.index("getRecalc()") < body.index("CreateTempFileName")
    assert '"Wait for all selected views' in body


def test_native_wx_argv_keeps_hostile_values_literal_and_propagates_exit_status():
    """Run the real wxExecute argv fragment against an argv-recording child.

    Optional: wx-config, or PA_VAULT_WX_CXXFLAGS / PA_VAULT_WX_LIBS. This
    exercises native process launch, not the GUI or the real vault importer.
    """
    wx_config = shutil.which("wx-config")
    if "PA_VAULT_WX_CXXFLAGS" in os.environ:
        cxxflags = shlex.split(os.environ["PA_VAULT_WX_CXXFLAGS"])
        libs = shlex.split(os.environ["PA_VAULT_WX_LIBS"])
    elif wx_config:
        cxxflags = shlex.split(subprocess.check_output([wx_config, "--cxxflags"], text=True))
        libs = shlex.split(subprocess.check_output([wx_config, "--libs", "base"], text=True))
    else:
        raise unittest.SkipTest("wxWidgets development headers/config not installed")
    compiler = shutil.which("g++")
    if not compiler:
        raise unittest.SkipTest("C++ compiler not installed")
    temporary = tempfile.TemporaryDirectory(prefix="pa-vault-native-", dir=os.environ.get("TMPDIR"))
    tmp_path = Path(temporary.name)
    body = function((GUI / "src/popupmenu.cpp").read_text(), "void gPopUpMenu::OnPopUpSaveEvidence(")
    start = body.index("wxProcess process;")
    end = body.index(";", body.index("const long status = wxExecute(", start)) + 1
    launch = body[start:end]
    harness = tmp_path / "argv-launch.cpp"
    harness.write_text(
        '#include <vector>\n#include <wx/init.h>\n#include <wx/utils.h>\n#include <wx/process.h>\n'
        'int main(int argc, char **raw) { wxInitializer init; if (!init) return 99;\n'
        'std::vector<wxString> command;\n'
        'for(int i=1;i<argc;++i) command.emplace_back(wxString::FromUTF8(raw[i]));\n'
        + launch + '\nreturn status < 0 ? 98 : static_cast<int>(status); }\n'
    )
    binary = tmp_path / "argv-launch"
    built = subprocess.run([compiler, "-std=c++17", *cxxflags, str(harness), "-o", str(binary), *libs],
                           capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    child = tmp_path / "pa-vault"
    child.write_text('#!/usr/bin/python3\nimport json,os,sys\n'
                     'open(os.environ["ARGV_LOG"],"w").write(json.dumps(sys.argv[1:]))\n'
                     'sys.exit(int(os.environ.get("CHILD_STATUS","0")))\n')
    child.chmod(0o700)
    log = tmp_path / "argv.json"
    env = {**os.environ, "PATH": str(tmp_path) + os.pathsep + os.environ.get("PATH", ""), "ARGV_LOG": str(log)}
    values = ["--vault", str(tmp_path / "vault space"), "capture", "--title",
              "quotes ' \" ; $(touch SHOULD_NOT_EXIST) `touch BAD`\nUnicode λ",
              "--trace", "-trace ' data.prv", "--cfg", "a;echo.cfg", "--evidence", "ev-test",
              "--data", str(tmp_path / "histogram ' λ.csv"), "--result", "table", "--presentation", "histogram",
              "--label", "Original window [trace ' λ.prv]", "--metric", "# Bytes sent", "--unit", "bytes"]
    for status in (0, 7):
        env["CHILD_STATUS"] = str(status)
        run = subprocess.run([str(binary), "pa-vault", *values], env=env, cwd=tmp_path,
                             capture_output=True, text=True)
        assert run.returncode == status, run.stderr
        assert json.loads(log.read_text()) == values
    assert not (tmp_path / "SHOULD_NOT_EXIST").exists()
    assert not (tmp_path / "BAD").exists()

    # Exercise the exact production import loop, not a reconstruction. The
    # child rejects an invented first ID and requires the actual returned ID
    # on the second call. Nested IDs and escaped notes must not confuse parsing.
    source = (GUI / "src/popupmenu.cpp").read_text()
    parser = function(source, "static wxString evidenceIdFromCaptureOutput(")
    loop = function(body, "for( auto command : commands )")
    command_start = body.index('std::vector< wxString > command{')
    production_command = body[command_start:body.index('    if( !timelineView )', command_start)]
    numerical_arguments = function(body[command_start:], "if( !timelineView )")
    numerical_path = tmp_path / "table ' λ.csv"
    numerical_path.write_text("\tGPU\nGPU 0\t1.2345678901234567\n")
    protocol = tmp_path / "protocol.cpp"
    protocol.write_text(
        '#include <vector>\n#include <wx/init.h>\n#include <wx/utils.h>\n'
        '#include <wx/process.h>\n#include <wx/sstream.h>\n#include <wx/filename.h>\n#include <string>\n'
        '#define _(s) wxString::FromUTF8(s)\n'
        'static wxString evidenceIdFromCaptureOutput(const wxString &json)' + parser + '\n'
        'struct Model {bool isDerivedHistogram(){return false;} std::string getCurrentStat(){return "# Bytes sent";} '
        'std::string getUnitsLabel(const std::string &){return "bytes";} };\n'
        'void capture(wxString &evidence, bool &failed, int choice) {\n'
        'auto fail=[&](const wxString &message){failed=true;};\n'
        'Model model; std::vector<Model*> histograms{&model}; std::vector<int> views{0}; size_t index=0;\n'
        'std::vector<int> interpretations{choice};\n'
        'auto viewName=[](int){return wxString::FromUTF8("Original window λ");};\n'
        'wxFileName tracePath(wxString::FromUTF8("/trace path/trace λ.prv"));\n'
        'wxString dataPath=wxString::FromUTF8(' + json.dumps(str(numerical_path), ensure_ascii=False) + ');\n'
        'wxString vault=wxT("vault path"), analysis=wxT("analysis-chosen"), title=wxT("Evidence");\n'
        'wxString hint=wxT("hint-chosen"), group=wxT("group-chosen"), legendPath=wxT("view.legend.json");\n'
        'wxString cfgPath=wxT("view.cfg"), imagePath=wxT("view.png");\n'
        'std::vector<std::vector<wxString>> commands;\n'
        'for(bool timelineView : {false,true}) {' + production_command + '\n'
        'if(!timelineView)' + numerical_arguments + '\ncommands.push_back(command);}\n'
        'for(auto command : commands)' + loop + '\n}\n'
        'int main(int argc,char **argv){wxInitializer init; if(!init)return 99; wxString id; bool failed=false;\n'
        'capture(id,failed,atoi(argv[1])); return !failed && id==wxT("actual-created-id") ? 0 : 1;}\n'
    )
    protocol_binary = tmp_path / "protocol"
    built = subprocess.run([compiler, "-std=c++17", *cxxflags, str(protocol), "-o", str(protocol_binary), *libs],
                           capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    child.write_text('#!/usr/bin/python3\nimport json,os,sys\nfrom pathlib import Path\n'
                     'p=Path(os.environ["ARGV_LOG"]); calls=json.loads(p.read_text()) if p.exists() else []\n'
                     'a=sys.argv[1:]\n'
                     'assert a[a.index("--analysis")+1]=="analysis-chosen", "every capture pins destination"\n'
                     'assert a[a.index("--hint-id")+1]=="hint-chosen", "every view pins the same hint strictly"\n'
                     'assert a[a.index("--group-id")+1]=="group-chosen", "append cannot move evidence"\n'
                     'assert "--hint" not in a and "--group" not in a, "confirmed IDs must never become titles"\n'
                     'if not calls:\n'
                     ' assert "--evidence" not in a, "first call must create"\n'
                     'else:\n'
                     ' assert a[a.index("--evidence")+1]=="actual-created-id", "append must use returned ID"\n'
                     'calls.append(a); p.write_text(json.dumps(calls))\n'
                     'print(json.dumps({"views":[{"id":"nested-wrong-id"}],"notes":"x"*1048576 + "escaped \\\"id\\\" and braces {}", "id":"actual-created-id"}))\n')
    for choice, result, presentation in ((0, "table", "table"), (1, "table", "histogram"), (2, "scalar", None)):
        log.unlink(missing_ok=True)
        run = subprocess.run([str(protocol_binary), str(choice)], env=env, cwd=tmp_path,
                             capture_output=True, text=True, timeout=15)
        assert run.returncode == 0, run.stderr
        calls = json.loads(log.read_text())
        assert len(calls) == 2
        assert "--evidence" not in calls[0]
        assert calls[1][-2:] == ["--evidence", "actual-created-id"]
        expected = {"--data": str(numerical_path), "--result": result,
                    "--label": "Original window λ [trace λ.prv]",
                    "--metric": "# Bytes sent", "--unit": "bytes"}
        if presentation is not None:
            expected["--presentation"] = presentation
        else:
            assert "--presentation" not in calls[0], "scalar must omit presentation"
        assert "--presentation" not in calls[1], "timeline protocol must remain unchanged"
        for flag, value in expected.items():
            assert calls[0].count(flag) == 1
            assert calls[0][calls[0].index(flag) + 1] == value
            assert flag not in calls[1], "timeline protocol must remain unchanged"
    temporary.cleanup()


def test_capture_destination_is_confirmed_before_any_export_without_changing_active():
    body = function((GUI / "src/popupmenu.cpp").read_text(), "void gPopUpMenu::OnPopUpSaveEvidence(")
    start = body.index("// Resolve the destination analysis")
    end = body.index("// Interpretation is analyst intent")
    preflight = body[start:end]
    assert preflight.index('wxT( "current" )') < preflight.index('wxT( "list" )')
    assert 'wxT( "--type" ), wxT( "analysis" )' in preflight
    assert 'analysisChoicesFromOutput(' in preflight
    assert 'analysisDialog.SetSelection( currentIndex )' in preflight
    assert 'analysisDialog.ShowModal() != wxID_OK' in preflight
    assert 'analysis = analyses[ selection ].id' in preflight
    assert 'wxExecute( args.data(), wxEXEC_SYNC | wxEXEC_NOEVENTS, &preflightProcess )' in preflight
    assert 'wxT( "use" )' not in preflight
    assert end < body.index('CreateTempFileName') < body.index('CFGLoader::saveCFG')
    assert 'wxT( "--analysis" ), analysis' in body


def test_native_analysis_preflight_maps_real_cli_and_cancel_creates_no_exports():
    """Real wx argv/JSON + real CLI; only the modal dialog is scripted."""
    compiler = shutil.which("g++")
    wx_config = shutil.which("wx-config")
    if not compiler:
        raise unittest.SkipTest("C++ compiler not installed")
    if "PA_VAULT_WX_CXXFLAGS" in os.environ:
        cxxflags = shlex.split(os.environ["PA_VAULT_WX_CXXFLAGS"])
        libs = shlex.split(os.environ["PA_VAULT_WX_LIBS"])
    elif wx_config:
        cxxflags = shlex.split(subprocess.check_output([wx_config, "--cxxflags"], text=True))
        libs = shlex.split(subprocess.check_output([wx_config, "--libs", "base"], text=True))
    else:
        raise unittest.SkipTest("wxWidgets development headers/config not installed")
    cli = Path(os.environ.get("PA_VAULT_BIN", ROOT / "build/pa-vault")).resolve()
    assert cli.exists(), "Build pa-vault before running the real analysis protocol test"
    source = (GUI / "src/popupmenu.cpp").read_text()
    helpers = source[source.index("static wxString evidenceIdFromCaptureOutput("):source.index("struct EvidenceHierarchyChoice")]
    body = function(source, "void gPopUpMenu::OnPopUpSaveEvidence(")
    preflight = body[body.index("// Resolve the destination analysis"):body.index("// Interpretation is analyst intent")]
    with tempfile.TemporaryDirectory(prefix="pa-vault-analysis-", dir=os.environ.get("TMPDIR")) as folder:
        root = Path(folder)
        vault = root / "vault ' λ ; $(touch BAD)"
        vault.mkdir()
        cpp = root / "analysis.cpp"
        cpp.write_text(r'''
#include <vector>
#include <sstream>
#include <cassert>
#include <cstdlib>
#include <boost/property_tree/json_parser.hpp>
#include <wx/init.h>
#include <wx/utils.h>
#include <wx/process.h>
#include <wx/sstream.h>
#include <wx/arrstr.h>
#include <wx/filename.h>
#include <iostream>
#include <fstream>
#undef _
#define _(s) wxString::FromUTF8(s)
''' + helpers + r'''
int errors=0, dialogs=0;
void wxMessageBox(const wxString &, const wxString &, int, void *){++errors;}
struct wxSingleChoiceDialog {
  wxArrayString labels; int initial=-1;
  wxSingleChoiceDialog(void *,const wxString &,const wxString &,const wxArrayString &a):labels(a){
    ++dialogs; std::ofstream log(std::getenv("LABEL_LOG"));
    for(const auto &label : labels) log << label.utf8_str() << "\n";
  }
  void SetSelection(int n){assert(n>=0 && n<static_cast<int>(labels.size())); initial=n;}
  int ShowModal(){return std::string(std::getenv("CHOICE"))=="cancel" ? wxID_CANCEL : wxID_OK;}
  int GetSelection(){const std::string choice=std::getenv("CHOICE"); return choice=="current" ? initial : atoi(choice.c_str());}
};
void capture(wxString vault, wxString &chosen){
  void *parent=nullptr;
''' + preflight + r'''
  chosen=analysis;
  // A sentinel represents entry to the production export/staging section.
  wxFileName::Mkdir(vault + wxT("/exports"));
}
int main(int argc,char **argv){
  wxInitializer init; if(!init)return 99; wxString chosen;
  boost::property_tree::ptree tree;
  assert(!readAnalysisJson(wxString('x',8*1024*1024+1),tree,'['));
  assert(!readAnalysisJson(wxT("[{\"id\":\"bad\\q\"}]"),tree,'['));
  capture(wxString::FromUTF8(argv[1]),chosen);
  std::cout << chosen.ToStdString() << "|" << errors << "|" << dialogs << "\n";
}
''')
        binary = root / "analysis"
        built = subprocess.run([compiler, "-std=c++17", *cxxflags, str(cpp), "-o", str(binary), *libs], capture_output=True, text=True)
        assert built.returncode == 0, built.stderr
        wrapper = root / "pa-vault"
        log = root / "queries.json"
        wrapper.write_text('#!/usr/bin/python3\nimport os,sys,json\nfrom pathlib import Path\n'
                           'p=Path(os.environ["QUERY_LOG"]); calls=json.loads(p.read_text()) if p.exists() else []\n'
                           'calls.append(sys.argv[1:]); p.write_text(json.dumps(calls))\n'
                           'kind="CURRENT" if sys.argv[-2:]==["analysis","current"] else "LIST"\n'
                           'if "OVERRIDE_"+kind in os.environ:\n'
                           ' print(os.environ["OVERRIDE_"+kind]); sys.exit(int(os.environ.get("QUERY_STATUS","0")))\n'
                           'os.execv(os.environ["REAL_CLI"],[os.environ["REAL_CLI"],*sys.argv[1:]])\n')
        wrapper.chmod(0o700)
        env = {**os.environ, "REAL_CLI": str(cli), "QUERY_LOG": str(log), "LABEL_LOG": str(root / "labels.txt"),
               "PATH": str(root) + os.pathsep + os.environ.get("PATH", "")}

        def command(*args):
            run = subprocess.run([str(cli), "--vault", str(vault), *args], capture_output=True, text=True)
            assert run.returncode == 0, run.stderr
            return json.loads(run.stdout)

        def preflight_run(choice, overrides=None):
            log.unlink(missing_ok=True)
            run = subprocess.run([str(binary), str(vault)], env={**env, "CHOICE": choice, **(overrides or {})}, capture_output=True, text=True, timeout=15)
            assert run.returncode == 0, run.stderr
            calls = json.loads(log.read_text())
            assert calls[0] == ["--vault", str(vault), "analysis", "current"]
            if len(calls) > 1:
                assert calls[1] == ["--vault", str(vault), "list", "--type", "analysis"]
            assert len(calls) <= 2
            return run.stdout.strip()

        # Fresh vault: current lazily creates default, list must see it; even
        # this valid preselection requires explicit confirmation before exports.
        assert preflight_run("cancel") == "|0|1"
        assert not (vault / "exports").exists()
        default = command("analysis", "current")
        assert preflight_run("current") == default["id"] + "|0|1"
        (vault / "exports").rmdir()
        other = command("analysis", "create", "--title", 'Solver "quoted" λ', "--code-name", "code ' λ", "--notes", 'nested {"id":"wrong"}')
        choices = command("list", "--type", "analysis")
        index = next(i for i, item in enumerate(choices) if item["id"] == default["id"])
        assert preflight_run(str(index)) == default["id"] + "|0|1"
        assert (root / "labels.txt").read_text().splitlines() == [
            item["title"] + (" — " + item["code_name"] if item["code_name"] else "") + " [" + item["id"] + "]"
            for item in choices
        ]
        assert command("analysis", "current")["id"] == other["id"], "capture choice must not activate globally"
        (vault / "exports").rmdir()
        assert preflight_run("-1") == "|0|1"
        assert not (vault / "exports").exists()
        valid_current = json.dumps(other)
        valid_list = json.dumps(choices)
        for overrides in (
            {"OVERRIDE_LIST": "not JSON"},
            {"OVERRIDE_LIST": "[]"},
            {"OVERRIDE_LIST": valid_list + " trailing"},
            {"OVERRIDE_LIST": "[" * 34 + "]" * 34},
            {"OVERRIDE_LIST": json.dumps([other, other])},
            {"OVERRIDE_CURRENT": '{"id":"' + other["id"] + '","id":"wrong"}'},
            {"OVERRIDE_CURRENT": valid_current, "QUERY_STATUS": "7"},
        ):
            result = preflight_run("current", overrides)
            assert result == "|1|0", (overrides, result)
            assert not (vault / "exports").exists()
        assert not (root / "BAD").exists()


def test_capture_pins_hint_and_group_before_export_for_every_view():
    body = function((GUI / "src/popupmenu.cpp").read_text(), "void gPopUpMenu::OnPopUpSaveEvidence(")
    assert 'selectEvidenceHierarchy( parent, analysis,' in body
    assert body.index('selectEvidenceHierarchy(') < body.index('CreateTempFileName')
    assert 'wxT( "--hint-id" ), hint, wxT( "--group-id" ), group' in body
    assert 'wxT( "--hint" )' not in body
    assert 'wxT( "--group" )' not in body
    helper = (GUI / "src/popupmenu.cpp").read_text()
    helper = helper[helper.index('static bool selectEvidenceHierarchy('):helper.index('static TScaleImageType evidenceScaleType')]
    assert 'wxT( "--hint-id" ), parentHint' in helper
    assert 'wxT( "--hint" ), viewName' not in body
    assert 'views.size() > 1 ? title' not in body


def test_first_import_reads_created_id_then_appends_subsequent_views():
    source = (GUI / "src/popupmenu.cpp").read_text()
    body = function(source, "void gPopUpMenu::OnPopUpSaveEvidence(")
    assert "wxString evidence;" in body
    assert "if( !evidence.IsEmpty() )" in body
    assert "process.Redirect()" in body
    assert "&process" in body
    assert "evidenceIdFromCaptureOutput" in body
    assert "process.GetInputStream()" in body
    assert body.index("evidenceIdFromCaptureOutput") < body.index("wxFileName::Rmdir")


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(unittest.FunctionTestCase(value) for name, value in globals().items()
                              if name.startswith("test_") and callable(value))


if __name__ == "__main__":
    unittest.main()
