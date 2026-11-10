#include <pa_vault/paraver_launcher.hpp>
#include <cerrno>
#include <chrono>
#include <cstring>
#include <fcntl.h>
#include <stdexcept>
#include <sys/wait.h>
#include <thread>
#include <unistd.h>
namespace pav {
namespace fs = std::filesystem;
struct Reply { pid_t pid; int error; int exit_code; };
static bool transfer(int fd, void* data, size_t size, bool writing) {
  auto* p = static_cast<char*>(data);
  while (size) {
    auto n = writing ? ::write(fd,p,size) : ::read(fd,p,size);
    if (n < 0 && errno == EINTR) continue;
    if (n <= 0) return false;
    p += n; size -= size_t(n);
  }
  return true;
}
nlohmann::json launch_paraver(const std::vector<std::string>& argv, const fs::path& directory) {
  auto log = directory / "paraver.log";
  int fd = ::open(log.c_str(),O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
  if (fd < 0) throw std::runtime_error("Cannot create Paraver log: " + log.string());
  int ack[2];
  if (::pipe2(ack,O_CLOEXEC) != 0) { ::close(fd); throw std::runtime_error("Cannot create launch pipe"); }
  std::vector<int> inherited;
  for (auto& e : fs::directory_iterator("/proc/self/fd")) inherited.push_back(std::stoi(e.path().filename()));
  std::vector<char*> av;
  for (const auto& s: argv) av.push_back(const_cast<char*>(s.c_str()));
  av.push_back(nullptr);
  pid_t supervisor = ::fork();
  if (supervisor == 0) {
    ::close(ack[0]);
    Reply reply{0,0,-1};
    int exec_ack[2];
    if (::setsid() < 0 || ::pipe2(exec_ack,O_CLOEXEC) < 0) {
      reply.error=errno; transfer(ack[1],&reply,sizeof(reply),true); _exit(0);
    }
    pid_t child=::fork(); reply.pid=child;
    if (child == 0) {
      ::close(exec_ack[0]);
      auto fail = [&]() { int error=errno; transfer(exec_ack[1],&error,sizeof(error),true); _exit(127); };
      if (::chdir(directory.c_str()) < 0) fail();
      int input=::open("/dev/null",O_RDONLY|O_CLOEXEC);
      if (input < 0 || ::dup2(input,0) < 0 || ::dup2(fd,1) < 0 || ::dup2(fd,2) < 0) fail();
      for (int inherited_fd : inherited)
        if (inherited_fd > 2 && inherited_fd != exec_ack[1]) ::close(inherited_fd);
      if (input > 2 && input != exec_ack[1]) ::close(input);
      ::execvp(av[0],av.data()); fail();
    }
    ::close(exec_ack[1]); ::close(fd);
    if (child < 0) reply.error=errno;
    else {
      int error=0;
      if (transfer(exec_ack[0],&error,sizeof(error),false)) reply.error=error;
      auto until=std::chrono::steady_clock::now()+std::chrono::milliseconds(250);
      int status=0;
      for (;;) {
        auto r=::waitpid(child,&status,WNOHANG);
        if (r == child) { reply.exit_code=WIFEXITED(status) ? WEXITSTATUS(status) : 128+WTERMSIG(status); break; }
        if (r < 0 && errno != EINTR) { reply.error=errno; break; }
        if (std::chrono::steady_clock::now() >= until) break;
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
      }
    }
    ::close(exec_ack[0]);
    transfer(ack[1],&reply,sizeof(reply),true); ::close(ack[1]); _exit(0);
  }
  ::close(fd); ::close(ack[1]);
  if (supervisor < 0) { ::close(ack[0]); throw std::runtime_error("Cannot fork Paraver launcher; log: "+log.string()); }
  Reply reply{};
  bool received=transfer(ack[0],&reply,sizeof(reply),false); ::close(ack[0]);
  while (::waitpid(supervisor,nullptr,0) < 0 && errno == EINTR) {}
  if (!received || reply.error || reply.exit_code > 0)
    throw std::runtime_error("Paraver launch failed: " + (reply.error ? std::string(std::strerror(reply.error)) : "startup exit " + std::to_string(reply.exit_code)) + "; log: " + log.string());
  nlohmann::json result={{"status",reply.exit_code == 0 ? "dispatched" : "launched"},
    {"pid",reply.pid},{"argv",argv},{"log_path",log.string()},{"launch_directory",directory.string()},
    {"meaning","Process launch request acknowledged; GUI window loading is not verified"}};
  if (reply.exit_code == 0) result["exit_code"]=0;
  return result;
}
}
