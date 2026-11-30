#include <iostream>
#include <pedri/core.hpp>
#ifndef PEDRI_VERSION
#define PEDRI_VERSION "0.1.0"
#endif
int main(int argc, char **argv) {
  try {
    std::vector<std::string> a(argv + 1, argv + argc);
    if (a.size() == 1 && (a[0] == "--help" || a[0] == "--version")) {
      nlohmann::json identity = {{"name", "PEDRI"},
          {"description", "Performance Evidence Documentation, Reasoning, and Insight"},
          {"version", PEDRI_VERSION}};
      if (a[0] == "--help") {
        identity["usage"] = "pedri [--vault DIR] COMMAND [OPTIONS]";
        identity["documentation"] = "CORE_API.md";
      }
      std::cout << identity.dump() << '\n';
      return 0;
    }
    auto r = pedri::run(a);
    std::cout << r.dump() << '\n';
    return r.is_object() && r.contains("ok") && !r["ok"].get<bool>() ? 2 : 0;
  } catch (const std::exception &e) {
    std::cerr << nlohmann::json({{"error", e.what()}}).dump() << '\n';
    return 1;
  }
}
