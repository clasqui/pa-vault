#include "pedri/cfg_metadata.hpp"

#include <algorithm>
#include <charconv>
#include <cmath>
#include <fcntl.h>
#include <functional>
#include <iomanip>
#include <limits>
#include <locale>
#include <map>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>
#include <zlib.h>

namespace pedri {
namespace {
using json = nlohmann::json;
constexpr size_t cfg_limit = 16 * 1024 * 1024;
constexpr size_t header_limit = 64 * 1024;
constexpr size_t count_limit = 65536;
constexpr size_t dependency_expansion_limit = 4 * 1024 * 1024;
constexpr size_t response_limit = 8 * 1024 * 1024;

std::string trim(const std::string& s) {
    auto a = s.find_first_not_of(" \t\r\n");
    return a == std::string::npos ? "" : s.substr(a, s.find_last_not_of(" \t\r\n") - a + 1);
}
json empty_range() {
    return {{"status", "unresolved"}, {"start", nullptr}, {"end", nullptr},
            {"duration", nullptr}, {"unit", nullptr}, {"basis", "unknown"}};
}
json empty_filter() {
    return {{"operator", "All"}, {"ids", json::array()}, {"labels", json::array()}};
}
uint64_t unsigned_integer(const std::string& s) {
    uint64_t n = 0;
    auto r = std::from_chars(s.data(), s.data() + s.size(), n);
    if (s.empty() || r.ec != std::errc() || r.ptr != s.data() + s.size())
        throw std::runtime_error("invalid unsigned integer");
    return n;
}
int64_t identifier(const std::string& s) {
    auto n = unsigned_integer(s);
    if (n == 0 || n > static_cast<uint64_t>(std::numeric_limits<int64_t>::max()))
        throw std::runtime_error("invalid window identifier");
    return static_cast<int64_t>(n);
}
long double number(const std::string& s) {
    // Locale independent, full-token, finite decimal numbers only.
    if (s.empty() || s.find_first_not_of("0123456789.+-eE") != std::string::npos)
        throw std::runtime_error("invalid finite decimal");
    std::istringstream in(s);
    in.imbue(std::locale::classic());
    long double n;
    if (!(in >> n) || !in.eof() || !std::isfinite(n) ||
        std::fabs(n) > std::numeric_limits<double>::max())
        throw std::runtime_error("invalid finite decimal");
    return n;
}
std::string decimal(long double n) {
    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(std::numeric_limits<long double>::max_digits10) << n;
    return out.str();
}
struct File {
    int fd = -1;
    struct stat info {};
    explicit File(const std::filesystem::path& path) {
        // O_NONBLOCK closes the stat/open FIFO race; fstat validates the opened inode.
        fd = ::open(path.c_str(), O_RDONLY | O_NONBLOCK | O_CLOEXEC);
        if (fd < 0 || ::fstat(fd, &info) != 0 || !S_ISREG(info.st_mode)) {
            if (fd >= 0) ::close(fd);
            fd = -1;
            throw std::runtime_error("not an accessible regular file");
        }
    }
    File(const File&) = delete;
    File& operator=(const File&) = delete;
    ~File() { if (fd >= 0) ::close(fd); }
};
json epoch_mtime_ns(const struct stat& s) {
    constexpr uint64_t billion = 1000000000;
    auto nanos = static_cast<uint64_t>(s.st_mtim.tv_nsec);
    if (s.st_mtim.tv_sec >= 0) {
        auto seconds = static_cast<uint64_t>(s.st_mtim.tv_sec);
        if (seconds > (std::numeric_limits<uint64_t>::max() - nanos) / billion)
            throw std::runtime_error("trace epoch timestamp exceeds fingerprint range");
        return seconds * billion + nanos;
    }
    auto seconds = static_cast<int64_t>(s.st_mtim.tv_sec);
    if (seconds < std::numeric_limits<int64_t>::min() / static_cast<int64_t>(billion))
        throw std::runtime_error("trace epoch timestamp exceeds fingerprint range");
    return seconds * static_cast<int64_t>(billion) + static_cast<int64_t>(nanos);
}
bool same_file_state(const struct stat& a, const struct stat& b) {
    return a.st_size == b.st_size && a.st_mtim.tv_sec == b.st_mtim.tv_sec &&
           a.st_mtim.tv_nsec == b.st_mtim.tv_nsec &&
           a.st_dev == b.st_dev && a.st_ino == b.st_ino;
}
void check_expected(const struct stat& s, const json& expected) {
    if (!expected.is_object()) throw std::runtime_error("expected_trace is not an object");
    json actual = {{"size", s.st_size}, {"mtime", s.st_mtim.tv_sec}};
    // Existing vault fingerprints store seconds + tv_nsec, whereas Python's
    // st_mtime_ns stores epoch nanoseconds. Accept both unambiguously.
    if (expected.contains("mtime_ns") && !expected["mtime_ns"].is_null()) {
        if (expected.contains("mtime") && expected["mtime_ns"].is_number_integer() &&
            expected["mtime_ns"] >= 0 && expected["mtime_ns"] < 1000000000)
            actual["mtime_ns"] = s.st_mtim.tv_nsec;
        else actual["mtime_ns"] = epoch_mtime_ns(s);
    }
    for (const auto& key : {"size", "mtime", "mtime_ns"}) {
        if (!expected.contains(key) || expected[key].is_null()) continue;
        if (!expected[key].is_number() || expected[key] != actual[key])
            throw std::runtime_error(std::string("trace changed: expected ") + key + " does not match stat");
    }
}
struct TraceInfo {
    bool valid = false;
    long double end = 0;
    std::string unit;
    std::string text;
};
TraceInfo read_trace_header(const std::filesystem::path& path, const json& expected) {
    File file(path);
    check_expected(file.info, expected);
    gzFile compressed = nullptr;
    if (path.extension() == ".gz") {
        int copy = ::dup(file.fd);
        if (copy < 0) throw std::runtime_error("cannot duplicate trace descriptor");
        compressed = gzdopen(copy, "rb");
        if (!compressed) { ::close(copy); throw std::runtime_error("cannot open gzip trace"); }
    }
    std::string line;
    size_t bytes = 0;
    bool complete = false;
    // Only the first line (or the new-format marker plus second line) is consumed.
    while (bytes < header_limit) {
        int c;
        if (compressed) c = gzgetc(compressed);
        else {
            unsigned char byte;
            auto n = ::read(file.fd, &byte, 1);
            c = n == 1 ? byte : -1;
        }
        if (c < 0) { complete = !line.empty(); break; }
        ++bytes;
        if (c == '\n') {
            if (trim(line) == "new format") { line.clear(); continue; }
            complete = true;
            break;
        }
        line += static_cast<char>(c);
    }
    int gzip_error = Z_OK;
    if (compressed) { (void)gzerror(compressed, &gzip_error); gzclose(compressed); }
    if (!complete || (gzip_error != Z_OK && gzip_error != Z_STREAM_END))
        throw std::runtime_error("trace header missing, corrupt, or exceeds 64 KiB");
    struct stat after {};
    if (::fstat(file.fd, &after) || !same_file_state(file.info, after))
        throw std::runtime_error("trace changed while reading header");
    auto close = line.find("):");
    if (line.rfind("#Paraver (", 0) != 0 || close == std::string::npos)
        throw std::runtime_error("invalid Paraver trace header");
    auto end = line.find(':', close + 2);
    if (end == std::string::npos) throw std::runtime_error("missing trace end delimiter");
    std::string token = line.substr(close + 2, end - close - 2);
    auto underscore = token.find('_');
    std::string suffix = underscore == std::string::npos ? "" : token.substr(underscore);
    TraceInfo result;
    result.text = token.substr(0, underscore);
    result.end = number(result.text);
    if (result.end < 0) throw std::runtime_error("negative trace end");
    result.unit = suffix == "_ns" ? "ns" : suffix == "_ms" ? "ms" : "us";
    result.valid = true;
    return result;
}
struct Bound {
    bool supplied = false;
    bool relative = false;
    bool invalid = false;
    long double value = 0;
    std::string text;
};
struct Bounds { Bound start, end; };
bool merge_events(json& into, const json& from, size_t& remaining_bytes) {
    // Index integer IDs without quadratic scans or adversarial hash buckets.
    std::map<uint64_t, size_t> positions;
    for (size_t i = 0; i < into.size(); ++i) positions.emplace(into[i]["id"].get<uint64_t>(), i);
    for (const auto& event : from) {
        auto found = positions.find(event["id"].get<uint64_t>());
        if (found == positions.end()) {
            auto bytes = event.dump().size() + 1;
            if (bytes > remaining_bytes) return false;
            remaining_bytes -= bytes;
            positions.emplace(event["id"].get<uint64_t>(), into.size());
            into.push_back(event);
        } else if (!into[found->second].contains("label") && event.contains("label")) {
            auto bytes = event["label"].dump().size() + 8;
            if (bytes > remaining_bytes) return false;
            remaining_bytes -= bytes;
            into[found->second]["label"] = event["label"];
        }
    }
    std::sort(into.begin(), into.end(), [](const json& a, const json& b) { return a["id"] < b["id"]; });
    return true;
}
} // namespace

json parse_cfg_metadata(const std::filesystem::path& cfg_path,
                        const std::filesystem::path& trace_path,
                        const std::string& view_kind, const json& expected_trace) {
    json result = {{"parser_version", 1}, {"status", "parsed"},
                   {"diagnostics", json::array()}, {"windows", json::array()},
                   {"histograms", json::array()},
                   {"summary", {{"selection", "none"}, {"kind", view_kind}, {"name", nullptr},
                                {"time_range", empty_range()}, {"event_types", json::array()}}}};
    auto diagnose = [&](const std::string& text, bool partial = true) {
        // A malformed file must not create an unbounded diagnostics response.
        if (result["diagnostics"].size() < 128) result["diagnostics"].push_back(text);
        if (partial) result["status"] = "partial";
    };
    auto resource_limit = [&](const std::string& reason) {
        // Never present truncated inherited event sets as complete filters.
        result["status"] = "unavailable";
        result["diagnostics"] = json::array({reason});
        result["windows"] = json::array();
        result["histograms"] = json::array();
        result["summary"] = {{"selection", "none"}, {"kind", view_kind}, {"name", nullptr},
                             {"time_range", empty_range()}, {"event_types", json::array()}};
        return result;
    };
    std::string content;
    try {
        File cfg(cfg_path);
        if (cfg.info.st_size > static_cast<off_t>(cfg_limit)) throw std::runtime_error("CFG exceeds 16 MiB");
        char buffer[8192];
        while (content.size() <= cfg_limit) {
            auto n = ::read(cfg.fd, buffer, std::min(sizeof(buffer), cfg_limit + 1 - content.size()));
            if (n < 0) throw std::runtime_error("cannot read CFG");
            if (n == 0) break;
            content.append(buffer, static_cast<size_t>(n));
        }
        if (content.size() > cfg_limit) throw std::runtime_error("CFG exceeds 16 MiB");
        struct stat after {};
        if (::fstat(cfg.fd, &after) || !same_file_state(cfg.info, after)) throw std::runtime_error("CFG changed while reading");
    } catch (const std::exception& e) {
        diagnose(std::string("CFG unavailable: ") + e.what());
        result["status"] = "unavailable";
        return result;
    }
    // Native CFG bytes may use an unsupported encoding. Never let a derived
    // string make JSON serialization fail after the capture transaction commits.
    try { (void)json(content).dump(); }
    catch (const json::exception&) {
        diagnose("CFG text is not valid UTF-8; configuration summary unavailable");
        result["status"] = "unavailable";
        return result;
    }
    TraceInfo trace;
    try { trace = read_trace_header(trace_path, expected_trace); }
    catch (const std::exception& e) { diagnose(std::string("Trace header unavailable: ") + e.what()); }

    bool header_estimate_used = false;
    auto resolve_range = [&](const Bounds& b) {
        json range = empty_range();
        range["basis"] = b.start.relative || b.end.relative ? "relative" :
                         b.start.supplied || b.end.supplied ? "absolute" : "alltrace";
        if (trace.valid) range["unit"] = trace.unit;
        std::optional<long double> start, end;
        bool estimated = false;
        auto resolve = [&](const Bound& bound, const std::string& key, bool is_start) -> std::optional<long double> {
            if (bound.supplied) {
                if (bound.relative) {
                    range["relative_" + key + "_text"] = bound.text;
                    if (!bound.invalid) range["relative_" + key] = static_cast<double>(bound.value);
                } else range[key + "_text"] = bound.text;
                if (bound.invalid) return std::nullopt;
                if (!bound.relative) return bound.value;
                if (!trace.valid) return std::nullopt;
                estimated = true;
                return bound.value * trace.end;
            }
            if (is_start) return 0;
            if (!trace.valid) return std::nullopt;
            estimated = true;
            return trace.end;
        };
        start = resolve(b.start, "start", true);
        end = resolve(b.end, "end", false);
        if (start) { range["start"] = static_cast<double>(*start); if (!range.contains("start_text")) range["start_text"] = decimal(*start); }
        if (end) { range["end"] = static_cast<double>(*end); if (!range.contains("end_text")) range["end_text"] = decimal(*end); }
        if (b.start.invalid || b.end.invalid || (start && end && *start > *end)) {
            range["status"] = "invalid";
            diagnose("Invalid time range: malformed, negative, or reversed bounds");
        } else if (start && end && trace.valid) {
            range["status"] = estimated ? "estimated" : "resolved";
            range["duration"] = static_cast<double>(*end - *start);
            range["duration_text"] = decimal(*end - *start);
        }
        if (estimated) {
            range["trace_time_source"] = "header_declared";
            header_estimate_used = true;
        }
        if (trace.valid && ((b.start.supplied && !b.start.relative && !b.start.invalid && b.start.value >= trace.end) ||
                            (b.end.supplied && !b.end.relative && !b.end.invalid && b.end.value > trace.end)))
            diagnose("Absolute CFG bounds reach beyond the declared trace header; kept configured values, effective Paraver clamping is unknown", false);
        return range;
    };
    std::vector<Bounds> bounds;
    std::optional<size_t> active_window, active_histogram;
    std::optional<uint64_t> declared_windows;
    std::istringstream cfg(content);
    std::string line;
    size_t line_number = 0;
    bool description = false;
    while (std::getline(cfg, line)) {
        ++line_number;
        line = trim(line);
        if (line == "ConfigFile.BeginDescription") { description = true; continue; }
        if (line == "ConfigFile.EndDescription") { description = false; continue; }
        if (description || line.empty() || line[0] == '#') continue;
        auto sep = line.find_first_of(" \t");
        std::string tag = line.substr(0, sep);
        std::string value = sep == std::string::npos ? "" : trim(line.substr(sep));
        try {
            if (tag == "ConfigFile.NumWindows:") {
                declared_windows = unsigned_integer(value);
                if (*declared_windows > count_limit) throw std::runtime_error("window count exceeds limit");
            } else if (line == "< NEW ANALYZER2D >") {
                if (result["histograms"].size() >= count_limit) throw std::runtime_error("too many histograms");
                active_histogram = result["histograms"].size();
                active_window.reset();
                result["histograms"].push_back({{"index", *active_histogram}, {"name", nullptr},
                    {"control_window_id", nullptr}, {"data_window_id", nullptr}, {"statistic", nullptr},
                    {"analysis_limits", nullptr}, {"time_range", empty_range()}, {"event_types", json::array()}});
            } else if (tag == "window_name") {
                if (result["windows"].size() >= count_limit) throw std::runtime_error("too many windows");
                active_window = result["windows"].size();
                active_histogram.reset();
                bounds.emplace_back();
                result["windows"].push_back({{"name", value}, {"id", *active_window + 1},
                    {"type", "single"}, {"level", nullptr}, {"display_unit", nullptr},
                    {"open", false}, {"parents", json::array()}, {"time_range", empty_range()},
                    {"event_types", json::array()}, {"event_type_filter", empty_filter()}});
                if (value.empty()) diagnose("Missing window name");
            } else if (tag.rfind("Analyzer", 0) == 0) {
                if (!active_histogram) throw std::runtime_error("histogram field outside histogram");
                auto& h = result["histograms"][*active_histogram];
                if (tag == "Analyzer2D.Name:") h["name"] = value;
                if (tag == "Analyzer2D.Statistic:") h["statistic"] = value;
                if (tag == "Analyzer2D.AnalysisLimits:") h["analysis_limits"] = value;
                if (tag == "Analyzer2D.ControlWindow:") h["control_window_id"] = identifier(value);
                if (tag == "Analyzer2D.DataWindow:") h["data_window_id"] = identifier(value);
                if (tag == "Analyzer3D.ControlWindow:") h["extra_control_window_id"] = identifier(value);
            } else if (tag.rfind("window_", 0) == 0) {
                if (!active_window) throw std::runtime_error("window field outside window");
                auto& w = result["windows"][*active_window];
                if (tag == "window_id") w["id"] = identifier(value);
                if (tag == "window_type") {
                    if (value != "single" && value != "derived" && value != "composed") throw std::runtime_error("invalid window type");
                    w["type"] = value == "composed" ? "derived" : value;
                }
                if (tag == "window_level") w["level"] = value;
                if (tag == "window_units") w["display_unit"] = value;
                if (tag == "window_open") {
                    if (value != "true" && value != "false") throw std::runtime_error("invalid window_open boolean");
                    w["open"] = value == "true";
                }
                if (tag == "window_identifiers") {
                    std::istringstream in(value);
                    std::string token;
                    json parents = json::array();
                    while (in >> token) {
                        if (parents.size() == 2) throw std::runtime_error("derived window requires two parents");
                        parents.push_back(identifier(token));
                    }
                    w["parents"] = parents;
                    if (parents.size() != 2) throw std::runtime_error("derived window requires two parents");
                }
                if (tag == "window_selected_functions") {
                    auto comma_count = value.find(',');
                    if (value.empty() || value.front() != '{' || comma_count == std::string::npos)
                        throw std::runtime_error("missing selected-function count");
                    auto count = unsigned_integer(trim(value.substr(1, comma_count - 1)));
                    if (count > count_limit) throw std::runtime_error("selected-function count exceeds limit");
                    int brace_depth = 0;
                    for (char c : value) {
                        if (c == '{' && ++brace_depth > 8) throw std::runtime_error("selected-function nesting exceeds safety limit");
                        if (c == '}' && --brace_depth < 0) throw std::runtime_error("unbalanced selected functions");
                    }
                    if (brace_depth != 0) throw std::runtime_error("unbalanced selected functions");
                    // Scan flat leaf entries without recursive regex on untrusted CFG text.
                    size_t leaves = 0;
                    size_t pos = 0;
                    while ((pos = value.find('{', pos)) != std::string::npos) {
                        auto end = value.find('}', pos + 1);
                        auto nested = value.find('{', pos + 1);
                        if (end == std::string::npos) throw std::runtime_error("unterminated selected functions");
                        if (nested != std::string::npos && nested < end) { ++pos; continue; }
                        auto entry = value.substr(pos + 1, end - pos - 1);
                        auto comma = entry.find(',');
                        if (comma != std::string::npos) {
                            ++leaves;
                            auto type = trim(entry.substr(0, comma));
                            if (type == "evt_type" || type == "evt_value") {
                                auto key = type == "evt_type" ? "event_type_filter" : "event_value_filter";
                                if (!w.contains(key)) w[key] = empty_filter();
                                auto op = trim(entry.substr(comma + 1));
                                if (op.empty()) throw std::runtime_error("empty filter operator");
                                w[key]["operator"] = op;
                            }
                        }
                        pos = end + 1;
                    }
                    if (leaves != count) throw std::runtime_error("selected-function count does not match entries");
                }
                if (tag == "window_filter_module") {
                    std::istringstream fields(value);
                    std::string module, count_text;
                    fields >> module >> count_text;
                    if (module == "evt_type" || module == "evt_type_label" || module == "evt_value" || module == "evt_value_label") {
                        auto count = unsigned_integer(count_text);
                        if (count > count_limit) throw std::runtime_error("filter count exceeds limit");
                        bool labels = module.find("label") != std::string::npos;
                        auto key = module.rfind("evt_type", 0) == 0 ? "event_type_filter" : "event_value_filter";
                        json values = json::array(), id_texts = json::array();
                        bool wide_ids = false;
                        for (uint64_t i = 0; i < count; ++i) {
                            std::string token;
                            if (labels) {
                                fields >> std::ws;
                                if (fields.peek() != '"' || !(fields >> std::quoted(token))) throw std::runtime_error("invalid quoted filter label/count");
                                values.push_back(token);
                            } else {
                                if (!(fields >> token)) throw std::runtime_error("missing filter ID/count");
                                if (key == std::string("event_type_filter")) {
                                    auto id = unsigned_integer(token);
                                    values.push_back(id);
                                    id_texts.push_back(token);
                                    wide_ids = wide_ids || id > 9007199254740991ULL;
                                }
                                else {
                                    auto n = number(token);
                                    values.push_back(static_cast<double>(n));
                                }
                            }
                        }
                        fields >> std::ws;
                        if (!fields.eof()) throw std::runtime_error("extra filter values/count");
                        if (!w.contains(key)) w[key] = empty_filter();
                        w[key][labels ? "labels" : "ids"] = values;
                        if (!labels && key == std::string("event_type_filter")) {
                            if (wide_ids) w[key]["id_texts"] = id_texts;
                            else w[key].erase("id_texts");
                        }
                    }
                }
                // window_end_time is obsolete and deliberately NOT interpreted as end.
                if (tag == "window_begin_time" || tag == "window_stop_time" ||
                    tag == "window_begin_time_relative" || tag == "window_end_time_relative" || tag == "window_scale_relative") {
                    auto& b = tag.find("begin") != std::string::npos ? bounds[*active_window].start : bounds[*active_window].end;
                    b.supplied = true;
                    b.relative = tag.find("relative") != std::string::npos;
                    b.text = value;
                    b.invalid = true;
                    auto n = number(value);
                    if (n < 0 || (b.relative && n > 1)) throw std::runtime_error("out-of-range time bound");
                    b.value = n;
                    b.invalid = false;
                }
            }
        } catch (const std::exception& e) {
            diagnose("CFG line " + std::to_string(line_number) + " (" + tag + "): " + e.what());
        }
    }
    if (declared_windows && *declared_windows != result["windows"].size()) diagnose("ConfigFile.NumWindows does not match parsed windows");
    for (size_t i = 0; i < result["windows"].size(); ++i) {
        auto& w = result["windows"][i];
        if (w["type"] == "derived") {
            // A composed timeline has no independent event filter. Its event
            // references are collected from parents below, not a synthetic All.
            w.erase("event_type_filter");
            w.erase("event_value_filter");
        } else {
            const auto& f = w["event_type_filter"];
            if (!f["labels"].empty() && f["labels"].size() != f["ids"].size()) diagnose("Event label count does not match ID count");
            for (size_t j = 0; j < f["ids"].size(); ++j) {
                json event = {{"id", f["ids"][j]}};
                if (f.contains("id_texts")) event["id_text"] = f["id_texts"][j];
                if (j < f["labels"].size()) event["label"] = f["labels"][j];
                w["event_types"].push_back(event);
            }
        }
        w["time_range"] = resolve_range(bounds[i]);
        if (w["type"] == "derived" && w["parents"].size() != 2) diagnose("Derived window missing two parent identifiers");
    }
    std::map<int64_t, size_t> by_id;
    for (size_t i = 0; i < result["windows"].size(); ++i) {
        auto id = result["windows"][i]["id"].get<int64_t>();
        if (!by_id.emplace(id, i).second) diagnose("Duplicate window identifier " + std::to_string(id));
    }
    std::vector<unsigned char> state(bounds.size(), 0);
    size_t remaining_expansion = dependency_expansion_limit;
    bool expansion_exhausted = false;
    std::function<void(size_t, size_t)> collect = [&](size_t index, size_t depth) {
        if (expansion_exhausted) return;
        if (state[index] == 2) return;
        if (state[index] == 1) { diagnose("Cycle in derived window dependencies"); return; }
        if (depth > 256) { diagnose("Derived dependency depth exceeds safety limit"); return; }
        state[index] = 1;
        auto& w = result["windows"][index];
        for (const auto& p : w["parents"]) {
            auto parent = by_id.find(p.get<int64_t>());
            if (parent == by_id.end()) { diagnose("Dangling window dependency " + p.dump()); continue; }
            collect(parent->second, depth + 1);
            if (state[parent->second] == 2 && !merge_events(w["event_types"], result["windows"][parent->second]["event_types"], remaining_expansion)) {
                expansion_exhausted = true;
                return;
            }
        }
        state[index] = 2;
    };
    for (size_t i = 0; i < bounds.size(); ++i) collect(i, 0);
    if (expansion_exhausted) return resource_limit("CFG metadata dependency expansion exceeds 4 MiB limit");
    for (auto& h : result["histograms"]) {
        for (const auto& key : {"control_window_id", "data_window_id", "extra_control_window_id"}) {
            if (!h.contains(key)) continue;
            if (h[key].is_null()) { diagnose(std::string("Missing histogram ") + key); continue; }
            auto it = by_id.find(h[key].get<int64_t>());
            if (it == by_id.end()) diagnose(std::string("Dangling histogram ") + key);
            else if (!merge_events(h["event_types"], result["windows"][it->second]["event_types"], remaining_expansion))
                return resource_limit("CFG metadata dependency expansion exceeds 4 MiB limit");
        }
        if (h["name"].is_null()) diagnose("Missing histogram name");
        if (h["analysis_limits"] == "Allwindow") {
            if (!h["control_window_id"].is_null()) {
                auto it = by_id.find(h["control_window_id"].get<int64_t>());
                if (it != by_id.end()) h["time_range"] = result["windows"][it->second]["time_range"];
            }
            h["time_range"]["basis"] = "control";
        } else if (h["analysis_limits"] == "Alltrace" || h["analysis_limits"] == "Region") {
            h["time_range"] = resolve_range(Bounds{});
            if (h["analysis_limits"] == "Region") diagnose("Region analysis limits use Paraver's unimplemented-region fallback: Alltrace");
        } else diagnose("Missing or unknown histogram AnalysisLimits");
    }
    if (header_estimate_used) diagnose("Trace-end-dependent times are estimates from the header-declared end; Paraver can extend the end from later records. No trace records were scanned.", false);
    auto& summary = result["summary"];
    const json* selected = nullptr;
    if (view_kind == "histogram") {
        if (result["histograms"].size() == 1) selected = &result["histograms"][0];
        else if (!result["histograms"].empty()) summary["selection"] = "ambiguous";
    } else if (view_kind == "timeline") {
        if (result["windows"].size() == 1) selected = &result["windows"][0];
        else if (!result["windows"].empty()) {
            size_t opens = 0;
            for (const auto& w : result["windows"]) if (w["open"] == true) { ++opens; selected = &w; }
            if (opens != 1) { selected = nullptr; summary["selection"] = "ambiguous"; }
        }
    } else diagnose("Unknown view kind: " + view_kind);
    if (selected) {
        summary["selection"] = "exact";
        summary["name"] = (*selected)["name"];
        summary["time_range"] = (*selected)["time_range"];
        summary["event_types"] = (*selected)["event_types"];
        if (selected->contains("event_type_filter") && (*selected)["type"] != "derived") summary["event_type_filter"] = (*selected)["event_type_filter"];
    }
    if (result["windows"].empty() && result["histograms"].empty()) {
        diagnose("CFG contains no recognized windows or histograms");
        result["status"] = "unavailable";
    }
    if (result.dump().size() > response_limit)
        return resource_limit("CFG metadata response exceeds 8 MiB limit");
    return result;
}
} // namespace pedri
