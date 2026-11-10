#include <pa_vault/legend.hpp>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <set>
#include <stdexcept>

namespace pav {
namespace {
using J = nlohmann::json;
[[noreturn]] void invalid(const char *reason) {
  throw std::runtime_error(std::string("Invalid legend: ") + reason);
}
std::string text(const J &object, const char *key) {
  if (!object.contains(key) || !object.at(key).is_string())
    invalid("required text field is missing or not a string");
  const auto &s = object.at(key).get_ref<const std::string &>();
  if (s.size() > 4096 || std::any_of(s.begin(), s.end(), [](unsigned char c) {
        return c < 32 || c == 127;
      })) invalid("text exceeds 4096 bytes or contains control characters");
  return s;
}
}

nlohmann::json parse_legend(const std::filesystem::path &path) {
  constexpr size_t limit = 4 * 1024 * 1024;
  if (!std::filesystem::is_regular_file(path) || std::filesystem::file_size(path) > limit)
    invalid("input must be a regular file of at most 4 MiB");
  std::ifstream input(path, std::ios::binary);
  if (!input) invalid("cannot read file");
  // Bound the actual read too, even if the file changes after the size check.
  std::string bytes(limit + 1, '\0');
  input.read(bytes.data(), std::streamsize(bytes.size()));
  bytes.resize(size_t(input.gcount()));
  if (bytes.size() > limit || (!input.eof() && input.fail())) invalid("input size/read limit");
  J document;
  try {
    std::vector<std::set<std::string>> keys;
    document = J::parse(bytes, [&](int depth, J::parse_event_t event, J &value) {
      if (depth > 32) invalid("JSON nesting exceeds 32 levels");
      if (event == J::parse_event_t::object_start) keys.emplace_back();
      else if (event == J::parse_event_t::object_end) keys.pop_back();
      else if (event == J::parse_event_t::key && !keys.back().insert(value.get<std::string>()).second)
        invalid("duplicate JSON key");
      return true;
    });
  } catch (const J::exception &) {
    // Parser exceptions may embed invalid UTF-8; never propagate unsafe bytes
    // into the CLI/API error JSON or into response diagnostics.
    invalid("malformed JSON or invalid UTF-8");
  }
  if (!document.is_object() || !document.contains("version") ||
      !document["version"].is_number_integer() || document["version"] != 1)
    invalid("expected integer version 1");
  if (!document.contains("legends") || !document["legends"].is_array() ||
      document["legends"].empty() || document["legends"].size() > 32)
    invalid("expected 1 to 32 legends");
  J result = J::array();
  size_t entries = 0;
  for (const auto &source : document["legends"]) {
    if (!source.is_object()) invalid("legend must be an object");
    auto role = text(source, "role"), kind = text(source, "kind");
    if (role != "semantic" && role != "control") invalid("unknown legend role");
    if (kind != "categorical" && kind != "gradient") invalid("unknown legend kind");
    J legend = {{"role", role}, {"kind", kind}, {"title", text(source, "title")},
                {"entries", J::array()}};
    for (const auto *key : {"min", "max", "scale", "diagnostic"})
      if (source.contains(key)) legend[key] = text(source, key);
    if (source.contains("diagnostics")) {
      if (!source["diagnostics"].is_array() || source["diagnostics"].size() > 32)
        invalid("diagnostics must be an array of at most 32 strings");
      legend["diagnostics"] = J::array();
      for (const auto &diagnostic : source["diagnostics"])
        legend["diagnostics"].push_back(text(J{{"text", diagnostic}}, "text"));
    }
    if (!source.contains("entries") || !source["entries"].is_array())
      invalid("entries must be an array");
    entries += source["entries"].size();
    if (entries > 16384) invalid("more than 16384 entries");
    for (const auto &item : source["entries"]) {
      if (!item.is_object()) invalid("entry must be an object");
      auto color = text(item, "color");
      if (color.size() != 7 || color[0] != '#' ||
          color.find_first_not_of("0123456789abcdefABCDEF", 1) != std::string::npos)
        invalid("color must be #rrggbb RGB hex");
      J entry = {{"value", text(item, "value")}, {"label", text(item, "label")}, {"color", color}};
      if (item.contains("position")) {
        const auto &position = item.at("position");
        if (!position.is_number() || !std::isfinite(position.get<double>()) ||
            position.get<double>() < 0 || position.get<double>() > 1)
          invalid("position must be a finite number in [0,1]");
        entry["position"] = position;
      }
      legend["entries"].push_back(std::move(entry));
    }
    result.push_back(std::move(legend));
  }
  return result;
}
}
