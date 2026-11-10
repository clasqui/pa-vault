"""Independent native parser contract tests (no application/CMake dependency)."""
import json
import os
from pathlib import Path
import subprocess
import textwrap

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def parser(tmp_path_factory):
    build = tmp_path_factory.mktemp("cfg-parser")
    harness = build / "main.cpp"
    harness.write_text('''#include "pa_vault/cfg_metadata.hpp"
#include <iostream>
int main(int argc, char** argv) {
  auto expected = argc > 4 ? nlohmann::json::parse(argv[4]) : nlohmann::json::object();
  std::cout << pav::parse_cfg_metadata(argv[1], argv[2], argv[3], expected).dump();
}
''')
    binary = build / "parser"
    result = subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I" + str(ROOT / "include"), "-I" + str(ROOT / "third_party"), str(harness), str(ROOT / "src/cfg_metadata.cpp"), "-lz", "-o", str(binary)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    def run(cfg, trace, kind="timeline", expected=None):
        result = subprocess.run([str(binary), str(cfg), str(trace), kind, json.dumps(expected or {})], capture_output=True, text=True, timeout=5)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)
    return run


def files(tmp_path, cfg, header="#Paraver (01/01/2020 at 00:00):1000_ns:0:1:1(1:0)\n"):
    c, t = tmp_path / "view.cfg", tmp_path / "trace.prv"
    c.write_text(textwrap.dedent(cfg))
    t.write_text(header)
    return c, t


def test_absolute_zoom_and_exact_selection(parser, tmp_path):
    c, t = files(tmp_path, """
        #ParaverCFG
        ConfigFile.NumWindows: 1
        window_name Zoomed calls
        window_type single
        window_id 1
        window_units Microseconds
        window_level thread
        window_open true
        window_begin_time 100.125
        window_stop_time 900.25
    """)
    m = parser(c, t)
    assert m["parser_version"] == 1
    assert m["status"] == "parsed"
    assert m["diagnostics"] == []
    assert m["summary"]["selection"] == "exact"
    assert m["summary"]["name"] == "Zoomed calls"
    assert m["summary"]["kind"] == "timeline"
    r = m["summary"]["time_range"]
    assert (r["status"], r["basis"], r["unit"]) == ("resolved", "absolute", "ns")
    assert (r["start"], r["end"], r["duration"]) == (100.125, 900.25, 800.125)
    assert m["windows"][0]["display_unit"] == "Microseconds"
    assert m["windows"][0]["event_types"] == []
    assert m["histograms"] == []


@pytest.mark.parametrize("suffix,unit,prefix", [("_ns", "ns", ""), ("_ms", "ms", "new format\n"), ("", "us", ""), ("_us", "us", "")])
def test_relative_bounds_use_trace_unit_and_sequential_end_tags(parser, tmp_path, suffix, unit, prefix):
    c, t = files(tmp_path, """
        window_name Relative
        window_type single
        window_id 1
        window_units Seconds
        window_begin_time_relative 0.2
        window_scale_relative 0.4
        window_end_time_relative 0.8
    """, prefix + "#Paraver (date):1000" + suffix + ":0:1:1(1:0)\n")
    r = parser(c, t)["summary"]["time_range"]
    assert (r["status"], r["unit"], r["basis"]) == ("estimated", unit, "relative")
    assert r["trace_time_source"] == "header_declared"
    assert (r["start"], r["end"], r["duration"]) == (200, 800, 600)
    assert (r["relative_start"], r["relative_end"]) == (0.2, 0.8)


def test_obsolete_end_is_not_actual_end(parser, tmp_path):
    c, t = files(tmp_path, "window_name Legacy\nwindow_begin_time 100\nwindow_end_time 300\n")
    r = parser(c, t)["summary"]["time_range"]
    assert r["end"] == 1000  # Paraver default is the trace end, never obsolete 300
    assert r["duration"] == 900


def test_relative_and_absolute_mixed_bounds(parser, tmp_path):
    c, t = files(tmp_path, "window_name Mixed\nwindow_begin_time 10\nwindow_end_time_relative .5\n", "#Paraver (date):1000_ms:0:1:1(1:0)\n")
    r = parser(c, t)["summary"]["time_range"]
    assert (r["start"], r["end"], r["duration"], r["unit"]) == (10, 500, 490, "ms")


def test_event_filters_are_exact_integer_configured_filters(parser, tmp_path):
    c, t = files(tmp_path, '''
        window_name Filtered
        window_selected_functions { 2, { {evt_type, [x,y]}, {evt_value, !=} } }
        window_filter_module evt_type 2 9007199254740993 18446744073709551615
        window_filter_module evt_type_label 2 "quoted \\"call\\" label" "second label"
        window_filter_module evt_value 2 10 20
    ''')
    m = parser(c, t)
    f = m["summary"]["event_type_filter"]
    assert f == {"operator": "[x,y]", "ids": [9007199254740993, 18446744073709551615], "id_texts": ['9007199254740993', '18446744073709551615'], "labels": ['quoted "call" label', "second label"]}
    assert m["summary"]["event_types"] == [{"id": i, "id_text": str(i), "label": l} for i, l in zip(f["ids"], f["labels"])]
    assert m["windows"][0]["event_value_filter"] == {"operator": "!=", "ids": [10, 20], "labels": []}


def test_ids_without_labels_are_not_invented(parser, tmp_path):
    c, t = files(tmp_path, "window_name IDs\nwindow_filter_module evt_type 1 123\n")
    assert parser(c, t)["summary"]["event_types"] == [{"id": 123}]


def test_derived_windows_do_not_claim_an_inapplicable_default_all_filter(parser, tmp_path):
    c, t = files(tmp_path, "window_name Parent\nwindow_id 1\nwindow_filter_module evt_type 1 42\n"
                    "window_name Derived\nwindow_id 2\nwindow_type composed\nwindow_identifiers 1 1\nwindow_open true\n")
    metadata = parser(c, t)
    assert metadata['summary']['event_types'] == [{'id': 42}]
    assert 'event_type_filter' not in metadata['windows'][1]
    assert 'event_value_filter' not in metadata['windows'][1]


@pytest.mark.parametrize("opens,selection,name", [("false true", "exact", "Two"), ("true true", "ambiguous", None), ("false false", "ambiguous", None)])
def test_multiple_timeline_selection_is_not_guessed(parser, tmp_path, opens, selection, name):
    a, b = opens.split()
    c, t = files(tmp_path, f"window_name One\nwindow_open {a}\nwindow_name Two\nwindow_open {b}\n")
    s = parser(c, t)["summary"]
    assert (s["selection"], s["name"]) == (selection, name)
    if name is None:
        assert s["time_range"]["start"] is None
        assert s["event_types"] == []


def test_histogram_depends_on_closed_derived_chain(parser, tmp_path):
    c, t = files(tmp_path, '''
        window_name First
        window_id 1
        window_open false
        window_filter_module evt_type 1 1
        window_name Second
        window_id 2
        window_open false
        window_filter_module evt_type 1 2
        window_name Derived
        window_id 3
        window_type derived
        window_identifiers 1 2
        window_begin_time 10
        window_stop_time 80
        window_name Chain
        window_id 4
        window_type derived
        window_identifiers 3 1
        window_begin_time 20
        window_stop_time 60
        < NEW ANALYZER2D >
        Analyzer2D.Name: Dependency histogram
        Analyzer2D.ControlWindow: 4
        Analyzer2D.DataWindow: 2
        Analyzer3D.ControlWindow: 1
        Analyzer2D.Statistic: Time
        Analyzer2D.AnalysisLimits: Allwindow
    ''')
    m = parser(c, t, "histogram")
    assert len(m["windows"]) == 4
    assert m["windows"][3]["parents"] == [3, 1]
    assert m["windows"][3]["event_types"] == [{"id": 1}, {"id": 2}]
    h = m["histograms"][0]
    assert (h["index"], h["name"], h["control_window_id"], h["data_window_id"], h["extra_control_window_id"], h["statistic"], h["analysis_limits"]) == (0, "Dependency histogram", 4, 2, 1, "Time", "Allwindow")
    assert (h["time_range"]["start"], h["time_range"]["end"], h["time_range"]["basis"]) == (20, 60, "control")
    assert h["event_types"] == [{"id": 1}, {"id": 2}]
    assert m["summary"]["name"] == h["name"]
    assert m["summary"]["selection"] == "exact"
    assert "event_type_filter" not in m["summary"]  # no synthetic union operator


@pytest.mark.parametrize("limits", ["Alltrace", "Region"])
def test_histogram_trace_limits_not_window_zoom(parser, tmp_path, limits):
    c, t = files(tmp_path, f'''window_name Control
window_begin_time 10
window_stop_time 20
< NEW ANALYZER2D >
Analyzer2D.Name: Histogram
Analyzer2D.ControlWindow: 1
Analyzer2D.DataWindow: 1
Analyzer2D.AnalysisLimits: {limits}
''')
    m = parser(c, t, "histogram")
    r = m["summary"]["time_range"]
    assert (r["start"], r["end"], r["duration"], r["basis"]) == (0, 1000, 1000, "alltrace")
    if limits == "Region":
        assert any("Region" in d for d in m["diagnostics"])


def test_multiple_histograms_ambiguous(parser, tmp_path):
    c, t = files(tmp_path, "window_name W\n< NEW ANALYZER2D >\nAnalyzer2D.Name: A\n< NEW ANALYZER2D >\nAnalyzer2D.Name: B\n")
    m = parser(c, t, "histogram")
    assert len(m["histograms"]) == 2
    assert m["summary"]["selection"] == "ambiguous"
    assert m["summary"]["name"] is None


def test_real_cuda_fixture(parser, tmp_path):
    _, t = files(tmp_path, "")
    c = ROOT / "wxparaver-4.12.0/src/paraver-cfgs/CUDA/CUDA_profile.cfg"
    if not c.exists():
        pytest.skip("official Paraver CFG collection not installed")
    m = parser(c, t, "histogram")
    assert m["status"] == "parsed"
    assert m["summary"]["name"] == "CUDA profile"
    assert m["summary"]["time_range"]["duration"] == 1000
    assert m["summary"]["event_types"] == [{"id": 63100000, "label": "CUDA library call"}]


@pytest.mark.parametrize("bounds", ["window_begin_time NaN", "window_stop_time Infinity", "window_begin_time -1", "window_begin_time 900\nwindow_stop_time 10", "window_begin_time_relative 1.1", "window_stop_time 1junk", "window_begin_time 1e999"])
def test_malformed_bounds_do_not_throw_or_invent_duration(parser, tmp_path, bounds):
    c, t = files(tmp_path, "window_name Invalid\n" + bounds + "\n")
    m = parser(c, t)
    assert m["status"] == "partial"
    assert m["diagnostics"]
    assert m["summary"]["time_range"]["status"] == "invalid"
    assert m["summary"]["time_range"]["duration"] is None


@pytest.mark.parametrize("line", ["window_filter_module evt_type -1", "window_filter_module evt_type 2 12", "window_filter_module evt_type 1 12junk", "window_filter_module evt_type 1 1.5", "window_filter_module evt_type 999999999999999999999", "window_filter_module evt_type_label 1 \"unterminated", "window_id xyz", "window_open maybe", "ConfigFile.NumWindows: 2"])
def test_malformed_counts_filters_and_fields_are_diagnosed(parser, tmp_path, line):
    c, t = files(tmp_path, "window_name Recoverable\n" + line + "\n")
    m = parser(c, t)
    assert m["status"] == "partial"
    assert m["diagnostics"]
    assert m["summary"]["name"] == "Recoverable"


@pytest.mark.parametrize("dependency", ["window_identifiers 1 2", "window_identifiers 99 99", "window_identifiers 1", "window_identifiers bad 2"])
def test_invalid_dependencies_do_not_crash(parser, tmp_path, dependency):
    c, t = files(tmp_path, "window_name Cycle\nwindow_type derived\nwindow_id 1\n" + dependency + "\n")
    m = parser(c, t)
    assert m["status"] == "partial"
    assert m["diagnostics"]


@pytest.mark.parametrize("mode", ["missing", "invalid", "changed-size", "changed-mtime", "changed-mtime-ns"])
def test_trace_unavailable_or_changed_prevents_relative_resolution(parser, tmp_path, mode):
    c, t = files(tmp_path, 'window_name Raw\nwindow_begin_time_relative .2\nwindow_end_time_relative .8\nwindow_filter_module evt_type 1 7\n')
    st = t.stat()
    expected = {"size": st.st_size, "mtime": st.st_mtime_ns // 1_000_000_000, "mtime_ns": st.st_mtime_ns}
    if mode == "missing":
        t.unlink()
    elif mode == "invalid":
        t.write_text("not a trace\n")
        expected = {}
    elif mode == "changed-size":
        expected["size"] += 1
    elif mode == "changed-mtime":
        expected["mtime"] -= 1
    else:
        expected["mtime_ns"] -= 1
    m = parser(c, t, expected=expected)
    assert m["status"] == "partial"
    assert m["diagnostics"]
    assert m["summary"]["name"] == "Raw"
    assert m["summary"]["event_types"] == [{"id": 7}]
    r = m["summary"]["time_range"]
    assert (r["status"], r["start"], r["end"], r["duration"]) == ("unresolved", None, None, None)
    assert (r["relative_start"], r["relative_end"]) == (.2, .8)


def test_missing_trace_keeps_absolute_bounds_without_guessing_units(parser, tmp_path):
    c, t = files(tmp_path, "window_name Absolute\nwindow_units Nanoseconds\nwindow_begin_time 10\nwindow_stop_time 20\n")
    t.unlink()
    r = parser(c, t)["summary"]["time_range"]
    assert (r["start"], r["end"]) == (10, 20)
    assert (r["status"], r["unit"], r["duration"]) == ("unresolved", None, None)


def test_gzip_header_and_expected_stat(parser, tmp_path):
    import gzip
    c, t = files(tmp_path, "window_name Compressed\nwindow_begin_time_relative .1\nwindow_scale_relative .9\n")
    gz = t.with_suffix(".prv.gz")
    with gzip.open(gz, "wb") as f:
        f.write(t.read_bytes())
        f.write(b"not parsed trace records\n" * 10000)
    st = gz.stat()
    m = parser(c, gz, expected={"size": st.st_size, "mtime_ns": st.st_mtime_ns})
    assert m["status"] == "parsed"
    assert m["summary"]["time_range"]["duration"] == 800


@pytest.mark.parametrize("target", ["cfg", "trace"])
def test_fifo_is_never_opened(parser, tmp_path, target):
    c, t = files(tmp_path, "window_name Regular\n")
    p = c if target == "cfg" else t
    p.unlink()
    os.mkfifo(p)
    m = parser(c, t)
    assert m["status"] == ("unavailable" if target == "cfg" else "partial")
    assert m["diagnostics"]


def test_missing_empty_and_oversized_cfg(parser, tmp_path):
    c, t = files(tmp_path, "")
    assert parser(c, t)["status"] == "unavailable"
    c.write_bytes(b"x" * (16 * 1024 * 1024 + 1))
    assert parser(c, t)["status"] == "unavailable"
    c.unlink()
    assert parser(c, t)["status"] == "unavailable"


@pytest.mark.parametrize("header", ["x" * 65537, "new format\n" + "x" * 65530, "#Paraver (date):NaN_ns:0:1\n", "#Paraver (date):-100_ns:0:1\n"])
def test_bounded_invalid_trace_header(parser, tmp_path, header):
    c, t = files(tmp_path, "window_name Header\nwindow_scale_relative 1\n", header)
    m = parser(c, t)
    assert m["status"] == "partial"
    assert m["diagnostics"]
    assert m["summary"]["time_range"]["end"] is None


@pytest.mark.parametrize("functions", ["{ -1, { {evt_type, =} } }", "{ 2, { {evt_type, =} } }", "{ 1, { {evt_type, =} }", "{ 999999999999999999999, { } }"])
def test_selected_function_counts_are_validated(parser, tmp_path, functions):
    c, t = files(tmp_path, "window_name Count\nwindow_selected_functions " + functions + "\n")
    m = parser(c, t)
    assert m["status"] == "partial"
    assert m["diagnostics"]


def test_real_composed_window_is_derived_not_single(parser, tmp_path):
    c, t = files(tmp_path, '''
        window_name Parent
        window_id 1
        window_open false
        window_filter_module evt_type 1 7
        window_name Other
        window_id 2
        window_open false
        window_filter_module evt_type 1 8
        window_name Composition
        window_type composed
        window_id 3
        window_identifiers 1 2
        window_open true
    ''')
    m = parser(c, t)
    assert m["status"] == "parsed"
    assert m["windows"][2]["type"] == "derived"
    assert m["summary"]["name"] == "Composition"
    assert m["summary"]["event_types"] == [{"id": 7}, {"id": 8}]
    assert "event_type_filter" not in m["summary"]


def test_trace_fingerprint_accepts_existing_seconds_plus_nanosecond_component(parser, tmp_path):
    c, t = files(tmp_path, "window_name Fingerprint\nwindow_begin_time_relative .1\nwindow_scale_relative .9\n")
    st = t.stat()
    expected = {"size": st.st_size, "mtime": st.st_mtime_ns // 1_000_000_000, "mtime_ns": st.st_mtime_ns % 1_000_000_000}
    m = parser(c, t, expected=expected)
    assert m["status"] == "parsed"
    assert m["summary"]["time_range"]["status"] == "estimated"
    expected["mtime_ns"] = (expected["mtime_ns"] + 1) % 1_000_000_000
    assert parser(c, t, expected=expected)["summary"]["time_range"]["end"] is None


def test_absolute_bounds_beyond_header_are_not_clamped(parser, tmp_path):
    c, t = files(tmp_path, "window_name Explicit\nwindow_begin_time 1001\nwindow_stop_time 2000\n")
    m = parser(c, t)
    r = m["summary"]["time_range"]
    assert (r["start"], r["end"], r["duration"], r["status"]) == (1001, 2000, 999, "resolved")
    assert any("clamping" in d for d in m["diagnostics"])


def test_header_only_estimates_warn_of_possible_trace_record_extension(parser, tmp_path):
    c, t = files(tmp_path, "window_name Relative\nwindow_scale_relative 1\n")
    with t.open("a") as f:
        f.write("2:0:1:1:1:2000:123:1\n")
    m = parser(c, t)
    r = m["summary"]["time_range"]
    assert (r["status"], r["end"], r["trace_time_source"]) == ("estimated", 1000, "header_declared")
    assert any("later records" in d for d in m["diagnostics"])


def test_large_dependency_event_sets_merge_without_quadratic_scans(parser, tmp_path):
    ids = ' '.join(map(str, range(20_000)))
    c, t = files(tmp_path, f'window_name Parent\nwindow_id 1\nwindow_filter_module evt_type 20000 {ids}\n'
                    'window_name Derived\nwindow_id 2\nwindow_type composed\nwindow_identifiers 1 1\nwindow_open true\n')
    metadata = parser(c, t)  # Native harness has a five-second execution deadline.
    assert metadata['status'] == 'parsed'
    assert len(metadata['summary']['event_types']) == 20_000


def test_dependency_label_expansion_has_a_total_response_budget(parser, tmp_path):
    label = 'x' * 16_384
    text = f'window_name Parent\nwindow_id 1\nwindow_filter_module evt_type 1 42\nwindow_filter_module evt_type_label 1 "{label}"\n'
    text += ''.join(f'window_name Child {i}\nwindow_id {i}\nwindow_type composed\nwindow_identifiers 1 1\n' for i in range(2, 1002))
    c, t = files(tmp_path, text)
    metadata = parser(c, t)
    assert len(json.dumps(metadata)) < 8 * 1024 * 1024
    assert metadata['status'] == 'unavailable'
    assert any('limit' in d.lower() for d in metadata['diagnostics'])


def test_selected_function_nesting_is_bounded_before_leaf_scanning(parser, tmp_path):
    nested = '{ 1, ' + '{' * 128 + 'evt_type, All' + '}' * 128 + ' }'
    c, t = files(tmp_path, f'window_name Nested\nwindow_selected_functions {nested}\n')
    metadata = parser(c, t)
    assert metadata['status'] == 'partial'
    assert any('nesting' in d.lower() for d in metadata['diagnostics'])


def test_direct_metadata_size_is_bounded_even_without_dependency_expansion(parser, tmp_path):
    c, t = files(tmp_path, 'window_name ' + 'n' * (5 * 1024 * 1024) + '\n')
    metadata = parser(c, t)
    assert metadata['status'] == 'unavailable'
    assert any('8 MiB' in d for d in metadata['diagnostics'])
