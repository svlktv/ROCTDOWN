// Exercise the original NativeAPI ABI and actual loopback TCP; not a 1C emulator.
#include "component.h"
#include "httplib.h"

#include <chrono>
#include <cstdlib>
#include <future>
#include <iostream>
#include <regex>
#include <stdexcept>
#include <thread>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

extern "C" long GetClassObject(const WCHAR_T*, IComponentBase**);
extern "C" long DestroyObject(IComponentBase**);

struct Memory final : IMemoryManager {
    bool ADDIN_API AllocMemory(void** p, unsigned long n) override { return (*p = std::malloc(n)) != nullptr; }
    void ADDIN_API FreeMemory(void** p) override { std::free(*p); *p = nullptr; }
};

using W = std::basic_string<WCHAR_T>;
W wide(const std::string& str) { return W(str.begin(), str.end()); }
tVariant string_arg(W& s) {
    tVariant v{}; tVarInit(&v); TV_VT(&v) = VTYPE_PWSTR;
    TV_WSTR(&v) = s.data(); v.wstrLen = static_cast<uint32_t>(s.size()); return v;
}
tVariant int_arg(int i) {
    tVariant v{}; tVarInit(&v); TV_VT(&v) = VTYPE_I4; TV_I4(&v) = i; return v;
}
void require(bool result, const char* message) {
    if (!result) throw std::runtime_error(message);
}
tVariant call(IComponentBase& c, const std::string& name, tVariant* args = nullptr, long count = 0) {
    tVariant result{}; tVarInit(&result); W w = wide(name);
    auto method = c.FindMethod(w.c_str());
    require(method >= 0, "missing NativeAPI method");
    require(c.CallAsFunc(method, &result, args, count), "NativeAPI method failed");
    return result;
}
bool ok(tVariant r) { return TV_VT(&r) == VTYPE_BOOL && TV_BOOL(&r); }
std::string read_string(tVariant r, Memory& mem) {
    require(TV_VT(&r) == VTYPE_PWSTR, "native response was not a string");
    std::string io(TV_WSTR(&r), TV_WSTR(&r) + r.wstrLen);
    void* memory = TV_WSTR(&r);
    mem.FreeMemory(&memory);
    return io;
}

int main() {
    // Bind, then close, a loopback socket to ask the kernel for an available port.
    const int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return 2;
    sockaddr_in local{};
    local.sin_family = AF_INET;
    local.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    socklen_t local_len = sizeof(local);
    if (bind(fd, reinterpret_cast<sockaddr*>(&local), sizeof(local)) < 0 ||
        getsockname(fd, reinterpret_cast<sockaddr*>(&local), &local_len) < 0) {
        close(fd);
        return 2;
    }
    const int port = ntohs(local.sin_port);
    close(fd);
    if (port <= 0) return 2;
    IComponentBase* raw = nullptr;
    auto cls = wide("MCPHttpTransport");
    if (!GetClassObject(cls.c_str(), &raw) || raw == nullptr) return 2;
    Memory mem;
    int exit_code = 0;
    try {
        require(raw->setMemManager(&mem), "allocator rejected");
        auto host = wide("127.0.0.1");
        tVariant start[] = {int_arg(port), string_arg(host)};
        require(ok(call(*raw, "StartQueued", start, 2)), "loopback bind failed");
        tVariant timeout[] = {int_arg(0)};
        require(read_string(call(*raw, "WaitNextEvent", timeout, 1), mem).find("\"outcome\":\"timeout\"") != std::string::npos,
                "unexpected event while no requests were sent");
        const auto request = [port]{
            httplib::Client c("127.0.0.1", port);
            c.set_read_timeout(4, 0);
            auto response = c.Get("/health");
            if (!response) return 0;
            return response->status == 200 && response->body == "{\"data_tools\":false}" ? 200 : response->status == 200 ? -1 : response->status;
        };
        auto http = std::async(std::launch::async, request);
        std::string event;
        using namespace std::chrono_literals;
        for (int i = 0; i < 60; ++i) {
            event = read_string(call(*raw, "WaitNextEvent", timeout, 1), mem);
            if (event.find("\"outcome\":\"event\"") != std::string::npos) break;
            std::this_thread::sleep_for(20ms);
        }
        require(event.find("\"path\":\"/health\"") != std::string::npos, "request not delivered");
        require(event.find("\"method\":\"GET\"") != std::string::npos, "method missing");
        require(event.find("\"host\":\"127.0.0.1:") != std::string::npos, "host missing");
        std::smatch m;
        require(std::regex_search(event, m, std::regex(R"xxx("id":"([0-9a-fA-F-]+)")xxx")), "request id missing");
        auto id = wide(m[1].str()), headers = wide("{\"Content-Type\":\"application/json\"}"),
             body = wide("{\"data_tools\":false}");
        tVariant send[] = {string_arg(id), int_arg(200), string_arg(headers), string_arg(body)};
        require(ok(call(*raw, "SendResponse", send, 4)), "response not delivered");
        require(http.get() == 200, "loopback HTTP response differed");
        require(ok(call(*raw, "Stop")), "stop rejected");
        require(read_string(call(*raw, "WaitNextEvent", timeout, 1), mem).find("\"outcome\":\"stopped\"") != std::string::npos,
                "old queue still active");
        require(request() == 0, "port still accepts connections");
        require(ok(call(*raw, "StartQueued", start, 2)), "second start failed");
        require(ok(call(*raw, "Stop")), "second stop failed");
        std::cout << "PASS: NativeAPI queued ABI + loopback HTTP + stop/reopen (Linux; simulated 1C host)\n";
    } catch (const std::exception& e) {
        std::cerr << "FAIL: " << e.what() << "\n"; exit_code = 1;
    }
    DestroyObject(&raw);
    return exit_code;
}
