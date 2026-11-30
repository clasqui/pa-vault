#pragma once
#include <filesystem>
#include <nlohmann/json.hpp>
namespace pedri {
nlohmann::json parse_numerical(const std::filesystem::path &path, const std::string &source);
void finish_numerical(nlohmann::json &view, nlohmann::json numerical);
}
