// Approved synthetic NativeAPI-only smoke host. No 1C data integration.
#include "component.h"
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <regex>
#include <stdexcept>
#include <thread>

extern "C" long GetClassObject(const WCHAR_T*, IComponentBase**);
extern "C" long DestroyObject(IComponentBase**);
struct Memory final : IMemoryManager {
    bool ADDIN_API AllocMemory(void** p, unsigned long n) override { return (*p=std::malloc(n))!=nullptr; }
    void ADDIN_API FreeMemory(void** p) override { std::free(*p);*p=nullptr; }
};
using W=std::basic_string<WCHAR_T>;
W wide(const std::string& s) { return W(s.begin(),s.end()); }
tVariant string_arg(W& s) {
    tVariant v{};tVarInit(&v);TV_VT(&v)=VTYPE_PWSTR;
    TV_WSTR(&v)=s.data();v.wstrLen=static_cast<uint32_t>(s.size());return v;
}
tVariant int_arg(int i) {
    tVariant v{};tVarInit(&v);TV_VT(&v)=VTYPE_I4;TV_I4(&v)=i;return v;
}
void require(bool v,const char* why) { if (!v) throw std::runtime_error(why); }
tVariant call(IComponentBase& c,const std::string& name,tVariant* args=nullptr,long count=0) {
    tVariant v{};tVarInit(&v);auto n=wide(name);
    auto method=c.FindMethod(n.c_str());require(method>=0,"NativeAPI method absent");
    require(c.CallAsFunc(method,&v,args,count),"NativeAPI method invalid");
    return v;
}
bool ok(tVariant r) { return TV_VT(&r)==VTYPE_BOOL && TV_BOOL(&r); }
std::string read(tVariant r,Memory& mem) {
    require(TV_VT(&r)==VTYPE_PWSTR,"Unexpected NativeAPI result kind");
    std::string output(TV_WSTR(&r),TV_WSTR(&r)+r.wstrLen);
    void* memory=TV_WSTR(&r);mem.FreeMemory(&memory);
    return output;
}
int main(int argc,char** argv) {
    if (argc!=8) return 2;
    std::string token;
    std::ifstream secret(argv[6]); std::getline(secret,token);
    auto klass=wide("MCPHttpTransport");
    IComponentBase* c=nullptr;
    Memory mem;
    if (!GetClassObject(klass.c_str(),&c)||!c) return 2;
    try {
        require(c->setMemManager(&mem),"Initial allocation control");
        auto bind=wide(argv[1]),auth=wide(argv[3]),cert=wide(argv[4]),key=wide(argv[5]),bearer=wide(token);
        auto port=int_arg(std::stoi(argv[2]));
        auto check_legacy=[&](const std::string& method) {
            // Use an explicit different loopback address in the legacy-binding check,
            // independent of the platform's address for positive conformance traffic.
            auto noncanonical=wide("127.0.0.2");
            tVariant args[]={port,string_arg(noncanonical)};
            require(!ok(call(*c,method,args,2)),"Legacy plaintext Start accepted noncanonical loopback bind");
        };
        check_legacy("Start");check_legacy("StartQueued");
        tVariant args[]={port,string_arg(bind),string_arg(auth),string_arg(cert),string_arg(key),string_arg(bearer)};
        const auto method=c->FindMethod(wide("StartQueuedTLS").c_str());
        require(method==13 && c->GetNParams(method)==6,"ABI append and six parameters");
        bool started=ok(call(*c,"StartQueuedTLS",args,6));
        std::cout << (started?"running":"refused") << std::endl;
        if (std::string(argv[7])=="negative") {
            require(!started,"Invalid TLS setup fell back or started");
        } else {
            require(started,"TLS Start refused correct fixture");
            tVariant delay[]={int_arg(25)};
            int events=0;
            const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(30);
            std::smatch m;
            const std::regex id(R"xxx("id":"([0-9a-fA-F-]+)")xxx");
            while (std::chrono::steady_clock::now()<deadline) {
                auto event=read(call(*c,"WaitNextEvent",delay,1),mem);
                if (event.find("\"outcome\":\"event\"")==std::string::npos) continue;
                require(event.find(token)==std::string::npos && event.find("\"authorization\"")==std::string::npos,"TLS secret reached BSL event");
                require(std::regex_search(event,m,id),"Accepted fixture event lacks id");
                auto req=wide(m[1].str()),hdr=wide("{\"Content-Type\":\"application/json\"}"),
                     response=wide("{\"synthetic\":true}");
                tVariant r[]={string_arg(req),int_arg(200),string_arg(hdr),string_arg(response)};
                require(ok(call(*c,"SendResponse",r,4)), "Could not return fixture ACK");
                std::cout<<"event "<<++events<<std::endl;
                if (std::string(argv[7])=="once") {
                    // Stop is deliberate only after the parent has verified the full response.
                    std::string ack;
                    require(static_cast<bool>(std::getline(std::cin,ack)) && ack=="response-received",
                            "Synthetic client did not acknowledge the complete response");
                    break;
                }
            }
            require(events==1,"Exactly one authorized request expected");
            require(ok(call(*c,"Stop")),"Stop failed");
            const auto after=read(call(*c,"WaitNextEvent",delay,1),mem);
            require(after.find("\"outcome\":\"stopped\"")!=std::string::npos,"Queue not stopped");
            require(ok(call(*c,"StartQueuedTLS",args,6)),"Restart with same TLS settings failed");
            require(ok(call(*c,"Stop")),"Second stop failed");
            std::cout<<"stopped-rebound-stopped"<<std::endl;
        }
    } catch (const std::exception& e) {
        std::cerr<<e.what()<<std::endl;
        DestroyObject(&c);return 1;
    }
    DestroyObject(&c);
    return 0;
}
