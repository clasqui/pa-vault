#pragma once
#include <filesystem>
#include <string>
#include <vector>
#include <nlohmann/json.hpp>
namespace pedri {
// Acknowledges process dispatch only, never GUI window loading.
nlohmann::json launch_paraver(const std::vector<std::string>& argv,
                             const std::filesystem::path& directory);
}
