#pragma once
#include <nlohmann/json.hpp>
#include <string>
#include <vector>
namespace pedri {
nlohmann::json run(const std::vector<std::string> &args);
}
