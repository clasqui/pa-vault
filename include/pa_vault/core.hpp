#pragma once
#include <nlohmann/json.hpp>
#include <string>
#include <vector>
namespace pav {
nlohmann::json run(const std::vector<std::string> &args);
}
