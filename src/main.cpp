#include <iostream>
#include <pa_vault/core.hpp>
int main(int argc, char **argv) {
  try {
    std::vector<std::string> a(argv + 1, argv + argc);
    auto r = pav::run(a);
    std::cout << r.dump() << '\n';
    return r.is_object() && r.contains("ok") && !r["ok"].get<bool>() ? 2 : 0;
  } catch (const std::exception &e) {
    std::cerr << nlohmann::json({{"error", e.what()}}).dump() << '\n';
    return 1;
  }
}
