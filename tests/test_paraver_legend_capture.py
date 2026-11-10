"""Execute the capture legend interchange, with source guards for GUI wiring."""
from pathlib import Path
import json
import os
import subprocess
import tempfile
import re
import shlex
import pytest

ROOT = Path(__file__).resolve().parents[1]
GUI = ROOT / 'wxparaver-4.12.0/src/wxparaver'


def native(code):
    with tempfile.TemporaryDirectory(prefix='legend-test-', dir=os.environ.get('TMPDIR')) as tmp:
        source = Path(tmp) / 'test.cpp'
        binary = Path(tmp) / 'test'
        source.write_text(code)
        build = subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror',
                                '-I' + str(GUI / 'include'), str(source), '-o', str(binary)],
                               capture_output=True, text=True)
        assert build.returncode == 0, build.stderr
        run = subprocess.run([str(binary)], capture_output=True, text=True)
        assert run.returncode == 0, run.stderr
        return run.stdout


def test_native_legend_json_preserves_values_utf8_colors_and_escaping():
    assert (GUI / 'include/evidencelegend.h').exists(), 'capture legend serializer is missing'
    result = json.loads(native(r'''
#include "evidencelegend.h"
#include <iostream>
int main() {
  EvidenceLegend::Legend legend;
  legend.role="semantic"; legend.kind="categorical"; legend.title="IPC \"µ\"\n";
  legend.entries.push_back({"9007199254740993", "MPI\\Send\t\001", "#01abff", {}});
  EvidenceLegend::write(std::cout, {legend});
}
'''))
    assert result == {'version': 1, 'legends': [{'role': 'semantic', 'kind': 'categorical',
        'title': 'IPC "µ"\n', 'entries': [{'value': '9007199254740993',
        'label': 'MPI\\Send\t\x01', 'color': '#01abff'}]}]}


def test_native_gradient_metadata_positions_and_nonfinite_rejection():
    header = (GUI / 'include/evidencelegend.h').read_text()
    assert 'std::string minimum, maximum, scale' in header, 'gradient metadata missing'
    result = json.loads(native(r'''
#include "evidencelegend.h"
#include <iostream>
int main() {
  EvidenceLegend::Legend legend;
  legend.role="control"; legend.kind="gradient"; legend.title="Time";
  legend.minimum=EvidenceLegend::number(1e-25); legend.maximum=EvidenceLegend::number(1e25);
  legend.scale="logarithmic"; legend.diagnostics.push_back("finite samples, not interpolated palette");
  legend.entries.push_back({"1", "one", EvidenceLegend::color(0, 16, 255), 0.0});
  legend.entries.push_back({"2", "two", "#ffffff", 1.0});
  legend.entries.push_back({"nan", "undefined", "#000000", std::numeric_limits<double>::quiet_NaN()});
  EvidenceLegend::write(std::cout, {legend});
}
'''))['legends'][0]
    assert float(result['min']) == 1e-25 and float(result['max']) == 1e25
    assert result['scale'] == 'logarithmic'
    assert result['entries'][0]['color'] == '#0010ff'
    assert [e.get('position') for e in result['entries']] == [0, 1, None]
    assert result['diagnostics'] == ['finite samples, not interpolated palette']


def test_real_scale_generator_exports_authoritative_code_and_gradient_colors():
    source = (GUI / 'src/windowimage.cpp').read_text()
    assert 'ScaleImageGenerator::evidenceLegends(' in source, 'live legend extraction missing'
    makefile = ROOT / 'build-custom/gui/src/Makefile'
    if not makefile.exists() or not os.environ.get('DISPLAY'):
        pytest.skip('optional real wx/kernel probe needs configured GUI build and DISPLAY')
    variables = dict(re.findall(r'^(\w+) = (.*)$', makefile.read_text(), re.M))
    cflags = shlex.split(variables['CPPFLAGS'] + ' ' + variables['WX_CXXFLAGS'] + ' ' + variables['BOOST_CPPFLAGS'])
    libs = shlex.split(variables['LDFLAGS'] + ' ' + variables['LIBS'])
    kernel = ROOT / 'build-custom/install/lib/paraver-kernel'
    with tempfile.TemporaryDirectory(prefix='legend-real-', dir=os.environ.get('TMPDIR')) as tmp:
        cpp, obj, binary = [Path(tmp) / name for name in ('probe.cpp', 'windowimage.o', 'probe')]
        cpp.write_text(r'''
#include "windowimage.h"
#include "histogram.h"
#include "localkernel.h"
#include "labelconstructor.h"
#include "csvsymbolsparser.h"
#include <wx/app.h>
#include <cassert>
#include <iostream>

int main(int argc,char **argv) {
  wxApp::SetInstance(new wxApp());
  if(!wxEntryStart(argc,argv)) return 2;
  std::vector<EvidenceLegend::Legend> result;
  {
    LocalKernel kernel(nullptr);
    kernel.init();
    std::unique_ptr<Trace> trace(Trace::create(&kernel,argv[1],false,nullptr));
    std::unique_ptr<Timeline> owned(Timeline::create(&kernel,trace.get()));
    Timeline &model=*owned;
    auto &colors=model.getSemanticColor();
    model.setMinimumY(0); model.setMaximumY(10);
    TImageFormat format=TImageFormat::PNG;
    wxFont font(8,wxFONTFAMILY_MODERN,wxFONTSTYLE_NORMAL,wxFONTWEIGHT_BOLD);
    const auto orientation=TScaleImageOrientation::TScaleImageOrientationHorizontal;
    const auto background=TBackgroundMode::BACKGROUND_SOLID_LIGHT;
    colors.setColorMode(TColorFunction::CODE_COLOR);
    colors.setColor(1,{12,34,56});
    std::map<TSemanticValue,rgb> observed{{1, colors.calcColor(1,0,10)}};
    ScaleImageGenerator categorical(&model,observed,*wxBLACK,*wxWHITE,font,format,
      TScaleImageType::TScaleImageCodeColor,orientation,background);
    result=categorical.evidenceLegends("semantic","Code µ");
    assert(result.at(0).entries.at(0).color=="#0c2238");
    assert(result.at(0).entries.at(0).label==LabelConstructor::semanticLabel(&model,1,true,2,false));
    // Probe the native CSV exporter too: RGB is present for both modes.
    // Its final multi-value gradient range is currently omitted upstream.
    CSVSymbolsParser symbols;
    symbols.setSemanticColor(1,{12,34,56}); symbols.setSemanticColor(2,{12,34,56});
    symbols.setSemanticColor(3,{78,90,123}); symbols.setSemanticColor(4,{78,90,123});
    symbols.dumpToFile(argv[2],&model,false);
    symbols.dumpToFile(argv[3],&model,true);
    for(auto function : {TGradientFunction::LINEAR,TGradientFunction::LOGARITHMIC,
                        TGradientFunction::STEPS,TGradientFunction::EXPONENTIAL}) {
      colors.setColorMode(TColorFunction::GRADIENT);
      colors.setGradientFunction(function);
      colors.setBeginGradientColor({23,45,67});
      colors.setEndGradientColor({210,190,170});
      ScaleImageGenerator gradient(&model,{},*wxBLACK,*wxWHITE,font,format,
        TScaleImageType::TScaleImageGradientColor,orientation,background);
      auto legends=gradient.evidenceLegends("semantic","Gradient");
      assert(legends.at(0).entries.size()==21);
      for(const auto &entry : legends.at(0).entries) {
        double value=std::stod(entry.value);
        auto color=colors.calcColor(value,0,10);
        assert(entry.color==EvidenceLegend::color(color.red,color.green,color.blue));
        assert(entry.label==LabelConstructor::semanticLabel(&model,value,false,2,false));
      }
      assert(legends.size()==2); // separate special/outlier colors
      result.insert(result.end(),legends.begin(),legends.end());
    }
    model.setMinimumY(3); model.setMaximumY(3);
    ScaleImageGenerator constant(&model,{},*wxBLACK,*wxWHITE,font,format,
      TScaleImageType::TScaleImageGradientColor,orientation,background);
    auto constants=constant.evidenceLegends("semantic","Constant");
    assert(constants.at(0).entries.size()==1 && !constants.at(0).entries.at(0).position);
    result.insert(result.end(),constants.begin(),constants.end());
    model.setMinimumY(-1e308); model.setMaximumY(1e308);
    ScaleImageGenerator overflow(&model,{},*wxBLACK,*wxWHITE,font,format,
      TScaleImageType::TScaleImageGradientColor,orientation,background);
    auto invalid=overflow.evidenceLegends("semantic","Invalid span");
    assert(invalid.at(0).entries.empty());
    assert(invalid.at(1).entries.size()==2); // do not calculate zero with overflowing span
    model.setMinimumY(0); model.setMaximumY(10);
    ScaleImageGenerator control(&model,observed,*wxBLACK,*wxWHITE,font,format,
      TScaleImageType::TScaleImageCodeColor,orientation,background);
    auto controls=control.evidenceLegends("control","Control µ");
    result.insert(result.end(),controls.begin(),controls.end());

    std::unique_ptr<Histogram> histogram(Histogram::create(&kernel));
    histogram->setMinGradient(2); histogram->setMaxGradient(8);
    histogram->getSemanticColor().setGradientFunction(TGradientFunction::LOGARITHMIC);
    histogram->setColorMode(TColorFunction::ALTERNATIVE_GRADIENT);
    ScaleImageGenerator hist(histogram.get(),&model,{},*wxBLACK,*wxWHITE,font,format,
      TScaleImageType::TScaleImageAlternativeGradientColor,orientation,background);
    auto histograms=hist.evidenceLegends("semantic","Histogram statistic");
    for(const auto &entry : histograms.at(0).entries) {
      auto color=histogram->calcGradientColor(std::stod(entry.value));
      assert(entry.color==EvidenceLegend::color(color.red,color.green,color.blue));
    }
    result.insert(result.end(),histograms.begin(),histograms.end());
    EvidenceLegend::write(std::cout,result);
  }
  wxEntryCleanup();
}
''')
        compile_cmd = ['g++', '-std=c++17', '-O0', '-ffunction-sections', '-fdata-sections', *cflags,
                       '-c', str(GUI / 'src/windowimage.cpp'), '-o', str(obj)]
        built = subprocess.run(compile_cmd, capture_output=True, text=True)
        assert built.returncode == 0, built.stderr
        linked = subprocess.run(['g++', '-std=c++17', '-Wl,--gc-sections', *cflags, str(cpp), str(obj),
                                 '-L'+str(kernel), '-lparaver-api', '-lparaver-kernel', *libs,
                                 '-o', str(binary)], capture_output=True, text=True)
        assert linked.returncode == 0, linked.stderr
        trace = Path(tmp) / 'tiny.prv'
        trace.write_text('#Paraver (01/01/2026 at 00:00):1000_ns:0:1:1(1:1)\n'
                         '1:0:1:1:1:0:1000:1\n')
        runtime = os.environ.copy()
        libroot = ROOT / '.deps/paraver/root/usr/lib/x86_64-linux-gnu'
        runtime['LD_LIBRARY_PATH'] = ':'.join(map(str, [kernel, libroot, libroot / 'sdl2-classic'])) + ':' + runtime.get('LD_LIBRARY_PATH', '')
        runtime['HOME'] = tmp  # never read/write the analyst's Paraver profile
        code_csv, gradient_csv = Path(tmp) / 'code.legend.csv', Path(tmp) / 'gradient.legend.csv'
        run = subprocess.run([str(binary), str(trace), str(code_csv), str(gradient_csv)],
                             capture_output=True, text=True, env=runtime)
        assert run.returncode == 0, run.stderr
        code_lines, gradient_lines = code_csv.read_text().splitlines(), gradient_csv.read_text().splitlines()
        assert len(code_lines) == 4 and code_lines[0].endswith(' 12,34,56')
        assert code_lines[-1].endswith(' 78,90,123')
        assert len(gradient_lines) == 1 and gradient_lines[0].startswith('1.000000-2.000000 ')
        assert gradient_lines[0].endswith(' 12,34,56')
        result = json.loads(run.stdout)
        assert result['version'] == 1
        legends = result['legends']
        assert legends[0]['entries'][0]['color'] == '#0c2238'
        assert any(legend['role'] == 'control' for legend in legends)
        assert [legend['scale'] for legend in legends if legend['kind']=='gradient'] == [
            'linear', 'logarithmic', 'steps', 'exponential', 'exponential', 'logarithmic']
        for legend in legends:
            for entry in legend['entries']:
                assert re.fullmatch(r'#[0-9a-f]{6}', entry['color'])
                assert isinstance(entry['value'], str) and isinstance(entry['label'], str)
        # Optional persistent, real exporter output for integration/debugging.
        if os.environ.get('PA_VAULT_LEGEND_PROBE_OUTPUT'):
            output = Path(os.environ['PA_VAULT_LEGEND_PROBE_OUTPUT'])
            output.write_text(run.stdout)
            output.with_suffix('.code.legend.csv').write_text(code_csv.read_text())
            output.with_suffix('.gradient.legend.csv').write_text(gradient_csv.read_text())


def test_capture_exports_legends_before_argv_launch_and_retains_failed_exports():
    from test_paraver_integration import function
    source = (GUI / 'src/popupmenu.cpp').read_text()
    body = function(source, 'void gPopUpMenu::OnPopUpSaveEvidence(')
    assert '"--legend"' in body, 'legend is not handed off to capture CLI'
    assert 'stem + wxT( ".legend.json" )' in body
    assert 'EvidenceLegend::write( legendFile, legends )' in body
    assert 'legendFile.close()' in body and 'legendFile.fail()' in body
    assert body.index('EvidenceLegend::write(') < body.index('commands.push_back(')
    assert body.index('legendFile.fail()') < body.index('for( auto command : commands )')
    assert 'wxExecute( argv.data(),' in body
    assert 'GetSemanticValuesToColor()' in body
    assert 'GetSemanticValuesToColorData()' in body
    assert 'GetSemanticValuesToColorControl()' in body
    assert 'getFirstRowColored()' in body
    assert '"semantic"' in body and '"control"' in body
    helper = function(source, 'static std::vector<EvidenceLegend::Legend> evidenceTimelineLegends(')
    assert 'getSelectedRows(' in helper and 'LabelConstructor' not in helper
    assert 'calcColor( object + 1, 0,' in helper  # native fused-line object colors
    assert 'evidenceLegends( role,' in helper
