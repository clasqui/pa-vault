// Test-only profile setup: do not contact or edit the analyst's running GUI.
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include "paraverconfig.h"
int main() {
  const char* home = std::getenv("HOME");
  if (!home || !*home) return 2;
  std::filesystem::create_directories(std::filesystem::path(home) / ".paraver");
  auto* config = ParaverConfig::getInstance();
  config->setGlobalSingleInstance(false);
  ParaverConfig::writeParaverConfigFile(false);
  std::cout << "single_instance=" << config->getGlobalSingleInstance() << '\n';
  return config->getGlobalSingleInstance() ? 1 : 0;
}
