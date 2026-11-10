#include <pa_vault/numerical.hpp>
#include <fstream>
#include <sstream>
#include <cmath>
#include <set>
#include <regex>
#include <algorithm>
#include <charconv>
#include <limits>
namespace pav {
using J = nlohmann::json;
static std::string trim(std::string s) {
  auto first=s.find_first_not_of(" \r\n");
  if(first==std::string::npos) return "";
  return s.substr(first,s.find_last_not_of(" \r\n")-first+1);
}
// The decimal grammar is validated by number(). Normalize only into a
// bounded (at most 20-digit) integer, never through floating point.
static bool exact_integer(const std::string &s, J &value) {
  const bool negative=s[0]=='-';
  size_t begin=(s[0]=='-' || s[0]=='+')?1:0;
  size_t end=s.find_first_of("eE");
  if(end==std::string::npos) end=s.size();
  size_t point=s.find('.'), fraction=point<end?end-point-1:0;
  std::string digits;
  for(size_t i=begin;i<end;++i) if(s[i]!='.') digits+=s[i];
  auto first=digits.find_first_not_of('0');
  if(first==std::string::npos) { value=0; return true; }
  digits.erase(0,first);

  size_t exponent=0;
  bool negativeExponent=false;
  if(end<s.size()) {
    size_t i=end+1;
    negativeExponent=s[i]=='-';
    if(s[i]=='-' || s[i]=='+') ++i;
    // Saturate independently of the exponent's numeric magnitude. Any
    // larger exponent cannot produce a nonzero int64/uint64 from this input.
    const size_t cap=std::max(s.size(),size_t(20));
    for(;i<s.size();++i) {
      size_t digit=s[i]-'0';
      if(exponent>(cap-digit)/10) { exponent=cap; break; }
      exponent=exponent*10+digit;
    }
  }
  size_t remove=0, append=0;
  if(negativeExponent) {
    if(exponent>digits.size() || fraction>digits.size()-exponent) return false;
    remove=fraction+exponent;
  } else if(exponent>=fraction) append=exponent-fraction;
  else remove=fraction-exponent;
  size_t trailing=digits.size()-digits.find_last_not_of('0')-1;
  if(remove>trailing) return false;
  digits.resize(digits.size()-remove);
  if(digits.size()>20 || append>20-digits.size()) return false;
  digits.append(append,'0');
  uint64_t magnitude=0;
  auto parsed=std::from_chars(digits.data(),digits.data()+digits.size(),magnitude);
  if(parsed.ec!=std::errc() || parsed.ptr!=digits.data()+digits.size()) return false;
  if(negative) {
    const uint64_t minimumMagnitude=uint64_t(std::numeric_limits<int64_t>::max())+1;
    if(magnitude>minimumMagnitude) return false;
    value=magnitude==minimumMagnitude?std::numeric_limits<int64_t>::min():-static_cast<int64_t>(magnitude);
  } else value=magnitude;
  return true;
}
static bool number(const std::string &s, J &value) {
  static const std::regex decimal(R"([+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+)?)");
  if(!std::regex_match(s,decimal)) return false;
  if(exact_integer(s,value)) return true;
  try { size_t end=0; auto n=std::stod(s,&end); if(end!=s.size() || !std::isfinite(n)) return false;
    // Nonintegral and out-of-integer-range values retain the finite decimal fallback.
    try { value=J::parse(s); if(value.is_number()) return true; } catch(...) {}
    value=n; return true;
  } catch(...) { return false; }
}
// Parse quoted CSV/TSV records, including embedded newlines and escaped quotes.
static bool records(const std::string &text, char delimiter,
                    std::vector<std::vector<std::string>> &rows) {
  std::vector<std::string> row; std::string cell;
  bool quoted=false, closed=false;
  for(size_t i=0;i<text.size();++i) {
    char c=text[i];
    if(quoted) {
      if(c=='"') {
        if(i+1<text.size() && text[i+1]=='"') { cell+='"'; ++i; }
        else { quoted=false; closed=true; }
      } else cell+=c;
    } else if(c==delimiter || c=='\n') {
      row.push_back(trim(cell)); cell.clear(); closed=false;
      if(c=='\n') { rows.push_back(row); row.clear(); }
    } else if(c=='"') {
      if(!cell.empty() || closed) return false;
      quoted=true;
    } else {
      if(closed && c!=' ' && c!='\r') return false;
      cell+=c;
    }
  }
  if(quoted) return false;
  if(!cell.empty() || !row.empty()) { row.push_back(trim(cell)); rows.push_back(row); }
  return true;
}
J parse_numerical(const std::filesystem::path &path,const std::string &source) {
  J out={{"status","unsupported"},{"diagnostic","Unsupported numerical table format"},{"tables",J::array()},{"scalar",nullptr}};
  std::ifstream in(path,std::ios::binary);
  if(!in) throw std::runtime_error("Cannot read numerical artifact");
  std::string text((std::istreambuf_iterator<char>(in)),{});
  // Paraver calls this .csv but its histogram writer emits tab-separated records.
  // Quoted tabs are field content, not evidence of a TSV export.
  char delimiter=',';
  bool quoted=false;
  for(size_t i=0;i<text.size();++i) {
    if(text[i]=='"') {
      if(quoted && i+1<text.size() && text[i+1]=='"') ++i;
      else quoted=!quoted;
    } else if(!quoted && text[i]=='\t') { delimiter='\t'; break; }
  }
  std::vector<std::vector<std::string>> rows;
  if(!records(text,delimiter,rows)) { out["diagnostic"]="Malformed quoted numerical export"; return out; }
  J table; std::string plane,unit,statistic; bool separated=true, paraver=false;
  const std::set<std::string> summaries={"Num. Cells","Total","Average","Maximum","Minimum","StDev","Avg/Max"};
  auto fail=[&](const std::string &message) {
    out["status"]=table.is_null() && out["tables"].empty()?"unsupported":"ambiguous";
    out["diagnostic"]=message; return out;
  };
  auto flush=[&]() {
    if(!table.is_null()) { if(!table["rows"].empty()) out["tables"].push_back(table); table=nullptr; }
  };
  for(size_t k=0;k<rows.size();++k) {
    auto cells=rows[k];
    bool empty=true; for(auto &c:cells) if(!c.empty()) empty=false;
    if(empty) { separated=true; continue; }
    // Export-provided metadata is opt-in; no units are guessed from bare values.
    if(cells.size()==1 && cells[0].rfind("#",0)==0) {
      auto pos=cells[0].find(':');
      if(pos==std::string::npos) return fail("Unknown numerical export metadata");
      auto key=trim(cells[0].substr(1,pos-1)), value=trim(cells[0].substr(pos+1));
      if(key=="unit") unit=value;
      else if(key=="metric" || key=="statistic") statistic=value;
      else if(key=="plane") plane=value;
      else return fail("Unknown numerical export metadata");
      continue;
    }
    // A 3-D plane label is a standalone line immediately preceding a TSV header.
    // It can contain commas, so only the actual delimiter splits it.
    if(cells.size()==1 && k+1<rows.size() && rows[k+1].size()>1 && rows[k+1][0].empty()) {
      flush(); plane=cells[0]; continue;
    }
    bool newHeader=table.is_null() || (separated && !cells.empty() && cells[0].empty());
    if(newHeader) {
      flush(); paraver=delimiter=='\t' && !cells.empty() && cells[0].empty();
      if(paraver && cells.back().empty()) cells.pop_back();
      if(cells.size()<2) return fail("Expected labeled numerical header");
      table={{"columns",J::array()},{"rows",J::array()},{"summary_rows",J::array()},
             {"unit",unit},{"statistic",statistic},{"plane",plane},{"source_artifact",source}};
      for(size_t i=1;i<cells.size();i++) {
        if(cells[i].empty()) return fail("Empty numerical column label");
        table["columns"].push_back(cells[i]);
      }
      separated=false; continue;
    }
    if(paraver && cells.back().empty()) cells.pop_back();
    if(cells.size()!=table["columns"].size()+1) return fail("Ragged or ambiguous numerical table");
    bool summary=paraver && separated && summaries.count(cells[0]);
    J values=J::array(), originals=J::array();
    for(size_t i=1;i<cells.size();i++) {
      J n;
      if(!number(cells[i],n)) {
        // Paraver emits -nan for Avg/Max of an empty column. Preserve its
        // spelling without making it a JSON number or invalidating real cells.
        const std::set<std::string> nonfinite={"nan","-nan","NaN","inf","-inf","+inf"};
        if(!summary || !nonfinite.count(cells[i])) return fail("Invalid or nonfinite numerical cell: "+cells[i]);
        n=nullptr;
      }
      values.push_back(n); originals.push_back(cells[i]);
    }
    table[summary?"summary_rows":"rows"].push_back({{"label",cells[0]},{"values",values},{"value_texts",originals}});
    // Summary rows form a block following the blank separator.
    if(!summary) separated=false;
  }
  flush();
  if(!out["tables"].empty()) { out["status"]="parsed"; out["diagnostic"]=""; }
  return out;
}
void finish_numerical(J &view,J n) {
  size_t count=0; J scalar=nullptr;
  for(auto &t:n["tables"]) {
    if(!t.contains("export_unit")) t["export_unit"]=t.value("unit", "");
    t["unit"]=view.value("unit", "").empty()?t["export_unit"]:view["unit"];
  }
  for(auto &t:n["tables"]) for(auto &r:t["rows"]) for(size_t i=0;i<r["values"].size();i++) {
    ++count; scalar={{"value",r["values"][i]},{"unit",view.value("unit",std::string()).empty()?t.value("unit",std::string()):view["unit"].get<std::string>()},
      {"row_label",r["label"]},{"column_label",t["columns"][i]},{"source_artifact",t["source_artifact"]}};
    if(r.contains("value_texts")) scalar["value_text"]=r["value_texts"][i];
  }
  n["scalar"]=(n["status"]=="parsed" && count==1 && n["tables"].size()==1 && view.value("result_mode","auto")!="table")?scalar:J(nullptr);
  if(view.value("result_mode","auto")=="scalar" && n["scalar"].is_null()) throw std::runtime_error("Scalar requires exactly one valid data cell in one result table: "+n["diagnostic"].get<std::string>());
  view["numerical"]=std::move(n);
}
}