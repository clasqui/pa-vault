// Immutable evidence interchange. No dependency on wx or a JSON library.
#pragma once
#include <cmath>
#include <iomanip>
#include <limits>
#include <locale>
#include <optional>
#include <ostream>
#include <sstream>
#include <string>
#include <vector>

namespace EvidenceLegend
{
struct Entry
{
  std::string value, label, color;
  std::optional<double> position;
};
struct Legend
{
  std::string role, kind, title;
  std::vector<Entry> entries;
  std::string minimum, maximum, scale;
  std::vector<std::string> diagnostics;
};
inline std::string number(double value)
{
  std::ostringstream out;
  out.imbue(std::locale::classic());
  out << std::setprecision(std::numeric_limits<double>::max_digits10) << value;
  return out.str();
}
inline std::string color(unsigned red, unsigned green, unsigned blue)
{
  std::ostringstream out;
  out << '#' << std::hex << std::setfill('0') << std::setw(2) << red
      << std::setw(2) << green << std::setw(2) << blue;
  return out.str();
}
inline void quote(std::ostream &out, const std::string &text)
{
  static const char hex[] = "0123456789abcdef";
  out << '"';
  for(unsigned char c : text)
  {
    if(c == '"' || c == '\\') out << '\\' << char(c);
    else if(c < 0x20) out << "\\u00" << hex[c >> 4] << hex[c & 15];
    else out << char(c);
  }
  out << '"';
}
inline void write(std::ostream &out, const std::vector<Legend> &legends)
{
  out << "{\"version\":1,\"legends\":[";
  bool firstLegend = true;
  for(const auto &legend : legends)
  {
    if(!firstLegend) out << ',';
    firstLegend = false;
    out << "{\"role\":"; quote(out, legend.role);
    out << ",\"kind\":"; quote(out, legend.kind);
    out << ",\"title\":"; quote(out, legend.title);
    if(legend.kind == "gradient")
    {
      out << ",\"min\":"; quote(out, legend.minimum);
      out << ",\"max\":"; quote(out, legend.maximum);
      out << ",\"scale\":"; quote(out, legend.scale);
    }
    out << ",\"entries\":[";
    bool firstEntry = true;
    for(const auto &entry : legend.entries)
    {
      if(!firstEntry) out << ',';
      firstEntry = false;
      out << "{\"value\":"; quote(out, entry.value);
      out << ",\"label\":"; quote(out, entry.label);
      out << ",\"color\":"; quote(out, entry.color);
      if(entry.position && std::isfinite(*entry.position) && *entry.position >= 0 && *entry.position <= 1)
        out << ",\"position\":" << number(*entry.position);
      out << '}';
    }
    out << ']';
    if(!legend.diagnostics.empty())
    {
      out << ",\"diagnostics\":[";
      for(size_t i = 0; i < legend.diagnostics.size(); ++i)
      {
        if(i) out << ',';
        quote(out, legend.diagnostics[i]);
      }
      out << ']';
    }
    out << '}';
  }
  out << "]}\n";
}
}
