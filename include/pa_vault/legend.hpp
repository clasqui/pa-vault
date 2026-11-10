#pragma once
#include <filesystem>
#include <nlohmann/json.hpp>
namespace pav {
// Throws on invalid explicit imports; callers turn read failures into diagnostics.
nlohmann::json parse_legend(const std::filesystem::path &path);
}
