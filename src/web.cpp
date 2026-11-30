// Optional loopback-only browser frontend. No shell or arbitrary CLI dispatch.
#include <arpa/inet.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <sys/stat.h>
#include <sys/poll.h>
#include <fcntl.h>
#include <unistd.h>
#include <signal.h>
#include <algorithm>
#include <chrono>
#include <cctype>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
#include "../third_party/nlohmann/json.hpp"
#ifndef PEDRI_WEB_HTML
#define PEDRI_WEB_HTML "web/index.html"
#endif
using nlohmann::json;
namespace fs = std::filesystem;
using Params = std::map<std::string,std::string>;
static std::string vault, cli, token, authority, html, paraver;
static int cli_timeout_seconds = 60;
struct Error : std::runtime_error { int status; Error(int s,const std::string& m):std::runtime_error(m),status(s){} };
static std::string lower(std::string s){for(char& c:s)c=std::tolower(static_cast<unsigned char>(c));return s;}
static std::string decode(const std::string& s){
    std::string out;
    for(size_t i=0;i<s.size();++i){
        if(s[i]=='+')out+=' ';
        else if(s[i]=='%'){
            if(i+2>=s.size() || !std::isxdigit(static_cast<unsigned char>(s[i+1])) || !std::isxdigit(static_cast<unsigned char>(s[i+2])))throw Error(400,"Invalid encoding");
            out+=static_cast<char>(std::stoi(s.substr(i+1,2),nullptr,16)); i+=2;
        }else out+=s[i];
    }
    if(out.find('\0')!=std::string::npos)throw Error(400,"NUL not allowed");
    return out;
}
static Params params(const std::string& s){
    Params p; size_t pos=0;
    while(pos<s.size()){auto end=s.find('&',pos);auto part=s.substr(pos,end-pos);auto eq=part.find('=');
        if(eq==std::string::npos)throw Error(400,"Expected form fields");
        auto key=decode(part.substr(0,eq)); if(p.count(key))throw Error(400,"Duplicate field");
        p[key]=decode(part.substr(eq+1)); if(end==std::string::npos)break;pos=end+1;
    } return p;
}
static std::string required(const Params& p,const std::string& k){auto i=p.find(k);if(i==p.end()||i->second.empty())throw Error(400,"Missing "+k);return i->second;}
static std::string id(const Params& p){auto s=required(p,"id");if(s.size()>200||s[0]=='-'||s.find_first_of("/\\\r\n")!=std::string::npos)throw Error(400,"Invalid ID");return s;}
static void allow(const Params& p,std::initializer_list<const char*> fields){for(const auto& field:p){bool ok=false;for(auto key:fields)if(field.first==key)ok=true;if(!ok)throw Error(400,"Unknown field "+field.first);}}
static std::string checked_id(const std::string& value){return id(Params{{"id",value}});}
static void scope(std::vector<std::string>& a,const Params& p){if(p.count("analysis"))a.insert(a.end(),{"--analysis",checked_id(p.at("analysis"))});}
static json run(std::vector<std::string> args){
    args.insert(args.begin(),{cli,"--vault",vault});
    int fds[2]; if(pipe(fds))throw Error(500,"Could not create CLI pipe");
    pid_t pid=fork();if(pid<0){close(fds[0]);close(fds[1]);throw Error(500,"Could not fork CLI");}
    if(pid==0){
        dup2(fds[1],STDOUT_FILENO);dup2(fds[1],STDERR_FILENO);close(fds[0]);close(fds[1]);
        int nullfd=open("/dev/null",O_RDONLY);if(nullfd>=0){dup2(nullfd,STDIN_FILENO);close(nullfd);}
        std::vector<char*> argv;for(auto& s:args)argv.push_back(s.data());argv.push_back(nullptr);
        execv(cli.c_str(),argv.data());_exit(127);
    }
    close(fds[1]);fcntl(fds[0],F_SETFL,O_NONBLOCK);
    std::string out;int status=0;bool done=false,eof=false;
    auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(cli_timeout_seconds);
    while(!done||!eof){
        char buf[8192];ssize_t n;
        while((n=read(fds[0],buf,sizeof(buf)))>0){out.append(buf,n);if(out.size()>8*1024*1024)break;}
        if(n==0)eof=true;
        if(!done&&waitpid(pid,&status,WNOHANG)==pid)done=true;
        if(out.size()>8*1024*1024||std::chrono::steady_clock::now()>deadline){
            // The core handles SIGTERM cooperatively: it stops its renderer
            // process group, then unwinds staging/objects/SQLite transactions.
            // SIGKILL alone would orphan paramedir and bypass that cleanup.
            if(!done){
                kill(pid,SIGTERM);
                auto grace=std::chrono::steady_clock::now()+std::chrono::seconds(3);
                while(std::chrono::steady_clock::now()<grace){
                    while(read(fds[0],buf,sizeof(buf))>0){}
                    if(waitpid(pid,&status,WNOHANG)==pid){done=true;break;}
                    pollfd p{fds[0],POLLIN,0};poll(&p,1,20);
                }
                if(!done){kill(pid,SIGKILL);while(waitpid(pid,&status,0)<0&&errno==EINTR){}}
            }
            close(fds[0]);throw Error(504,"CLI exceeded output or time limit");
        }
        if(!done||!eof){pollfd p{fds[0],POLLIN,0};poll(&p,1,20);}
    }
    close(fds[0]);json value;
    try{value=json::parse(out);}catch(...){throw Error(502,"CLI did not return valid JSON");}
    if(!WIFEXITED(status)||WEXITSTATUS(status)!=0)throw Error(422,value.value("error",std::string("CLI command failed")));
    return value;
}
static void sendall(int fd,const std::string& data){size_t pos=0;while(pos<data.size()){ssize_t n=send(fd,data.data()+pos,data.size()-pos,MSG_NOSIGNAL);if(n<=0)return;pos+=n;}}
static void reply(int fd,int status,const std::string& body,const std::string& type="application/json; charset=utf-8"){
    std::string reason=status==200?"OK":status==400?"Bad Request":status==403?"Forbidden":status==404?"Not Found":status==405?"Method Not Allowed":status==413?"Content Too Large":"Request Failed";
    sendall(fd,"HTTP/1.1 "+std::to_string(status)+" "+reason+"\r\nContent-Type: "+type+"\r\nContent-Length: "+std::to_string(body.size())+"\r\nConnection: close\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nReferrer-Policy: no-referrer\r\nX-Frame-Options: DENY\r\nContent-Security-Policy: default-src 'none'; script-src 'nonce-"+token+"'; style-src 'nonce-"+token+"'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'\r\n\r\n"+body);
}
static std::string asset(const Params& p,std::string& mime){
    allow(p,{"id","path","analysis"});std::vector<std::string> args{"show",id(p)};scope(args,p);
    std::string path=required(p,"path");json e=run(args);bool allowed=false;
    if(e.contains("views"))for(const auto& v:e["views"]){
        if(v.contains("cfg")&&v["cfg"].value("path",std::string())==path)allowed=true;
        if(v.contains("artifacts"))for(const auto& a:v["artifacts"])if(a.value("path",std::string())==path)allowed=true;
    }
    fs::path rel(path);
    if(!allowed||rel.is_absolute()||rel.empty()||*rel.begin()!="objects")throw Error(403,"Not a managed asset of this evidence");
    for(const auto& c:rel)if(c==".."||c==".")throw Error(403,"Unsafe asset path");
    int current=open(vault.c_str(),O_RDONLY|O_DIRECTORY|O_CLOEXEC);if(current<0)throw Error(404,"Vault missing");
    std::vector<fs::path> parts;for(const auto& part:rel)parts.push_back(part);
    for(size_t i=0;i<parts.size();++i){int next=openat(current,parts[i].c_str(),O_RDONLY|O_NOFOLLOW|O_CLOEXEC|(i+1<parts.size()?O_DIRECTORY:0)|O_NONBLOCK);close(current);current=next;if(current<0)throw Error(403,"Asset missing or unsafe symlink");}
    struct stat info{};
    if(fstat(current,&info)||!S_ISREG(info.st_mode)){close(current);throw Error(403,"Only regular managed files may be served");}
    std::string data;char buf[8192];ssize_t n;
    while((n=read(current,buf,sizeof(buf)))>0){data.append(buf,n);if(data.size()>32*1024*1024){close(current);throw Error(413,"Asset exceeds 32 MiB preview limit");}}
    close(current);if(n<0)throw Error(404,"Cannot read asset");
    auto ext=lower(rel.extension().string());mime="text/plain; charset=utf-8";
    if(ext==".png")mime="image/png";else if(ext==".jpg"||ext==".jpeg")mime="image/jpeg";else if(ext==".gif")mime="image/gif";else if(ext==".webp")mime="image/webp";
    return data;
}
static void handle(int fd){
    std::string raw;char buf[8192];size_t end;
    while((end=raw.find("\r\n\r\n"))==std::string::npos){ssize_t n=recv(fd,buf,sizeof(buf),0);if(n<=0)throw Error(400,"Incomplete request");raw.append(buf,n);if(raw.size()>65536)throw Error(413,"Headers too large");}
    std::istringstream lines(raw.substr(0,end));std::string method,target,version,line;lines>>method>>target>>version;std::getline(lines,line);
    if(version!="HTTP/1.1"||target.empty()||target[0]!='/')throw Error(400,"Invalid request line");
    Params headers;
    while(std::getline(lines,line)){if(!line.empty()&&line.back()=='\r')line.pop_back();auto colon=line.find(':');if(colon==std::string::npos)throw Error(400,"Invalid header");auto k=lower(line.substr(0,colon));auto v=line.substr(colon+1);while(!v.empty()&&v.front()==' ')v.erase(0,1);if(headers.count(k))throw Error(400,"Duplicate header");headers[k]=v;}
    if(headers["host"]!=authority&&headers["host"]!="localhost:"+authority.substr(authority.find(':')+1))throw Error(403,"Host rejected");
    const std::string origin="http://"+headers["host"];
    if(headers.count("origin")&&headers["origin"]!=origin)throw Error(403,"Origin rejected");
    if(headers["sec-fetch-site"]=="cross-site")throw Error(403,"Cross-site request rejected");
    if(method!="GET"&&method!="POST")throw Error(405,"Only GET and POST supported");
    if(headers.count("transfer-encoding"))throw Error(400,"Transfer encoding unsupported");
    size_t length=0;
    if(headers.count("content-length")){auto s=headers["content-length"];if(s.empty()||s.find_first_not_of("0123456789")!=std::string::npos||s.size()>7)throw Error(400,"Invalid content length");length=std::stoul(s);}
    if(length>1024*1024)throw Error(413,"Body too large");
    std::string body=raw.substr(end+4);while(body.size()<length){ssize_t n=recv(fd,buf,std::min(sizeof(buf),length-body.size()),0);if(n<=0)throw Error(400,"Incomplete body");body.append(buf,n);}body.resize(length);
    auto q=target.find('?');auto path=target.substr(0,q);Params p=q==std::string::npos?Params{}:params(target.substr(q+1));
    if(method=="GET"){
        if(path=="/api/open-paraver")throw Error(405,"Open in Paraver requires POST");
        if(path=="/api/move")throw Error(405,"Move requires POST");
        if(path=="/api/link"||path=="/api/unlink")throw Error(405,"Evidence links require POST");
        if(path=="/"){reply(fd,200,html,"text/html; charset=utf-8");return;}
        if(path=="/api/session"){reply(fd,200,json{{"token",token}}.dump());return;}
        if(path=="/api/analyses"){allow(p,{});reply(fd,200,run({"list","--type","analysis"}).dump());return;}
        if(path=="/api/analysis-current"){allow(p,{});reply(fd,200,run({"analysis","current"}).dump());return;}
        if(path=="/api/recommendations"){allow(p,{"analysis"});std::vector<std::string>a{"list","--type","recommendation"};scope(a,p);reply(fd,200,run(a).dump());return;}
        if(path=="/api/list"){allow(p,{"type","analysis"});std::vector<std::string> a{"list"};if(p.count("type")){auto t=p["type"];if(t!="hint"&&t!="group"&&t!="evidence")throw Error(400,"Invalid type");a.insert(a.end(),{"--type",t});}scope(a,p);reply(fd,200,run(a).dump());return;}
        if(path=="/api/show"||path=="/api/compare"||path=="/api/history"){allow(p,{"id","analysis"});std::vector<std::string>a{path.substr(5),id(p)};scope(a,p);reply(fd,200,run(a).dump());return;}
        if(path=="/api/search"){
            allow(p,{"q","min-value","max-value","unit","analysis"});
            if(!p.count("q"))throw Error(400,"Missing q");
            const auto& query=p.at("q");if(query.rfind("--",0)==0)throw Error(400,"Search cannot begin with a CLI option");
            std::vector<std::string> a{"search",query};std::map<std::string,double> bounds;
            for(const auto& key:{"min-value","max-value"})if(p.count(key)){
                const auto& value=p.at(key);size_t used=0;double number=0;
                try{number=std::stod(value,&used);}catch(...){throw Error(400,"Invalid numeric bound");}
                if(used!=value.size()||!std::isfinite(number))throw Error(400,"Numeric bounds must be finite numbers");
                bounds[key]=number;a.insert(a.end(),{std::string("--")+key,value});
            }
            if(bounds.count("min-value")&&bounds.count("max-value")&&bounds["min-value"]>bounds["max-value"])throw Error(400,"Minimum exceeds maximum");
            if(p.count("unit"))a.insert(a.end(),{"--unit",p.at("unit")});
            scope(a,p);
            reply(fd,200,run(a).dump());return;
        }
        if(path=="/api/asset"){std::string mime;auto data=asset(p,mime);reply(fd,200,data,mime);return;}
    }else{
        if(headers["origin"]!=origin||headers["x-csrf-token"]!=token)throw Error(403,"Origin and session token required");
        if(headers["content-type"]!="application/x-www-form-urlencoded")throw Error(400,"Expected form encoding");
        p=params(body);
        if(q!=std::string::npos)throw Error(400,"POST query fields unsupported");
        if(path=="/api/analysis-use"){allow(p,{"id"});reply(fd,200,run({"analysis","use",id(p)}).dump());return;}
        if(path=="/api/analysis-create"||path=="/api/analysis-edit"){
            const bool create=path=="/api/analysis-create";
            if(create)allow(p,{"title","code-name","programming-model","execution-environment","notes"});
            else allow(p,{"id","title","code-name","programming-model","execution-environment","notes"});
            std::vector<std::string>a=create?std::vector<std::string>{"analysis","create"}:std::vector<std::string>{"edit",id(p),"--type","analysis"};
            if(create)required(p,"title");
            size_t initial=a.size();for(const auto& field:p)if(field.first!="id")a.insert(a.end(),{"--"+field.first,field.second});
            if(a.size()==initial)throw Error(400,"No changes supplied");
            reply(fd,200,run(a).dump());return;
        }
        if(path=="/api/recommendation-create"||path=="/api/recommendation-edit"||path=="/api/recommendation-delete"){
            const bool create=path=="/api/recommendation-create",remove=path=="/api/recommendation-delete";
            if(create)allow(p,{"analysis","title","notes","evidences"});else if(remove)allow(p,{"id","analysis"});else allow(p,{"id","analysis","title","notes","evidences"});
            if(create)required(p,"title");
            if(p.count("evidences")&&!p.at("evidences").empty()){std::istringstream ids(p.at("evidences"));std::string value;while(std::getline(ids,value,','))checked_id(value);if(p.at("evidences").back()==',')throw Error(400,"Invalid evidence IDs");}
            std::vector<std::string>a=create?std::vector<std::string>{"recommendation","create"}:std::vector<std::string>{remove?"delete":"edit",id(p),"--type","recommendation"};
            if(!create&&!remove&&!p.count("title")&&!p.count("notes")&&!p.count("evidences"))throw Error(400,"No changes supplied");
            for(const auto& field:p){if(field.first!="id"&&field.first!="analysis")a.insert(a.end(),{"--"+field.first,field.second});}
            scope(a,p);reply(fd,200,run(a).dump());return;
        }
        if(path=="/api/link"||path=="/api/unlink"){
            allow(p,{"id","to","analysis"});
            for(const auto& field:p){
                const auto value=checked_id(field.second);
                if(value.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")!=std::string::npos)throw Error(400,"Invalid "+field.first+" ID");
            }
            std::vector<std::string>a{path.substr(5),id(p),"--to",checked_id(required(p,"to"))};
            scope(a,p);reply(fd,200,run(a).dump());return;
        }
        if(path=="/api/move"){
            allow(p,{"id","group","hint","analysis"});
            std::vector<std::string>a{"move",id(p),"--group",checked_id(required(p,"group"))};
            if(p.count("hint"))a.insert(a.end(),{"--hint",checked_id(p.at("hint"))});
            scope(a,p);reply(fd,200,run(a).dump());return;
        }
        if(path=="/api/edit"){
            std::vector<std::string>a{"edit",id(p)};
            for(const auto& field:p){if(field.first=="id"||field.first=="analysis")continue;if(field.first!="title"&&field.first!="notes"&&field.first!="recommendations"&&field.first!="tags")throw Error(400,"Unknown edit field");a.insert(a.end(),{"--"+field.first,field.second});}
            if(a.size()==2)throw Error(400,"No changes supplied");
            scope(a,p);
            reply(fd,200,run(a).dump());return;
        }
        if(path=="/api/edit-view"){
            std::vector<std::string> a{"edit-view",id(p)};
            for(const auto& field:p){
                if(field.first=="id"||field.first=="analysis")continue;
                if(field.first!="label"&&field.first!="unit"&&field.first!="metric"&&field.first!="presentation")throw Error(400,"Unknown view edit field");
                if(field.first=="presentation"&&field.second!="table"&&field.second!="histogram")throw Error(400,"Presentation must be table or histogram");
                a.insert(a.end(),{"--"+field.first,field.second});
            }
            if(a.size()==2)throw Error(400,"No changes supplied");
            scope(a,p);
            reply(fd,200,run(a).dump());return;
        }
        if(path=="/api/open-paraver"){
            allow(p,{"id","view","analysis"});
            // IDs, never paths or CLI options. Core verifies ownership and assets.
            for(const auto& field:p){
                const auto value=checked_id(field.second);
                if(value.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")!=std::string::npos)throw Error(400,"Invalid "+field.first+" ID");
            }
            std::vector<std::string>a{"open",id(p)};
            if(p.count("view"))a.insert(a.end(),{"--view",checked_id(p.at("view"))});
            scope(a,p);
            if(!paraver.empty())a.insert(a.end(),{"--paraver",paraver});
            reply(fd,200,run(a).dump());return;
        }
        if(path=="/api/regenerate"){allow(p,{"id","analysis"});std::vector<std::string>a{"regenerate",id(p)};scope(a,p);reply(fd,200,run(a).dump());return;}
    }
    throw Error(404,"Route not found");
}
int main(int argc,char** argv){
    try{
        int port=8765;
        for(int i=1;i<argc;++i){
            std::string a=argv[i];
            if(a=="--help"){std::cout<<"PEDRI — Performance Evidence Documentation, Reasoning, and Insight\npedri-web --vault DIR --cli EXECUTABLE [--port 8765] [--cli-timeout 60] [--paraver EXECUTABLE]\n";return 0;}
            if(i+1>=argc)throw std::runtime_error("Missing argument");
            std::string v=argv[++i];
            if(a=="--vault")vault=v;
            else if(a=="--cli")cli=v;
            else if(a=="--paraver"){if(v.empty())throw std::runtime_error("Empty Paraver executable");paraver=v;}
            else if(a=="--port"||a=="--cli-timeout"){
                if(v.empty()||v.find_first_not_of("0123456789")!=std::string::npos)throw std::runtime_error("Invalid numeric argument");
                auto number=std::stoul(v);
                if(a=="--port"){if(number>65535)throw std::runtime_error("Invalid port");port=static_cast<int>(number);}
                else{if(number<1||number>3600)throw std::runtime_error("CLI timeout must be 1..3600 seconds");cli_timeout_seconds=static_cast<int>(number);}
            }else throw std::runtime_error("Unknown option "+a);
        }
        if(vault.empty()||cli.empty())throw std::runtime_error("--vault and --cli are required");
        vault=fs::canonical(vault).string();cli=fs::canonical(cli).string();if(access(cli.c_str(),X_OK))throw std::runtime_error("CLI is not executable");
        unsigned char bytes[32];std::ifstream random("/dev/urandom",std::ios::binary);random.read(reinterpret_cast<char*>(bytes),sizeof(bytes));if(!random)throw std::runtime_error("Cannot obtain secure session randomness");const char* hex="0123456789abcdef";for(auto b:bytes){token+=hex[b>>4];token+=hex[b&15];}
        std::ifstream in(PEDRI_WEB_HTML);if(!in)throw std::runtime_error("Cannot read UI at " PEDRI_WEB_HTML);html.assign(std::istreambuf_iterator<char>(in),{});size_t pos=0;while((pos=html.find("__TOKEN__",pos))!=std::string::npos){html.replace(pos,9,token);pos+=token.size();}
        signal(SIGPIPE,SIG_IGN);int server=socket(AF_INET,SOCK_STREAM|SOCK_CLOEXEC,0);if(server<0)throw std::runtime_error("socket failed");sockaddr_in addr{};addr.sin_family=AF_INET;addr.sin_addr.s_addr=htonl(INADDR_LOOPBACK);addr.sin_port=htons(port);if(bind(server,reinterpret_cast<sockaddr*>(&addr),sizeof(addr))||listen(server,16))throw std::runtime_error("Cannot bind loopback port");socklen_t size=sizeof(addr);getsockname(server,reinterpret_cast<sockaddr*>(&addr),&size);authority="127.0.0.1:"+std::to_string(ntohs(addr.sin_port));std::cout<<"http://"<<authority<<"/"<<std::endl;
        while(true){int fd=accept4(server,nullptr,nullptr,SOCK_CLOEXEC);if(fd<0)continue;timeval timeout{5,0};setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&timeout,sizeof(timeout));setsockopt(fd,SOL_SOCKET,SO_SNDTIMEO,&timeout,sizeof(timeout));try{handle(fd);}catch(const Error& e){reply(fd,e.status,json{{"error",e.what()}}.dump());}catch(const std::exception&){reply(fd,500,"{\"error\":\"Internal request failure\"}");}close(fd);}
    }catch(const std::exception& e){std::cerr<<"pedri-web: "<<e.what()<<'\n';return 1;}
}
