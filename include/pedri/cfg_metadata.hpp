#pragma once

#include <filesystem>
#include <string>
#include <nlohmann/json.hpp>

namespace pedri {
// Read-time, best-effort metadata. No trace records or database state are read.
// Configured event filters are not a claim about events actually displayed.
// Range units are trace units (ns/us/ms), never window display units. Explicit
// absolute CFG bounds are retained, not clamped using the declared header end.
// Header-end-dependent ranges have status="estimated" and
// trace_time_source="header_declared"; later records can extend Paraver's end.
// expected_trace may supply stat size, seconds mtime, and mtime_ns (epoch ns,
// or the vault's tv_nsec component when accompanied by seconds mtime).
nlohmann::json parse_cfg_metadata(
    const std::filesystem::path& cfg_path,
    const std::filesystem::path& trace_path,
    const std::string& view_kind,
    const nlohmann::json& expected_trace = nlohmann::json::object());
}
