#include <algorithm>
#include <cerrno>
#include <chrono>
#include <cmath>
#include <limits>
#include <cstdlib>
#include <ctime>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <map>
#include <openssl/evp.h>
#include <pedri/core.hpp>
#include <pedri/paraver_launcher.hpp>
#include <pedri/cfg_metadata.hpp>
#include <pedri/numerical.hpp>
#include <pedri/legend.hpp>
#include <random>
#include <signal.h>
#include <sqlite3.h>
#include <sstream>
#include <sys/stat.h>
#include <sys/wait.h>
#include <thread>
#include <unistd.h>
namespace pedri {
using J = nlohmann::json;
namespace fs = std::filesystem;
static std::string uid() {
  static std::random_device rd;
  std::ostringstream o;
  for (int i = 0; i < 4; i++)
    o << std::hex << std::setw(8) << std::setfill('0') << rd();
  return o.str();
}
static std::string now() {
  auto t = std::time(nullptr);
  std::ostringstream o;
  o << std::put_time(std::gmtime(&t), "%Y-%m-%dT%H:%M:%SZ");
  return o.str();
}
struct DB {
  sqlite3 *db = nullptr;
  std::string scope;
  J raw_list(const std::string &type) {
    J out = J::array();
    for (auto &row : query("SELECT body FROM records WHERE type=? ORDER BY rowid", {type}))
      out.push_back(J::parse(row[0].get<std::string>()));
    return out;
  }
  J raw_get(const std::string &id, const std::string &type) {
    auto rows = query("SELECT body FROM records WHERE id=? AND type=?", {id,type});
    if (rows.empty()) throw std::runtime_error("Record not found: " + id);
    return J::parse(rows[0][0].get<std::string>());
  }
  void select(const std::string &id) {
    raw_get(id,"analysis"); scope=id;
    query("INSERT INTO settings(key,value) VALUES('active_analysis',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",{id});
  }
  explicit DB(const fs::path &root, bool readonly = false) {
    if (!readonly) fs::create_directories(root);
    if (sqlite3_open_v2((root / "vault.sqlite3").c_str(), &db,
                        readonly ? SQLITE_OPEN_READONLY : SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE,
                        nullptr) != SQLITE_OK) {
      sqlite3_close(db); db=nullptr;
      throw std::runtime_error("Cannot open database");
    }
    sqlite3_busy_timeout(db, 5000);
    try {
      const int version =
          std::stoi(query("PRAGMA user_version")[0][0].get<std::string>());
      if (version > 2)
        throw std::runtime_error("Unsupported future vault schema");
      if (readonly) return;
      exec("PRAGMA foreign_keys=ON; PRAGMA synchronous=FULL;");
      if (version < 2) {
      exec("BEGIN IMMEDIATE");
      // Another opener may have migrated while this connection waited.
      const int locked_version =
          std::stoi(query("PRAGMA user_version")[0][0].get<std::string>());
      if (locked_version > 2)
        throw std::runtime_error("Unsupported future vault schema");
      if (locked_version == 2) {
        exec("COMMIT");
        return;
      }
      exec(
          "CREATE TABLE IF "
          "NOT "
          "EXISTS records(id TEXT PRIMARY KEY,type TEXT NOT NULL,body TEXT NOT "
          "NULL); CREATE TABLE IF NOT EXISTS revisions(seq INTEGER PRIMARY KEY "
          "AUTOINCREMENT,id TEXT NOT NULL,operation TEXT NOT NULL,body TEXT "
          "NOT "
          "NULL,at TEXT NOT NULL); CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);");
      auto rows = query("SELECT id,type,body FROM records ORDER BY rowid");
      auto history = query("SELECT seq,id,body FROM revisions ORDER BY seq");
      if (!rows.empty() || !history.empty()) {
        J analysis = {{"id",uid()},{"type","analysis"},{"title","Imported analysis"},
                      {"notes",""},{"code_name",""},{"programming_model",""},
                      {"execution_environment",""},{"created_at",now()},{"updated_at",now()}};
        std::string aid = analysis["id"]; scope=aid;
        save(analysis,"analysis","create"); select(aid);
        for (auto &row : rows) {
          auto o=J::parse(row[2].get<std::string>());
          o["analysis_id"]=aid; o["type"]=row[1];
          query("UPDATE records SET body=? WHERE id=?",{o.dump(),row[0]});
          if (row[1] == "evidence" && !o.value("recommendations", "").empty()) {
            J r={{"id",uid()},{"title","Imported recommendation"},
                 {"notes",o["recommendations"]},{"evidence_ids",J::array({o["id"]})},
                 {"legacy_evidence_id",o["id"]},{"created_at",now()},{"updated_at",now()}};
            save(r,"recommendation","create");
          }
        }
        for (auto &row : history) {
          auto o=J::parse(row[2].get<std::string>()); o["analysis_id"]=aid;
          std::string kind=o.contains("views") ? "evidence" : o.contains("hint_id") ? "group" : "hint";
          o["type"]=kind;
          query("UPDATE revisions SET body=? WHERE seq=?",{o.dump(),row[0]});
        }
        scope.clear();
      }
      exec("PRAGMA user_version=2; COMMIT");
      }
    } catch (...) {
      try { exec("ROLLBACK"); } catch (...) {}
      sqlite3_close(db);
      db = nullptr;
      throw;
    }
  }
  ~DB() { sqlite3_close(db); }
  void exec(const std::string &s) {
    char *e = nullptr;
    if (sqlite3_exec(db, s.c_str(), nullptr, nullptr, &e) != SQLITE_OK) {
      std::string err = e ? e : "SQLite failure";
      sqlite3_free(e);
      throw std::runtime_error(err);
    }
  }
  J query(const std::string &sql, const std::vector<std::string> &params = {}) {
    sqlite3_stmt *p = nullptr;
    if (sqlite3_prepare_v2(db, sql.c_str(), -1, &p, nullptr) != SQLITE_OK)
      throw std::runtime_error(sqlite3_errmsg(db));
    struct Guard {
      sqlite3_stmt *p;
      ~Guard() { sqlite3_finalize(p); }
    } g{p};
    for (size_t i = 0; i < params.size(); ++i)
      sqlite3_bind_text(p, int(i + 1), params[i].c_str(), -1, SQLITE_TRANSIENT);
    J r = J::array();
    int rc;
    while ((rc = sqlite3_step(p)) == SQLITE_ROW) {
      J row = J::array();
      for (int i = 0; i < sqlite3_column_count(p); i++) {
        const auto *t = sqlite3_column_text(p, i);
        row.push_back(t ? reinterpret_cast<const char *>(t) : "");
      }
      r.push_back(row);
    }
    if (rc != SQLITE_DONE)
      throw std::runtime_error(sqlite3_errmsg(db));
    return r;
  }
  J list(const std::string &type) {
    J r = J::array();
    for (auto &o : raw_list(type))
      if (type == "analysis" || o.value("analysis_id", "") == scope) r.push_back(o);
    return r;
  }
  J get(const std::string &id, const std::string &type) {
    auto o = raw_get(id,type);
    if (type != "analysis" && o.value("analysis_id", "") != scope)
      throw std::runtime_error("Record belongs to another analysis: " + id);
    return o;
  }
  void save(J &o, const std::string &type, const std::string &op) {
    o["type"] = type;
    if (type == "evidence" && !o.contains("leads_to")) o["leads_to"] = J::array();
    if (type != "analysis") {
      if (o.contains("analysis_id") && o["analysis_id"] != scope)
        throw std::runtime_error("Cross-analysis mutation");
      o["analysis_id"] = scope;
    }
    std::string id = o.at("id");
    if (op == "delete")
      query("DELETE FROM records WHERE id=?", {id});
    else
      query("INSERT INTO records VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET "
            "body=excluded.body",
            {id, type, o.dump()});
    query("INSERT INTO revisions(id,operation,body,at) VALUES(?,?,?,?)",
          {id, op, o.dump(), now()});
  }
};
struct Tx {
  DB &db;
  bool done = false;
  explicit Tx(DB &d) : db(d) { db.exec("BEGIN IMMEDIATE"); }
  ~Tx() {
    if (!done)
      try {
        db.exec("ROLLBACK");
      } catch (...) {
      }
  }
  void commit() {
    db.exec("COMMIT");
    done = true;
  }
};
struct Args {
  std::map<std::string, std::string> opt;
  std::vector<std::string> pos;
  explicit Args(const std::vector<std::string> &a) {
    for (size_t i = 0; i < a.size(); i++) {
      if (a[i].rfind("--", 0) == 0) {
        auto k = a[i];
        if (opt.count(k))
          throw std::runtime_error("Duplicate option: " + k);
        if (k == "--json") {
          opt.emplace(k, "");
          continue;
        }
        if (i + 1 == a.size())
          throw std::runtime_error("Missing option value: " + k);
        opt.emplace(k, a[++i]);
      } else
        pos.push_back(a[i]);
    }
    validate();
  }
  void validate() const {
    if (pos.empty())
      throw std::runtime_error("Command required");
    using Spec = std::pair<size_t, std::vector<std::string>>;
    static const std::map<std::string, Spec> commands = {
        {"init", {1, {}}},
        {"analysis", {2, {"title", "code-name", "programming-model", "execution-environment", "notes"}}},
        {"recommendation", {2, {"title", "notes", "evidences"}}},
        {"hint", {2, {"title", "justification"}}},
        {"group", {2, {"title", "hint", "hint-id"}}},
        {"capture", {1, {"title", "trace", "cfg", "artifact", "kind", "hint",
                         "hint-id", "group-id", "group", "evidence", "notes", "recommendations", "tags", "data", "result", "label", "unit", "metric", "presentation", "legend"}}},
        {"create", {1, {"title", "hint", "group", "notes", "recommendations", "tags"}}},
        {"list", {1, {"type"}}},
        {"show", {2, {"type"}}},
        {"search", {2, {"min-value", "max-value", "unit"}}},
        {"compare", {2, {}}},
        {"edit-view", {2, {"label", "unit", "metric", "presentation"}}},
        {"edit", {2, {"type", "title", "notes", "recommendations", "tags", "justification", "code-name", "programming-model", "execution-environment", "evidences"}}},
        {"delete", {2, {"type"}}},
        {"history", {2, {"type"}}},
        {"verify", {1, {}}},
        {"export", {1, {"output"}}},
        {"open", {2, {"view", "paraver"}}},
        {"regenerate", {2, {"paramedir", "timeout"}}},
        {"relink", {2, {"trace"}}},
        {"move", {2, {"group", "hint"}}},
        {"link", {2, {"to"}}},
        {"unlink", {2, {"to"}}},
        {"remove-view", {2, {}}}};
    auto spec = commands.find(pos[0]);
    if (spec == commands.end())
      throw std::runtime_error("Unknown command: " + pos[0]);
    if (pos.size() != spec->second.first && !(pos[0] == "analysis" && pos.size() == 3 && pos[1] == "use"))
      throw std::runtime_error("Wrong positional arguments for " + pos[0]);
    if ((pos[0] == "hint" || pos[0] == "group") && pos[1] != "create")
      throw std::runtime_error("Expected create");
    if (pos[0] == "move") need("group");
    if (pos[0] == "link" || pos[0] == "unlink") need("to");
    for (const auto &key : {"hint", "group"}) {
      std::string legacy = std::string("--") + key, strict = legacy + "-id";
      if (opt.count(strict)) {
        need(std::string(key) + "-id");
        if (opt.count(legacy)) throw std::runtime_error("Conflicting options: " + legacy + " and " + strict);
      }
    }
    for (const auto &option : opt) {
      if (option.first == "--vault" || option.first == "--json" || (option.first == "--analysis" && pos[0] != "init"))
        continue;
      auto &allowed = spec->second.second;
      if (std::find(allowed.begin(), allowed.end(), option.first.substr(2)) == allowed.end())
        throw std::runtime_error("Unknown or incompatible option for " + pos[0] + ": " + option.first);
    }
  }
  std::string val(const std::string &k, const std::string &def = "") const {
    auto i = opt.find("--" + k);
    return i == opt.end() ? def : i->second;
  }
  std::string need(const std::string &k) const {
    auto s = val(k);
    if (s.empty())
      throw std::runtime_error("Required --" + k);
    return s;
  }
  std::string id() const {
    if (pos.size() < 2)
      throw std::runtime_error("Record ID required");
    return pos[1];
  }
};
static long double finite_number(const std::string &s) {
  size_t end = 0;
  long double value;
  try { value = std::stold(s, &end); }
  catch (...) { throw std::runtime_error("Invalid finite numerical bound: " + s); }
  if (end != s.size() || !std::isfinite(value))
    throw std::runtime_error("Invalid finite numerical bound: " + s);
  return value;
}
static J comparison_row(const J &v) {
  J n = v.value("numerical", J::object());
  J scalar = n.value("scalar", J(nullptr));
  std::string label = v.value("label", "");
  if (label.empty()) label = fs::path(v.at("trace").at("path").get<std::string>()).filename().string();
  std::string metric = v.value("metric", "");
  if (metric.empty() && n.contains("tables") && n["tables"].size() == 1)
    metric = n["tables"][0].value("statistic", "");
  J r = {{"view_id", v["id"]}, {"label", label}, {"trace", v["trace"]["path"]},
         {"value", nullptr}, {"unit", v.value("unit", "")}, {"metric", metric},
         {"status", n.value("status", "missing")},
         {"diagnostic", n.value("diagnostic", "No structured numerical data")}};
  if (!scalar.is_null()) {
    r["value"] = scalar["value"]; r["unit"] = scalar.value("unit", "");
    r["status"] = "parsed"; r["diagnostic"] = "";
    if (scalar.contains("value_text")) r["value_text"] = scalar["value_text"];
    r["source_artifact"] = scalar["source_artifact"];
  } else if (r["status"] == "parsed") {
    r["status"] = "table"; r["diagnostic"] = "Result is a table, not a scalar";
  }
  return r;
}
static J base(const std::string &title) {
  return {{"id", uid()},
          {"title", title},
          {"created_at", now()},
          {"updated_at", now()}};
}
static J parent(DB &db, const std::string &type, const std::string &value,
                const std::string &hint = "", bool create = true) {
  auto ids=db.query("SELECT type,body FROM records WHERE id=?",{value});
  if (!ids.empty()) {
    if (ids[0][0] != type) throw std::runtime_error("Parent ID has wrong type");
    auto o=db.get(value,type);
    for (const auto &other : db.list(type))
      if (other.at("id") != o.at("id") && other.at("title") == value && (type != "group" || other.at("hint_id") == hint))
        throw std::runtime_error("Ambiguous parent ID/title: " + value);
    if (type == "group" && o.at("hint_id") != hint) throw std::runtime_error("Group belongs to another hint");
    return o;
  }
  J matches=J::array();
  for (auto &o : db.list(type))
    if (o["title"] == value && (type != "group" || o["hint_id"] == hint)) matches.push_back(o);
  if (matches.size() > 1) throw std::runtime_error("Ambiguous parent title: " + value);
  if (!matches.empty()) return matches[0];
  if (!create) throw std::runtime_error("Destination not found: " + value);
  J o = base(value);
  if (type == "hint")
    o["justification"] = "";
  else
    o["hint_id"] = hint;
  db.save(o, type, "create");
  return o;
}
static J evidence_group(DB &db, const Args &a) {
  if (a.opt.count("--group-id")) {
    auto g = db.get(a.need("group-id"),"group");
    auto h = db.get(g.at("hint_id"),"hint");
    if (a.opt.count("--hint-id") && db.get(a.need("hint-id"),"hint").at("id") != h.at("id"))
      throw std::runtime_error("Group belongs to another hint");
    if (a.opt.count("--hint") && parent(db,"hint",a.need("hint"),"",false).at("id") != h.at("id"))
      throw std::runtime_error("Group belongs to another hint");
    return g;
  }
  if (!a.opt.count("--hint") && !a.opt.count("--hint-id") && a.opt.count("--group")) {
    auto rows=db.query("SELECT type FROM records WHERE id=?",{a.val("group")});
    if (!rows.empty()) {
      if (rows[0][0] != "group") throw std::runtime_error("Parent ID has wrong type");
      auto g=db.get(a.val("group"),"group");
      db.get(g.at("hint_id"),"hint");
      return parent(db,"group",a.val("group"),g.at("hint_id"));
    }
  }
  auto h=a.opt.count("--hint-id") ? db.get(a.need("hint-id"),"hint") : parent(db,"hint",a.val("hint","Unsorted"));
  return parent(db,"group",a.val("group","Ungrouped"),h["id"]);
}
static J tags(const std::string &s) {
  J r = J::array();
  std::istringstream in(s);
  std::string t;
  while (std::getline(in, t, ','))
    if (!t.empty())
      r.push_back(t);
  return r;
}
static J evidence_links(DB &db, const std::string &text) {
  J out = J::array(); std::istringstream in(text); std::string id;
  if (text.empty() || text.back() == ',') throw std::runtime_error("At least one evidence required");
  while (std::getline(in,id,',')) {
    if (id.empty() || std::find(out.begin(),out.end(),id) != out.end())
      throw std::runtime_error("Evidence IDs must be nonempty and unique");
    db.get(id,"evidence"); out.push_back(id);
  }
  return out;
}
// Keep evidence.recommendations as a read-compatible mirror; conclusions live
// in independently versioned recommendation records linked by evidence_ids.
static void legacy_recommendation(DB &db, const J &e, const std::string &text) {
  J o; bool exists=false;
  for (auto &r : db.list("recommendation"))
    if (r.value("legacy_evidence_id", "") == e.at("id")) { o=r; exists=true; break; }
  if (text.empty()) {
    if (exists) db.save(o,"recommendation","delete");
    return;
  }
  if (!exists) { o=base("Imported recommendation"); o["legacy_evidence_id"]=e.at("id"); }
  o["notes"]=text; o["evidence_ids"]=J::array({e.at("id")}); o["updated_at"]=now();
  db.save(o,"recommendation",exists ? "edit" : "create");
}
static std::string hash_file(const fs::path &p) {
  std::ifstream in(p, std::ios::binary);
  if (!in)
    throw std::runtime_error("Cannot read file: " + p.string());
  auto *ctx = EVP_MD_CTX_new();
  if (!ctx)
    throw std::runtime_error("Digest allocation failed");
  struct Guard {
    EVP_MD_CTX *p;
    ~Guard() { EVP_MD_CTX_free(p); }
  } g{ctx};
  EVP_DigestInit_ex(ctx, EVP_sha256(), nullptr);
  char buf[65536];
  while (in) {
    in.read(buf, sizeof(buf));
    EVP_DigestUpdate(ctx, buf, size_t(in.gcount()));
  }
  if (!in.eof())
    throw std::runtime_error("File read failed");
  unsigned char digest[32];
  unsigned int n = 0;
  EVP_DigestFinal_ex(ctx, digest, &n);
  std::ostringstream o;
  for (unsigned int i = 0; i < n; i++)
    o << std::hex << std::setw(2) << std::setfill('0') << int(digest[i]);
  return o.str();
}
static J trace_ref(const fs::path &p) {
  auto abs = fs::absolute(p).lexically_normal();
  struct stat s{};
  if (::stat(abs.c_str(), &s) != 0 || !S_ISREG(s.st_mode))
    throw std::runtime_error("Trace not a readable regular file: " +
                             abs.string());
  return {{"path", abs.string()},
          {"size", s.st_size},
          {"mtime", s.st_mtime},
          {"mtime_ns", s.st_mtim.tv_nsec}};
}
struct Objects {
  fs::path root, dir;
  bool keep = false;
  explicit Objects(const fs::path &r) : root(r), dir(r / "objects" / uid()) {
    if (fs::is_symlink(r / "objects"))
      throw std::runtime_error("Unsafe objects directory symlink");
    fs::create_directories(dir);
  }
  ~Objects() {
    if (!keep) {
      std::error_code ec;
      fs::remove_all(dir, ec);
    }
  }
  J import(const fs::path &p) {
    if (!fs::is_regular_file(p))
      throw std::runtime_error("Input not regular file: " + p.string());
    auto name = p.filename().string();
    if (name.empty() || name == "." || name == "..")
      throw std::runtime_error("Invalid filename");
    auto dest = dir / (uid() + "-" + name);
    fs::copy_file(p, dest);
    return {{"path", fs::relative(dest, root).generic_string()},
            {"size", fs::file_size(dest)},
            {"hash", hash_file(dest)}};
  }
};
static fs::path managed(const fs::path &root, const std::string &name) {
  fs::path rel(name);
  if (rel.empty() || rel.is_absolute() || *rel.begin() != "objects")
    throw std::runtime_error("Unsafe managed path: " + name);
  for (const auto &part : rel)
    if (part == "..")
      throw std::runtime_error("Unsafe managed path: " + name);
  auto base = fs::weakly_canonical(root);
  auto target = fs::weakly_canonical(root / rel);
  auto r = target.lexically_relative(base);
  if (r.empty() || r.is_absolute() || *r.begin() == "..")
    throw std::runtime_error("Unsafe managed symlink: " + name);
  return target;
}
static void check_file(const fs::path &root, const J &f) {
  auto p = managed(root, f.at("path"));
  if (!fs::is_regular_file(p))
    throw std::runtime_error("Missing managed file: " + p.string());
  if (fs::file_size(p) != f.at("size").get<uintmax_t>() ||
      hash_file(p) != f.at("hash").get<std::string>())
    throw std::runtime_error("Managed file checksum mismatch: " + p.string());
}
struct Stage {
  fs::path path;
  explicit Stage(const fs::path &root) : path(root / "staging" / uid()) {
    if (fs::is_symlink(root / "staging"))
      throw std::runtime_error("Unsafe staging directory symlink");
    fs::create_directories(path);
  }
  ~Stage() {
    std::error_code ec;
    fs::remove_all(path, ec);
  }
};
static volatile sig_atomic_t regeneration_cancelled = 0;
static void cancel_regeneration(int) { regeneration_cancelled = 1; }
static void check_cancellation() {
  if (regeneration_cancelled)
    throw std::runtime_error("Regeneration cancelled");
}
struct RegenerationSignals {
  struct sigaction old_term{}, old_int{};
  RegenerationSignals() {
    regeneration_cancelled = 0;
    struct sigaction action{};
    action.sa_handler = cancel_regeneration;
    ::sigemptyset(&action.sa_mask);
    if (::sigaction(SIGTERM, &action, &old_term) != 0)
      throw std::runtime_error("Cannot install cancellation handler");
    if (::sigaction(SIGINT, &action, &old_int) != 0) {
      ::sigaction(SIGTERM, &old_term, nullptr);
      throw std::runtime_error("Cannot install cancellation handler");
    }
  }
  ~RegenerationSignals() {
    ::sigaction(SIGINT, &old_int, nullptr);
    ::sigaction(SIGTERM, &old_term, nullptr);
    regeneration_cancelled = 0;
  }
};
struct ProcessResult {
  int status;
  std::string log;
};
static ProcessResult process(const std::vector<std::string> &args,
                             const fs::path &cwd, const std::string &logfile,
                             int timeout) {
  check_cancellation();
  std::vector<char *> av;
  for (auto &s : args)
    av.push_back(const_cast<char *>(s.c_str()));
  av.push_back(nullptr);
  auto logpath = cwd / logfile;
  int fd = ::open(logpath.c_str(), O_CREAT | O_TRUNC | O_WRONLY, 0600);
  if (fd < 0)
    throw std::runtime_error("Cannot create process log");
  pid_t child = ::fork();
  if (child < 0) {
    ::close(fd);
    throw std::runtime_error("Cannot fork");
  }
  if (child == 0) {
    ::setpgid(0, 0);
    if (::chdir(cwd.c_str()) != 0)
      _exit(126);
    ::dup2(fd, STDOUT_FILENO);
    ::dup2(fd, STDERR_FILENO);
    ::close(fd);
    int input = ::open("/dev/null", O_RDONLY);
    if (input >= 0) {
      ::dup2(input, STDIN_FILENO);
      ::close(input);
    }
    ::execvp(av[0], av.data());
    _exit(127);
  }
  ::close(fd);
  ::setpgid(child, child);
  struct ChildGuard {
    pid_t child;
    bool reaped = false;
    ~ChildGuard() {
      if (!reaped) {
        ::kill(-child, SIGKILL);
        // Also cover cancellation before the child establishes its group.
        ::kill(child, SIGKILL);
        while (::waitpid(child, nullptr, 0) < 0 && errno == EINTR) {}
      }
    }
  } child_guard{child};
  auto deadline =
      std::chrono::steady_clock::now() + std::chrono::seconds(timeout);
  int status = 0;
  for (;;) {
    check_cancellation();
    auto r = ::waitpid(child, &status, WNOHANG);
    if (r == child) {
      child_guard.reaped = true;
      break;
    }
    if (r < 0 && errno != EINTR)
      throw std::runtime_error("Cannot wait for subprocess");
    if (std::chrono::steady_clock::now() > deadline)
      throw std::runtime_error("paramedir timed out");
    std::this_thread::sleep_for(std::chrono::milliseconds(10));
  }
  check_cancellation();
  std::ifstream log(logpath);
  std::string text(65536, '\0');
  log.read(text.data(), std::streamsize(text.size()));
  text.resize(size_t(log.gcount()));
  return {WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status),
          text};
}
static void check_export_target(const fs::path &root, const fs::path &output) {
  auto inside = [](const fs::path &path, const fs::path &base) {
    auto relative = path.lexically_relative(base);
    return !relative.is_absolute() && !relative.empty() && *relative.begin() != "..";
  };
  auto absolute = fs::absolute(output).lexically_normal();
  if (inside(absolute, fs::absolute(root).lexically_normal()) ||
      inside(fs::weakly_canonical(absolute), fs::weakly_canonical(root)))
    throw std::runtime_error("Export output must be outside the vault");
  // Inode identity also protects hard links, including objects retained only
  // by revisions. Do not follow directory symlinks while walking the vault.
  if (fs::exists(absolute) && fs::exists(root))
    for (const auto &entry : fs::recursive_directory_iterator(root))
      if (entry.is_regular_file() && fs::equivalent(absolute, entry.path()))
        throw std::runtime_error("Export output aliases a vault file");
}
static void write_export(const fs::path &root, const fs::path &output,
                         const std::string &text) {
  check_export_target(root, output);
  auto target = fs::canonical(fs::absolute(output).parent_path()) / output.filename();
  auto temporary = target.parent_path() / (".pedri-export-" + uid());
  int fd = ::open(temporary.c_str(), O_WRONLY | O_CREAT | O_EXCL, 0600);
  if (fd < 0)
    throw std::runtime_error("Cannot create temporary export");
  struct Guard {
    fs::path path;
    int fd;
    ~Guard() {
      if (fd >= 0)
        ::close(fd);
      std::error_code ec;
      fs::remove(path, ec);
    }
  } guard{temporary, fd};
  size_t offset = 0;
  while (offset < text.size()) {
    auto n = ::write(fd, text.data() + offset, text.size() - offset);
    if (n < 0 && errno == EINTR)
      continue;
    if (n <= 0)
      throw std::runtime_error("Cannot write export");
    offset += size_t(n);
  }
  if (::fsync(fd) != 0)
    throw std::runtime_error("Cannot sync export");
  int closed = ::close(fd);
  guard.fd = -1;
  if (closed != 0)
    throw std::runtime_error("Cannot close export");
  check_export_target(root, target);
  fs::rename(temporary, target);
}
static J missing_numerical(const std::string &status, const std::string &diagnostic) {
  return {{"status", status}, {"diagnostic", diagnostic}, {"tables", J::array()}, {"scalar", nullptr}};
}
static J parse_view_data(const fs::path &root, const J &view, const J &artifact) {
  if (view.value("kind", "timeline") != "histogram")
    return missing_numerical("unsupported", "Timeline and legend exports are not histogram tables");
  auto n = parse_numerical(managed(root, artifact["path"]), artifact["path"]);
  // Histogram text exports do not embed statistic/units. The saved CFG is a
  // reliable statistic source, but a statistic name is not a physical unit.
  std::ifstream cfg(managed(root, view["cfg"]["path"]));
  std::string line, statistic;
  while (std::getline(cfg, line)) {
    const std::string key = "Analyzer2D.Statistic:";
    if (line.rfind(key, 0) == 0) {
      auto start = line.find_first_not_of(" \t", key.size());
      if (start != std::string::npos) statistic = line.substr(start);
    }
  }
  for (auto &t : n["tables"]) if (t.value("statistic", "").empty()) t["statistic"] = statistic;
  return n;
}
// Metadata is a response-only read model. Never pass decorated objects to DB::save.
static void decorate_cfg_metadata(const fs::path &root, J &value) {
  if (value.is_array()) {
    for (auto &item : value) decorate_cfg_metadata(root, item);
    return;
  }
  if (!value.is_object()) return;
  // Legacy snapshots remain untouched on disk, but share today's response shape.
  if (value.contains("type") && value["type"] == "evidence" && !value.contains("leads_to"))
    value["leads_to"] = J::array();
  const bool view = value.contains("id") && value["id"].is_string() &&
      value.contains("kind") && value["kind"].is_string() &&
      value.contains("cfg") && value["cfg"].is_object() &&
      value.contains("trace") && value["trace"].is_object() &&
      value.contains("artifacts") && value["artifacts"].is_array();
  if (view) {
    J legend = {{"status", "missing"}, {"legends", J::array()},
                {"diagnostic", "No structured legend artifact was captured"}};
    try {
      const J *source = nullptr;
      for (const auto &artifact : value.at("artifacts")) {
        if (!artifact.is_object() || artifact.value("role", J(nullptr)) != "legend") continue;
        if (source) throw std::runtime_error("Multiple legend artifacts are ambiguous");
        source = &artifact;
      }
      if (source) {
        legend["source_artifact"] = *source;
        auto path = managed(root, source->at("path"));
        if (!fs::is_regular_file(path))
          throw std::runtime_error("Legend is not a regular managed file");
        if (fs::file_size(path) > 4 * 1024 * 1024)
          throw std::runtime_error("Legend exceeds 4 MiB size limit");
        check_file(root, *source);
        legend["legends"] = parse_legend(path);
        legend["status"] = "available";
        legend["diagnostic"] = "";
      }
    } catch (const std::exception &ex) {
      legend["status"] = "unavailable";
      legend["legends"] = J::array();
      legend["diagnostic"] = ex.what();
    }
    value["legend"] = std::move(legend);
    // Discard any manually injected/stale derived payload, including on failure.
    J metadata;
    const auto &cfg = value.at("cfg");
    try {
      auto path = managed(root, cfg.at("path").get<std::string>());
      if (!fs::is_regular_file(path))
        throw std::runtime_error("CFG is not a regular managed file");
      if (fs::file_size(path) > 16 * 1024 * 1024)
        throw std::runtime_error("CFG exceeds metadata size limit");
      check_file(root, cfg);
      const auto &trace = value.at("trace");
      metadata = parse_cfg_metadata(path, trace.at("path").get<std::string>(),
                                    value.at("kind").get<std::string>(), trace);
    } catch (const std::exception &ex) {
      metadata = {{"parser_version", 1}, {"status", "unavailable"},
                  {"diagnostics", J::array({ex.what()})},
                  {"summary", J::object()}, {"windows", J::array()},
                  {"histograms", J::array()}};
    }
    // Descriptor identity is authoritative, not a parser-provided source path.
    metadata["source_cfg_hash"] = cfg.value("hash", J(nullptr));
    metadata["source_cfg_path"] = cfg.value("path", J(nullptr));
    value["cfg_metadata"] = std::move(metadata);
    return;
  }
  for (auto &item : value.items())
    if (item.key() != "cfg_metadata" && item.key() != "legend") decorate_cfg_metadata(root, item.value());
}
static J run_command(const Args &a, const fs::path &root) {
  std::string cmd = a.pos[0], type = a.val("type", "evidence");
  if (a.opt.count("--presentation") && a.val("presentation") != "table" && a.val("presentation") != "histogram")
    throw std::runtime_error("Presentation must be table or histogram");
  if (cmd == "capture" && a.val("result") == "scalar" && a.opt.count("--presentation"))
    throw std::runtime_error("Scalar capture cannot specify matrix presentation");
  if (cmd == "capture" &&
      (a.val("result") == "table" || (a.opt.count("--data") && a.val("result", "auto") != "scalar")) &&
      !a.opt.count("--presentation"))
    throw std::runtime_error("Numerical matrix capture requires explicit --presentation table|histogram");
  if (cmd == "export" && !a.val("output").empty())
    check_export_target(root, a.val("output"));
  long double minimum = -std::numeric_limits<long double>::infinity();
  long double maximum = std::numeric_limits<long double>::infinity();
  if (a.opt.count("--min-value")) minimum = finite_number(a.val("min-value"));
  if (a.opt.count("--max-value")) maximum = finite_number(a.val("max-value"));
  if (minimum > maximum) throw std::runtime_error("Minimum exceeds maximum");
  if (a.opt.count("--analysis")) {
    DB check(root,true); check.raw_get(a.need("analysis"),"analysis");
  }
  if (cmd == "open") {
    DB read(root, true);
    read.scope = a.val("analysis");
    if (read.scope.empty()) {
      auto active=read.query("SELECT value FROM settings WHERE key='active_analysis'");
      if (!active.empty()) read.scope=active[0][0].get<std::string>();
    }
    auto e=read.get(a.id(),"evidence");
    auto directory=root / "launches" / uid();
    std::string executable;
    if (a.opt.count("--paraver")) executable=a.need("paraver");
    else if (const char* env=std::getenv("PEDRI_PARAVER")) executable=env;
    else if (const char* legacy=std::getenv("PA_VAULT_PARAVER")) executable=legacy;
    else if (::access(PEDRI_PARAVER_LAUNCHER,X_OK)==0 && ::access(PEDRI_PARAVER_CUSTOM_BINARY,X_OK)==0)
      executable=PEDRI_PARAVER_LAUNCHER;
    else executable=PEDRI_PARAVER_FALLBACK;
    if (executable.empty()) throw std::runtime_error("Empty Paraver executable");
    if (executable.find('/') != std::string::npos) executable=fs::absolute(executable).lexically_normal().string();
    std::vector<std::string> argv{executable};
    J ids=J::array();
    size_t index=0;
    std::vector<std::string> traces;
    J selected=J::array();
    for (const auto& view:e.at("views"))
      if (!a.opt.count("--view") || view.at("id") == a.val("view")) {
        selected.push_back(view);
        std::string trace=view["trace"]["path"];
        if (std::find(traces.begin(),traces.end(),trace)==traces.end()) traces.push_back(trace);
      }
    if (selected.empty())
      throw std::runtime_error(a.opt.count("--view") ? "View does not belong to this evidence within analysis" : "Evidence has no views");
    for (const auto& view:selected) {
      check_file(root,view.at("cfg"));
      try {
        if (trace_ref(view.at("trace").at("path")) != view.at("trace"))
          throw std::runtime_error("Stored trace identity differs");
      } catch (const std::exception& ex) {
        throw std::runtime_error(std::string("Trace missing or changed; relink explicitly before opening: ")+ex.what());
      }
    }
    auto launch_base=root / "launches";
    if (::mkdir(launch_base.c_str(),0700) != 0 && errno != EEXIST)
      throw std::runtime_error("Cannot create launches directory");
    int base_fd=::open(launch_base.c_str(),O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    if (base_fd < 0) throw std::runtime_error("Unsafe launches directory (symlink or not a directory)");
    int made=::mkdirat(base_fd,directory.filename().c_str(),0700);
    ::close(base_fd);
    if (made != 0) throw std::runtime_error("Cannot create exclusive launch directory");
    for (const auto& trace:traces) {
      argv.push_back(trace);
      for (const auto& view:selected) if (view["trace"]["path"] == trace) {
        auto cfg=directory / (std::to_string(index++)+".cfg");
        fs::copy_file(managed(root,view["cfg"]["path"]),cfg);
        if (fs::file_size(cfg) != view["cfg"]["size"].get<uintmax_t>() || hash_file(cfg) != view["cfg"]["hash"].get<std::string>())
          throw std::runtime_error("CFG changed during launch staging");
        fs::permissions(cfg,fs::perms::owner_read,fs::perm_options::replace);
        argv.push_back(cfg.string()); ids.push_back(view["id"]);
      }
    }
    auto out=launch_paraver(argv,directory);
    out["evidence_id"]=a.id(); out["view_ids"]=ids; return out;
  }
  DB db(root);
  if (type != "hint" && type != "group" && type != "evidence" && type != "analysis" && type != "recommendation")
    throw std::runtime_error("Invalid record type");
  if (cmd == "init")
    return {{"vault", root.string()}, {"schema_version", 2}};
  if (a.opt.count("--analysis")) {
    db.raw_get(a.need("analysis"), "analysis"); db.scope = a.val("analysis");
  }
  if (cmd == "list" && type == "analysis") return db.raw_list("analysis");
  if (cmd == "analysis" && a.pos[1] == "create") {
    Tx tx(db); auto o = base(a.need("title"));
    o["notes"] = a.val("notes");
    o["code_name"] = a.val("code-name");
    o["programming_model"] = a.val("programming-model");
    o["execution_environment"] = a.val("execution-environment");
    db.save(o,"analysis","create"); db.select(o["id"]); tx.commit(); return o;
  }
  if (cmd == "analysis" && a.pos[1] == "use") {
    if (a.pos.size() != 3) throw std::runtime_error("Analysis ID required");
    db.select(a.pos[2]); return db.get(a.pos[2],"analysis");
  }
  if (db.scope.empty()) {
    auto active = db.query("SELECT value FROM settings WHERE key='active_analysis'");
    if (!active.empty()) {
      db.scope = active[0][0].get<std::string>(); db.raw_get(db.scope,"analysis");
    } else {
      if (cmd == "move" || cmd == "link" || cmd == "unlink")
        throw std::runtime_error("Operation requires an existing analysis");
      Tx tx(db);
      active = db.query("SELECT value FROM settings WHERE key='active_analysis'");
      if (!active.empty()) {
        db.scope = active[0][0].get<std::string>(); db.raw_get(db.scope,"analysis");
      } else {
        auto o = base("Default analysis");
        o["notes"]=""; o["code_name"]=""; o["programming_model"]=""; o["execution_environment"]="";
        db.save(o,"analysis","create"); db.select(o["id"]);
      }
      tx.commit();
    }
  }
  if (cmd == "analysis") {
    if (a.pos[1] != "current") throw std::runtime_error("Unknown analysis operation");
    return db.get(db.scope,"analysis");
  }
  if (cmd == "recommendation") {
    if (a.pos[1] != "create") throw std::runtime_error("Expected create");
    Tx tx(db); auto o = base(a.need("title"));
    o["notes"] = a.val("notes"); o["evidence_ids"] = evidence_links(db,a.need("evidences"));
    db.save(o,"recommendation","create"); tx.commit(); return o;
  }
  if (cmd == "hint" || cmd == "group") {
    if (a.pos.size() != 2 || a.pos[1] != "create")
      throw std::runtime_error("Expected create");
    Tx tx(db);
    J o = base(a.need("title"));
    if (cmd == "hint")
      o["justification"] = a.val("justification");
    else
      o["hint_id"] = (a.opt.count("--hint-id") ? db.get(a.need("hint-id"),"hint") : parent(db, "hint", a.val("hint", "Unsorted")))["id"];
    db.save(o, cmd, "create");
    tx.commit();
    return o;
  }
  if (cmd == "capture") {
    auto title = a.need("title");
    auto trace = trace_ref(a.need("trace"));
    auto kind = a.val("kind", "timeline");
    if (kind != "timeline" && kind != "histogram")
      throw std::runtime_error("Invalid view kind");
    Tx tx(db);
    J e;
    if (!a.val("evidence").empty()) {
      e = db.get(a.val("evidence"), "evidence");
      if (a.opt.count("--hint") || a.opt.count("--group") || a.opt.count("--hint-id") || a.opt.count("--group-id")) {
        auto g = db.get(e.at("group_id"), "group");
        auto h = db.get(g.at("hint_id"), "hint");
        if (a.opt.count("--hint-id") && db.get(a.need("hint-id"),"hint").at("id") != h.at("id"))
          throw std::runtime_error("Evidence belongs to another hint");
        if (a.opt.count("--group-id") && db.get(a.need("group-id"),"group").at("id") != g.at("id"))
          throw std::runtime_error("Evidence belongs to another group");
        if (a.opt.count("--hint") && parent(db,"hint",a.need("hint"),"",false).at("id") != h.at("id"))
          throw std::runtime_error("Evidence belongs to another hint");
        if (a.opt.count("--group") && parent(db,"group",a.need("group"),h.at("id"),false).at("id") != g.at("id"))
          throw std::runtime_error("Evidence belongs to another group");
      }
    } else {
      auto g = evidence_group(db,a);
      e = base(title);
      e["group_id"] = g["id"];
      e["notes"] = a.val("notes");
      e["recommendations"] = a.val("recommendations");
      e["tags"] = tags(a.val("tags"));
      e["views"] = J::array();
    }
    Objects files(root);
    J view = {{"id", uid()},
              {"kind", kind},
              {"trace", trace},
              {"cfg", files.import(a.need("cfg"))},
              {"artifacts", J::array()},
              {"provenance", {{"operation", "import"}, {"at", now()}}}};
    if (!a.val("artifact").empty())
      view["artifacts"].push_back(files.import(a.val("artifact")));
    if (a.opt.count("--legend")) {
      if (!fs::is_regular_file(a.need("legend")) || fs::file_size(a.need("legend")) > 4 * 1024 * 1024)
        throw std::runtime_error("Legend input must be a regular file within the 4 MiB size limit");
      auto f = files.import(a.need("legend"));
      parse_legend(managed(root, f.at("path")));
      f["role"] = "legend";
      view["artifacts"].push_back(std::move(f));
    }
    view["result_mode"] = a.val("result", "auto");
    if (view["result_mode"] != "auto" && view["result_mode"] != "table" && view["result_mode"] != "scalar")
      throw std::runtime_error("Invalid result mode");
    if (a.opt.count("--presentation")) view["result_mode"] = "table";
    for (auto key : {"label", "unit", "metric", "presentation"})
      if (a.opt.count(std::string("--") + key)) view[key] = a.val(key);
    if (!a.val("data").empty()) {
      auto f = files.import(a.val("data"));
      f["role"] = "numerical";
      view["artifacts"].push_back(f);
      finish_numerical(view, parse_view_data(root, view, f));
    } else view["numerical"] = missing_numerical("missing", "No numerical export yet; regenerate to compute requested result");
    if (a.opt.count("--recommendations")) e["recommendations"] = a.val("recommendations");
    e["views"].push_back(view);
    e["updated_at"] = now();
    db.save(e, "evidence",
            a.val("evidence").empty() ? "create" : "append-view");
    if (a.opt.count("--recommendations")) legacy_recommendation(db,e,a.val("recommendations"));
    tx.commit();
    files.keep = true;
    return e;
  }
  if (cmd == "create") {
    Tx tx(db);
    auto g = evidence_group(db,a);
    auto e = base(a.need("title"));
    e["group_id"] = g["id"];
    e["notes"] = a.val("notes");
    e["recommendations"] = a.val("recommendations");
    e["tags"] = tags(a.val("tags"));
    e["views"] = J::array();
    db.save(e, "evidence", "create");
    if (a.opt.count("--recommendations")) legacy_recommendation(db,e,a.val("recommendations"));
    tx.commit();
    return e;
  }
  if (cmd == "link" || cmd == "unlink") {
    Tx tx(db);
    auto e = db.get(a.id(), "evidence");
    auto target = db.get(a.need("to"), "evidence");
    if (e.at("id") == target.at("id"))
      throw std::runtime_error("Evidence cannot link to itself");
    auto links = e.value("leads_to", J::array());
    auto found = std::find(links.begin(), links.end(), target.at("id"));
    if ((cmd == "link" && found != links.end()) ||
        (cmd == "unlink" && found == links.end())) {
      tx.commit();
      return e;
    }
    if (cmd == "link") links.push_back(target.at("id"));
    else links.erase(found);
    e["leads_to"] = links;
    e["updated_at"] = now();
    db.save(e, "evidence", cmd);
    tx.commit();
    return e;
  }
  if (cmd == "move") {
    Tx tx(db);
    auto e = db.get(a.id(), "evidence");
    auto g = db.get(a.need("group"), "group");
    auto h = db.get(g.at("hint_id"), "hint");
    if (a.opt.count("--hint")) {
      auto requested_hint = db.get(a.need("hint"), "hint");
      if (requested_hint.at("id") != h.at("id"))
        throw std::runtime_error("Group belongs to another hint");
    }
    if (e.at("group_id") == g.at("id")) {
      tx.commit();
      return e;
    }
    e["group_id"] = g["id"];
    e["updated_at"] = now();
    db.save(e, "evidence", "move");
    tx.commit();
    return e;
  }
  if (cmd == "remove-view") {
    Tx tx(db);
    for (auto e : db.list("evidence"))
      for (size_t i = 0; i < e["views"].size(); i++)
        if (e["views"][i]["id"] == a.id()) {
          e["views"].erase(i);
          e["updated_at"] = now();
          db.save(e, "evidence", "remove-view");
          tx.commit();
          return e;
        }
    throw std::runtime_error("View not found");
  }
  if (cmd == "edit-view") {
    Tx tx(db);
    for (auto e : db.list("evidence"))
      for (auto &v : e["views"])
        if (v["id"] == a.id()) {
          for (auto key : {"label", "unit", "metric", "presentation"})
            if (a.opt.count(std::string("--") + key)) v[key] = a.val(key);
          if (a.opt.count("--presentation")) v["result_mode"] = "table";
          if (v.contains("numerical") && v["numerical"].value("status", "missing") != "missing") finish_numerical(v, v["numerical"]);
          e["updated_at"] = now();
          db.save(e, "evidence", "edit-view"); tx.commit(); return e;
        }
    throw std::runtime_error("View not found");
  }
  if (cmd == "compare") {
    auto e = db.get(a.id(), "evidence");
    J out = {{"evidence_id", a.id()}, {"comparable", true}, {"issues", J::array()}, {"rows", J::array()}};
    std::string unit, metric; bool first = true;
    for (const auto &v : e["views"]) {
      auto r = comparison_row(v);
      out["rows"].push_back(r);
      if (r["value"].is_null()) out["issues"].push_back(r["label"].get<std::string>() + ": " + r["diagnostic"].get<std::string>());
      else if (first) { unit = r["unit"]; metric = r["metric"]; first = false; }
      else if (unit != r["unit"] || metric != r["metric"])
        out["issues"].push_back("Incompatible units or metrics: " + r["label"].get<std::string>());
      if (!r["value"].is_null() && (r["unit"] == "" || r["metric"] == ""))
        out["issues"].push_back("Unspecified unit or metric: " + r["label"].get<std::string>());
    }
    if (out["rows"].empty()) out["issues"].push_back("Evidence has no views");
    out["comparable"] = out["issues"].empty(); return out;
  }
  if (cmd == "relink") {
    Tx tx(db);
    for (auto e : db.list("evidence"))
      for (auto &v : e["views"])
        if (v["id"] == a.id()) {
          v["trace"] = trace_ref(a.need("trace"));
          e["updated_at"] = now();
          db.save(e, "evidence", "relink");
          tx.commit();
          return e;
        }
    throw std::runtime_error("View not found");
  }
  if (cmd == "regenerate") {
    RegenerationSignals signals;
    Tx tx(db);
    auto e = db.get(a.id(), "evidence");
    if (e["views"].empty())
      throw std::runtime_error("Evidence has no views");
    std::string exe =
        a.val("paramedir", std::getenv("PARAMEDIR") ? std::getenv("PARAMEDIR")
                                                    : "paramedir");
    if (exe.find('/') != std::string::npos)
      exe = fs::absolute(exe).string();
    int timeout = std::stoi(a.val("timeout", "120"));
    if (timeout < 1 || timeout > 86400)
      throw std::runtime_error("Timeout out of range");
    Objects files(root);
    for (auto &v : e["views"]) {
      check_cancellation();
      auto actual = trace_ref(v["trace"]["path"]);
      if (actual != v["trace"])
        throw std::runtime_error(
            "Trace changed; relink explicitly before regeneration");
      check_file(root, v["cfg"]);
      Stage stage(root);
      auto version =
          process({exe, "--version"}, stage.path, "version.log", timeout);
      if (version.status != 0 || version.log.empty())
        throw std::runtime_error("Cannot obtain paramedir version: " +
                                 version.log);
      std::vector<std::string> args = {exe, actual["path"],
                                       managed(root, v["cfg"]["path"]).string(),
                                       (stage.path / "data").string()};
      auto result = process(args, stage.path, "run.log", timeout);
      if (result.status != 0)
        throw std::runtime_error("paramedir exited " +
                                 std::to_string(result.status) + ": " +
                                 result.log);
      std::vector<fs::path> outputs;
      for (const auto &entry : fs::recursive_directory_iterator(stage.path)) {
        auto p = entry.path();
        if (p.filename() == "version.log" || p.filename() == "run.log")
          continue;
        if (fs::is_symlink(p))
          throw std::runtime_error("paramedir generated unsafe symlink");
        if (entry.is_regular_file() && entry.file_size() > 0)
          outputs.push_back(p);
      }
      if (outputs.empty())
        throw std::runtime_error("paramedir produced no nonempty outputs");
      std::sort(outputs.begin(), outputs.end());
      J artifacts = J::array();
      for (auto &f : v["artifacts"])
        if (!f.value("generated", false))
          artifacts.push_back(f);
      J numerical = missing_numerical("unsupported", "No supported histogram numerical output");
      bool invalid = false;
      for (auto &p : outputs) {
        auto f = files.import(p);
        f["generated"] = true;
        auto name = p.filename().string();
        std::transform(name.begin(), name.end(), name.begin(), [](unsigned char c) { return std::tolower(c); });
        if (name.find("legend") != std::string::npos) f["role"] = "legend-labels";
        artifacts.push_back(f);
        if (name.find("legend") != std::string::npos) continue;
        auto parsed = parse_view_data(root, v, f);
        if (parsed["status"] != "parsed") {
          invalid = true;
          numerical["diagnostic"] = parsed["diagnostic"];
        }
        for (auto &table : parsed["tables"]) numerical["tables"].push_back(table);
      }
      if (!numerical["tables"].empty()) {
        numerical["status"] = invalid ? "ambiguous" : "parsed";
        if (!invalid) numerical["diagnostic"] = "";
      }
      finish_numerical(v, numerical);
      v["artifacts"] = artifacts;
      v["provenance"] = {{"operation", "paramedir"},
                         {"version", version.log},
                         {"executable", exe},
                         {"argv", args},
                         {"exit_code", result.status},
                         {"log", result.log},
                         {"at", now()},
                         {"cfg_hash", v["cfg"]["hash"]},
                         {"trace", actual}};
      if (trace_ref(actual["path"]) != actual)
        throw std::runtime_error("Trace changed during regeneration");
    }
    e["updated_at"] = now();
    db.save(e, "evidence", "regenerate");
    check_cancellation();
    tx.commit();
    files.keep = true;
    return e;
  }
  if (cmd == "search") {
    auto term = a.id();
    std::transform(term.begin(), term.end(), term.begin(),
                   [](unsigned char c) { return std::tolower(c); });
    J out = J::array();
    for (auto &e : db.list("evidence")) {
      std::string text;
      for (auto k : {"title", "notes", "recommendations", "tags"})
        text += e[k].dump();
      for (const auto &r : db.list("recommendation"))
        for (const auto &id : r.at("evidence_ids"))
          if (id == e.at("id")) text += r.at("title").dump() + r.value("notes", "");
      std::transform(text.begin(), text.end(), text.begin(),
                     [](unsigned char c) { return std::tolower(c); });
      bool matches = !(a.opt.count("--min-value") || a.opt.count("--max-value") || a.opt.count("--unit"));
      if (!matches) for (const auto &v : e["views"]) {
        auto row = comparison_row(v);
        if (!row["value"].is_null()) {
          auto value = finite_number(row["value"].dump());
          if (value >= minimum && value <= maximum &&
              (!a.opt.count("--unit") || row["unit"] == a.val("unit"))) matches = true;
        }
      }
      if (matches && text.find(term) != std::string::npos)
        out.push_back(e);
    }
    return out;
  }
  if (cmd == "export") {
    Tx tx(db);
    J r = {{"schema_version", 2},
           {"analyses", J::array({db.get(db.scope,"analysis")})},
           {"recommendations", db.list("recommendation")},
           {"hints", db.list("hint")},
           {"groups", db.list("group")},
           {"evidence", db.list("evidence")},
           {"revisions", J::array()}};
    for (auto &row :
         db.query("SELECT id,operation,body,at FROM revisions ORDER BY seq")) {
      auto snapshot=J::parse(row[2].get<std::string>());
      if (snapshot.value("analysis_id", "") != db.scope && !(snapshot.value("type", "") == "analysis" && snapshot.at("id") == db.scope)) continue;
      r["revisions"].push_back(
          {{"id", row[0]},
           {"operation", row[1]},
           {"snapshot", J::parse(row[2].get<std::string>())},
           {"at", row[3]}});
    }
    tx.commit();
    decorate_cfg_metadata(root, r);
    if (!a.val("output").empty())
      write_export(root, a.val("output"), r.dump(2) + '\n');
    return r;
  }
  if (cmd == "verify") {
    J issues = J::array();
    for (auto &row : db.query("PRAGMA integrity_check"))
      if (row[0] != "ok")
        issues.push_back(row[0]);
    auto validate = [&](const J &e, bool live) {
      for (const auto &v : e.at("views")) {
        try {
          check_file(root, v.at("cfg"));
          for (const auto &f : v.at("artifacts"))
            check_file(root, f);
        } catch (const std::exception &ex) {
          issues.push_back(ex.what());
        }
        if (live)
          try {
            auto actual = trace_ref(v.at("trace").at("path"));
            if (actual != v.at("trace"))
              issues.push_back("Trace changed: " +
                               actual.at("path").get<std::string>());
          } catch (const std::exception &ex) {
            issues.push_back(ex.what());
          }
      }
    };
    auto link = [&](const J &o, const std::string &id, const std::string &kind) {
      auto target=db.raw_get(id,kind);
      if (target.value("analysis_id", "") != o.value("analysis_id", ""))
        throw std::runtime_error("Cross-analysis " + kind + " link: " + id);
    };
    auto reasoning_links = [&](const J &o, const auto &resolve) {
      const auto links = o.value("leads_to", J::array());
      if (!links.is_array()) throw std::runtime_error("Invalid leads_to array");
      J seen = J::array();
      for (const auto &id : links) {
        if (!id.is_string() || id == o.at("id") ||
            std::find(seen.begin(), seen.end(), id) != seen.end())
          throw std::runtime_error("Self, duplicate, or invalid reasoning link");
        resolve(o, id, "evidence");
        seen.push_back(id);
      }
    };
    for (const auto &kind : {"hint","group","evidence","recommendation"})
      for (const auto &o : db.raw_list(kind)) {
        try {
          db.raw_get(o.at("analysis_id"),"analysis");
          if (o.value("analysis_id", "") != db.scope) continue;
          if (std::string(kind)=="group") link(o,o.at("hint_id"),"hint");
          if (std::string(kind)=="evidence") {
            link(o,o.at("group_id"),"group");
            reasoning_links(o, link);
          }
          if (std::string(kind)=="recommendation") {
            if (o.value("title", "").empty() || !o.at("evidence_ids").is_array() || o.at("evidence_ids").empty())
              throw std::runtime_error("Invalid recommendation");
            J seen=J::array();
            for (const auto &id : o.at("evidence_ids")) {
              if (!id.is_string() || std::find(seen.begin(),seen.end(),id) != seen.end()) throw std::runtime_error("Duplicate or invalid evidence link");
              link(o,id,"evidence"); seen.push_back(id);
            }
          }
        } catch (const std::exception &ex) { issues.push_back(ex.what()); }
      }
    for (const auto &e : db.list("evidence")) {
      validate(e, true);
      try {
        db.get(e.at("group_id"), "group");
      } catch (const std::exception &ex) {
        issues.push_back(ex.what());
      }
    }
    for (const auto &g : db.list("group"))
      try {
        db.get(g.at("hint_id"), "hint");
      } catch (const std::exception &ex) {
        issues.push_back(ex.what());
      }
    // Keep identities for deleted records too: historical links need not point
    // to live children, but their type and analysis ownership cannot change.
    std::map<std::string, J> known;
    for (const auto &row : db.query("SELECT id,type,body FROM records")) {
      auto o = J::parse(row[2].get<std::string>());
      o["type"] = row[1];
      known.emplace(row[0].get<std::string>(), o);
      if (row[1] == "analysis" && o.contains("analysis_id"))
        issues.push_back("Analysis must not have analysis_id: " + row[0].get<std::string>());
    }
    auto history = db.query("SELECT id,body FROM revisions ORDER BY seq");
    for (const auto &row : history) {
      auto o = J::parse(row[1].get<std::string>());
      known.emplace(row[0].get<std::string>(), o);
    }
    auto historical_link = [&](const J &o, const std::string &id, const std::string &kind) {
      auto target = known.find(id);
      if (target == known.end() || target->second.value("type", "") != kind)
        throw std::runtime_error("Missing historical " + kind + " link: " + id);
      if (target->second.value("analysis_id", "") != o.value("analysis_id", ""))
        throw std::runtime_error("Cross-analysis historical " + kind + " link: " + id);
    };
    for (const auto &row : history) {
      auto o = J::parse(row[1].get<std::string>());
      try {
        const auto id = row[0].get<std::string>();
        const auto kind = o.value("type", "");
        if (kind != known.at(id).value("type", ""))
          throw std::runtime_error("Revision record type mismatch: " + id);
        if (kind == "analysis") {
          if (o.contains("analysis_id"))
            throw std::runtime_error("Analysis revision must not have analysis_id: " + id);
        } else {
          db.raw_get(o.at("analysis_id"), "analysis");
          if (o.value("analysis_id", "") != known.at(id).value("analysis_id", ""))
            throw std::runtime_error("Revision analysis ownership mismatch: " + id);
          if (kind == "group") historical_link(o, o.at("hint_id"), "hint");
          if (kind == "evidence") {
            historical_link(o, o.at("group_id"), "group");
            reasoning_links(o, historical_link);
          }
          if (kind == "recommendation")
            for (const auto &target : o.at("evidence_ids"))
              historical_link(o, target, "evidence");
        }
      } catch (const std::exception &ex) { issues.push_back(ex.what()); }
      if (o.value("analysis_id", "") == db.scope && o.contains("views"))
        validate(o, false);
    }
    return {{"ok", issues.empty()}, {"issues", issues}};
  }
  if (cmd == "list")
    return db.list(type);
  if (cmd == "show")
    return db.get(a.id(), type);
  if (cmd == "history") {
    J r = J::array();
    for (auto &row : db.query(
             "SELECT operation,body,at FROM revisions WHERE id=? ORDER BY seq",
             {a.id()})) {
      auto snapshot=J::parse(row[1].get<std::string>());
      if (snapshot.value("type", "") != "analysis" && snapshot.value("analysis_id", "") != db.scope)
        throw std::runtime_error("History belongs to another analysis");
      if (a.opt.count("--type") && snapshot.value("type", "") != type)
        throw std::runtime_error("History record type mismatch");
      r.push_back({{"operation", row[0]},
                   {"snapshot", J::parse(row[1].get<std::string>())},
                   {"at", row[2]}});
    }
    return r;
  }
  if (cmd == "edit") {
    Tx tx(db);
    auto o = db.get(a.id(), type);
    for (auto key : {"title", "notes", "recommendations", "justification", "code-name", "programming-model", "execution-environment"})
      if (a.opt.count(std::string("--") + key)) {
        std::string field = key; std::replace(field.begin(),field.end(),'-','_');
        o[field] = a.val(key);
      }
    if (a.opt.count("--tags"))
      o["tags"] = tags(a.val("tags"));
    if (type == "recommendation") {
      if (a.opt.count("--evidences")) o["evidence_ids"] = evidence_links(db,a.val("evidences"));
      if (o.value("title", "").empty()) throw std::runtime_error("Recommendation title required");
    }
    if (type == "evidence" && a.opt.count("--recommendations")) legacy_recommendation(db,o,a.val("recommendations"));
    o["updated_at"] = now();
    db.save(o, type, "edit");
    tx.commit();
    return o;
  }
  if (cmd == "delete") {
    Tx tx(db);
    auto o = db.get(a.id(), type);
    std::string child = type == "hint" ? "group" : "evidence",
                key = type == "hint" ? "hint_id" : "group_id";
    if (type == "analysis") {
      for (auto &row : db.query("SELECT body FROM records WHERE type!='analysis'"))
        if (J::parse(row[0].get<std::string>()).value("analysis_id", "") == a.id())
          throw std::runtime_error("Cannot delete analysis with children");
      for (auto &row : db.query("SELECT body FROM revisions"))
        if (J::parse(row[0].get<std::string>()).value("analysis_id", "") == a.id())
          throw std::runtime_error("Cannot delete analysis with child history");
    }
    if (type == "hint" || type == "group")
      for (auto &c : db.list(child))
        if (c.value(key, "") == a.id())
          throw std::runtime_error("Cannot delete parent with children");
    if (type == "evidence") {
      if (!o.value("leads_to", J::array()).empty())
        throw std::runtime_error("Evidence has outgoing reasoning links; unlink before deleting");
      for (const auto &e : db.raw_list("evidence"))
        for (const auto &id : e.value("leads_to", J::array()))
          if (id == a.id())
            throw std::runtime_error("Evidence has incoming reasoning links; unlink before deleting");
      for (const auto &r : db.raw_list("recommendation"))
        for (const auto &id : r.at("evidence_ids"))
          if (id == a.id()) throw std::runtime_error("Evidence referenced by recommendation");
    }
    db.save(o, type, "delete");
    if (type == "analysis") db.query("DELETE FROM settings WHERE key='active_analysis' AND value=?",{a.id()});
    tx.commit();
    return {{"deleted", a.id()}};
  }
  throw std::runtime_error("Unknown command: " + cmd);
}
J run(const std::vector<std::string> &argv) {
  Args a(argv);
  const char* home = std::getenv("PEDRI_HOME");
  if (!home) home = std::getenv("PA_VAULT_HOME");
  const std::string default_root = home ? home :
      (!fs::exists("pedri-data") && fs::is_directory("pa-vault-data")
          ? "pa-vault-data" : "pedri-data");
  fs::path root = fs::absolute(a.val("vault", default_root));
  auto response = run_command(a, root);
  // Export decorates before serializing its optional output file.
  if (a.pos[0] != "export") decorate_cfg_metadata(root, response);
  return response;
}
} // namespace pedri
