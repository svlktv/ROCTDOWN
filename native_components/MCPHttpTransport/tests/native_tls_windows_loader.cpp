// Windows/MSVC synthetic Native API smoke. Independent of UPP/BSL.
#ifndef _WINDOWS
#error Windows x64 only
#endif
#include <windows.h>
#include <filesystem>
#include <iterator>
#include <cwchar>
#include <stdexcept>
#include <string>

// Consume the existing same-process test routine without linking to the DLL.
// Replace only its factory calls with wrappers dispatched through GetProcAddress.
#define main RunSyntheticFixture
#define GetClassObject GetClassObjectByLoad
#define DestroyObject DestroyObjectByLoad
#include "native_abi_tls_smoke_wrapped.cpp"
#undef main
#undef GetClassObject
#undef DestroyObject

namespace {
HMODULE loaded = nullptr;
template <class Func> Func find_export(const char* name) {
    auto entry = GetProcAddress(loaded, name);
    if (!entry) throw std::runtime_error(std::string("missing Native API export: ") + name);
    return reinterpret_cast<Func>(entry);
}
struct Host final : IAddInDefBase {
    long depth = 0;
    bool ADDIN_API AddError(unsigned short,const WCHAR_T*,const WCHAR_T*,long) override { return false; }
    bool ADDIN_API Read(WCHAR_T*,tVariant*,long*,WCHAR_T**) override { return false; }
    bool ADDIN_API Write(WCHAR_T*,tVariant*) override { return false; }
    bool ADDIN_API RegisterProfileAs(WCHAR_T*) override { return false; }
    bool ADDIN_API SetEventBufferDepth(long n) override { depth=n; return true; }
    long ADDIN_API GetEventBufferDepth() override { return depth; }
    bool ADDIN_API ExternalEvent(WCHAR_T*,WCHAR_T*,WCHAR_T*) override { return false; }
    void ADDIN_API CleanEventBuffer() override {}
    bool ADDIN_API SetStatusLine(WCHAR_T*) override { return false; }
    void ADDIN_API ResetStatusLine() override {}
};
struct Library {
    Library() {
        wchar_t self[32768];
        DWORD n = GetModuleFileNameW(nullptr, self, static_cast<DWORD>(std::size(self)));
        require(n > 0 && n < std::size(self), "Cannot identify smoke executable");
        const auto dll = std::filesystem::path(std::wstring(self, n)).parent_path() / L"MCPHttpTransport.dll";
        loaded = LoadLibraryExW(dll.c_str(), nullptr, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
        if (!loaded) throw std::runtime_error("LoadLibraryExW failed: " + std::to_string(GetLastError()));
    }
    Library(const Library&)=delete;
    Library& operator=(const Library&)=delete;
    ~Library() { if (loaded) FreeLibrary(loaded); loaded = nullptr; }
    void close() {
        if (!FreeLibrary(loaded)) throw std::runtime_error("FreeLibrary refused");
        loaded = nullptr;
        require(!GetModuleHandleW(L"MCPHttpTransport.dll"), "Library remains loaded after cleanup");
    }
};

void preflight() {
    auto class_names = find_export<const WCHAR_T* (*)()>("GetClassNames");
    auto caps = find_export<AppCapabilities (*)(AppCapabilities)>("SetPlatformCapabilities");
    require(class_names() && std::wcscmp(class_names(), L"MCPHttpTransport") == 0, "Wrong component class name");
    require(caps(eAppCapabilitiesInvalid) == eAppCapabilitiesLast, "Wrong capabilities ABI");
    require(GetClassObjectByLoad(L"MCPHttpTransport", nullptr)==0, "Unexpected null-pointer factory result");
    IComponentBase* c = nullptr;
    Memory mem;
    Host host;
    require(GetClassObjectByLoad(L"MCPHttpTransport", &c)==1 && c, "Factory failed");
    try {
        require(c->Init(&host) && host.depth==1000, "Init or host callback failed");
        require(c->setMemManager(&mem), "Memory manager rejected");
        require(c->GetInfo()==2000 && c->GetNMethods()>=14, "Wrong virtual ABI");
        WCHAR_T* name = nullptr;
        require(c->RegisterExtensionAs(&name) && name && std::wcscmp(name,L"MCPHttpTransport")==0, "Wrong language extension registration");
        void* allocated=name;
        mem.FreeMemory(&allocated);
        const auto index=c->FindMethod(L"StartQueuedTLS");
        require(index==13 && c->GetNParams(index)==6, "Wrong TLS method ABI");
        c->Done();
    } catch (...) {
        DestroyObjectByLoad(&c);
        throw;
    }
    require(DestroyObjectByLoad(&c)==0 && !c, "DestroyObject did not reset the pointer");
}
} // namespace

extern "C" long GetClassObjectByLoad(const WCHAR_T* s, IComponentBase** c) {
    return find_export<decltype(&GetClassObjectByLoad)>("GetClassObject")(s,c);
}
extern "C" long DestroyObjectByLoad(IComponentBase** c) {
    return find_export<decltype(&DestroyObjectByLoad)>("DestroyObject")(c);
}

int main(int argc,char** argv) {
    static_assert(sizeof(void*)==8 && sizeof(WCHAR_T)==2,"Expected Windows x64 / UTF-16 ABI");
    try {
        if (argc==2 && std::string(argv[1])=="--check-load") {
            for (int i=0;i<4;i++) {
                Library lib;
                preflight();
                lib.close();
            }
            std::cout << "PASS 4 explicit Win64 load / NativeAPI virtual methods / unload cycles" << std::endl;
            return 0;
        }
        Library lib;
        preflight();
        const int ret=RunSyntheticFixture(argc,argv);
        lib.close();
        return ret;
    } catch (const std::exception& e) {
        std::cerr << "Win64 ABI smoke: " << e.what() << std::endl;
        return 1;
    }
}
