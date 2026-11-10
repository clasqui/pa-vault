// Test-only oracle: obtain configured ranges through Paraver's real CFG loader.
#include <fstream>
#include <iostream>
#include <memory>
#include <vector>
#include <nlohmann/json.hpp>
#include "localkernel.h"
#include "trace.h"
#include "window.h"
#include "histogram.h"
#include "filter.h"
#include "cfg.h"

int main(int argc, char** argv) {
  if (argc != 3) return 2;
  try {
    LocalKernel::init();
    LocalKernel kernel([](UserMessageID) { return true; });
    std::unique_ptr<Trace> trace(Trace::create(&kernel, argv[1], false, nullptr));
    std::ifstream cfg(argv[2]);
    std::vector<Timeline*> windows;
    std::vector<Histogram*> histograms;
    SaveOptions options;
    if (!CFGLoader::loadCFG(&kernel, trace.get(), cfg, windows, histograms, options)) {
      std::cerr << "Actual Paraver CFG loader rejected fixture\n";
      return 1;
    }
    using J = nlohmann::json;
    const char* units[] = {"ns", "us", "ms", "s", "min", "h", "d"};
    J result = {{"trace_end", trace->getEndTime()},
                {"time_unit", units[trace->getTimeUnit()]},
                {"windows", J::array()}, {"histograms", J::array()}};
    for (auto* window : windows) {
      if (!window) continue;
      J item = {{"name", window->getName()}, {"start", window->getWindowBeginTime()},
                {"end", window->getWindowEndTime()},
                {"duration", window->getWindowEndTime() - window->getWindowBeginTime()}};
      if (!window->isDerivedWindow()) {
        std::vector<TEventType> event_types;
        window->getFilter()->getEventType(event_types);
        item["event_type_ids"] = event_types;
        item["event_type_operator"] = window->getFilter()->getEventTypeFunction();
      }
      result["windows"].push_back(item);
    }
    for (auto* histogram : histograms) {
      if (!histogram) continue;
      result["histograms"].push_back({{"name", histogram->getName()},
          {"start", histogram->getBeginTime()}, {"end", histogram->getEndTime()},
          {"duration", histogram->getEndTime() - histogram->getBeginTime()},
          {"statistic", histogram->getCurrentStat()}});
    }
    std::cout << result.dump() << '\n';
    for (auto* histogram : histograms) delete histogram;
    for (auto* window : windows) delete window;
  } catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
  }
}
