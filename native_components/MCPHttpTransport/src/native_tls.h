#pragma once
// Build-only TLS adapter for reviewed cpp-httplib v0.72.0 + OpenSSL.
// This file must be included after httplib.h and only for the explicit TLS target.
#include <openssl/crypto.h>
#include <openssl/evp.h>
#include <openssl/ssl.h>
#include <openssl/x509v3.h>
#include <array>
#include <filesystem>
#include <string_view>
#include <utility>
#ifdef _WIN32
#include <windows.h>
#include <aclapi.h>

#if !defined(OPENSSL_NO_AUTOLOAD_CONFIG) || !defined(OPENSSL_NO_DSO)
#error "Win64 native TLS must use reviewed static OpenSSL, with no-autoload-config no-dso no-module"
#endif
#else
#include <sys/stat.h>
#endif

namespace mcp {
namespace native_tls {
constexpr size_t body_limit = 64 * 1024;
using Digest = std::array<unsigned char,32>;

inline bool digits(std::string_view s) {
    return !s.empty() && s.find_first_not_of("0123456789") == std::string_view::npos;
}
inline bool ipv4(std::string_view in) {
    // Require canonical IPv4, no wildcard, unspecified/broadcast/multicast,
    // whitespace, interface names, DNS resolution or alternative number spellings.
    for (unsigned field=0; field<4; ++field) {
        const auto dot = in.find('.');
        if ((dot == std::string_view::npos) != (field == 3)) return false;
        const auto octet = in.substr(0,dot);
        if (!digits(octet) || octet.size()>3 || (octet.size()>1 && octet.front()=='0')) return false;
        unsigned n=0;
        for (auto c:octet) n=n*10U+static_cast<unsigned>(c-'0');
        if (n>255 || (field==0 && (n==0 || n>=224))) return false;
        if (field==3 && n==255) return false;
        if (field!=3) in.remove_prefix(dot+1);
    }
    return true;
}
inline bool token(std::string_view s) {
    return s.size()>=32 && s.size()<=160 &&
        s.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._~+/-")==std::string_view::npos;
}
inline bool digest(std::string_view value, Digest& result) {
    unsigned int n=0;
    return EVP_Digest(value.data(),value.size(),result.data(),&n,EVP_sha256(),nullptr)==1 && n==result.size();
}
inline bool authority_dns(const std::string& full, int port, std::string& host) {
    if (full.empty() || full.size()>259) return false;
    const auto selector = full.find(':');
    if (port==443 ? selector!=std::string::npos
                  : selector==std::string::npos || full.substr(selector+1)!=std::to_string(port))
        return false;
    host=full.substr(0,selector);
    if (host.size()>253 || host.find('.')==std::string::npos
        || host.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789-.")!=std::string::npos)
        return false;
    bool last_has_letter=false;
    for (size_t start=0;;) {
        size_t end=host.find('.',start);
        if (end==std::string::npos) end=host.size();
        if (end==start || end-start>63 || host[start]=='-' || host[end-1]=='-') return false;
        last_has_letter=host.find_first_of("abcdefghijklmnopqrstuvwxyz",start)<end;
        if (end==host.size()) break;
        start=end+1;
    }
    return last_has_letter;
}
#if defined(_WIN32)
inline bool private_windows_acl(const std::filesystem::path& file) {
    // Conservatively accept the process account, LocalSystem and local Administrators.
    // Unknown/callback/object allow ACEs are not interpreted as authorization.
    HANDLE token=nullptr;
    DWORD length=0;
    if (!OpenProcessToken(GetCurrentProcess(),TOKEN_QUERY,&token)) return false;
    GetTokenInformation(token,TokenUser,nullptr,0,&length);
    if (!length || length>65536) { CloseHandle(token); return false; }
    std::vector<unsigned char> buffer(length);
    const bool own=GetTokenInformation(token,TokenUser,buffer.data(),length,&length)!=0;
    CloseHandle(token);
    if (!own) return false;
    const auto* user=reinterpret_cast<const TOKEN_USER*>(buffer.data());
    auto trusted=[&](PSID sid) {
        return sid && IsValidSid(sid) && (EqualSid(sid,user->User.Sid) ||
            IsWellKnownSid(sid,WinLocalSystemSid) || IsWellKnownSid(sid,WinBuiltinAdministratorsSid));
    };
    PSID owner=nullptr;
    PACL dacl=nullptr;
    PSECURITY_DESCRIPTOR sd=nullptr;
    const DWORD result=GetNamedSecurityInfoW(const_cast<LPWSTR>(file.c_str()),SE_FILE_OBJECT,
        OWNER_SECURITY_INFORMATION|DACL_SECURITY_INFORMATION,&owner,nullptr,&dacl,nullptr,&sd);
    bool safe=result==ERROR_SUCCESS && trusted(owner) && dacl && IsValidAcl(dacl);
    if (safe) {
        for (DWORD i=0;i<dacl->AceCount && safe;++i) {
            void* p=nullptr;
            if (!GetAce(dacl,i,&p) || !p) { safe=false; break; }
            const auto* type=static_cast<const ACE_HEADER*>(p);
            if (type->AceFlags & INHERIT_ONLY_ACE) continue;
            if (type->AceType==ACCESS_DENIED_ACE_TYPE) continue;
            if (type->AceType!=ACCESS_ALLOWED_ACE_TYPE || type->AceSize<sizeof(ACCESS_ALLOWED_ACE)) { safe=false; break; }
            const auto* rule=static_cast<const ACCESS_ALLOWED_ACE*>(p);
            if (rule->Mask && !trusted(const_cast<DWORD*>(&rule->SidStart))) safe=false;
        }
    }
    if (sd) LocalFree(sd);
    return safe;
}
#endif

inline bool safe_pem_path(const std::string& raw, bool private_key) {
    namespace fs=std::filesystem;
    if (raw.empty() || raw.size()>4096 || raw.find_first_of("\r\n")!=std::string::npos
        || raw.find('\0')!=std::string::npos)
        return false;
    // OpenSSL file routines receive Windows narrow paths. Don't silently attempt
    // opening a different locale-derived filename.
    for (unsigned char c:raw) if (c<32 || c>126) return false;
    const fs::path file(raw);
    if (!file.is_absolute()) return false;
#if defined(_WIN32)
    const auto root=file.root_path().wstring();
    if (root.size()!=3 || root[1]!=L':' || GetDriveTypeW(root.c_str())!=DRIVE_FIXED) return false;
    if (raw.find(':',2)!=std::string::npos) return false; // no alternate data stream
#else
    (void)private_key;
#endif
    fs::path cursor=file.root_path();
    std::error_code e;
    for (auto& component:file.relative_path()) {
        if (component=="." || component==".." || component.empty()) return false;
        cursor/=component;
        const auto info=fs::symlink_status(cursor,e);
        if (e || fs::is_symlink(info)) return false;
#if defined(_WIN32)
        const auto attr=GetFileAttributesW(cursor.c_str());
        if (attr==INVALID_FILE_ATTRIBUTES || (attr & FILE_ATTRIBUTE_REPARSE_POINT)) return false;
#endif
    }
    const auto info=fs::status(file,e);
    if (e || !fs::is_regular_file(info)) return false;
#ifndef _WIN32
    if (private_key && (info.permissions() & (fs::perms::group_all | fs::perms::others_all))!=fs::perms::none)
        return false;
#endif
#if defined(_WIN32)
    if (private_key && !private_windows_acl(file)) return false;
#endif
    const auto size=fs::file_size(file,e);
    return !e && size>0 && size<=256U*1024U;
}
inline bool no_password(SSL_CTX* ctx) {
    SSL_CTX_set_default_passwd_cb(ctx, [](char*, int, int, void*) -> int { return 0; });
    return true;
}

inline bool init(httplib::tls::ctx_t c, const std::string& cert, const std::string& key, const std::string& host) {
    auto* ctx=static_cast<SSL_CTX*>(c);
    SSL_CTX_set_options(ctx, SSL_OP_NO_COMPRESSION | SSL_OP_NO_RENEGOTIATION | SSL_OP_NO_TICKET);
    SSL_CTX_set_session_cache_mode(ctx,SSL_SESS_CACHE_OFF);
    if (SSL_CTX_set_min_proto_version(ctx,TLS1_2_VERSION)!=1 ||
        SSL_CTX_set_num_tickets(ctx,0)!=1 || SSL_CTX_set_max_early_data(ctx,0)!=1 ||
        !no_password(ctx) || SSL_CTX_use_certificate_chain_file(ctx,cert.c_str())!=1 ||
        SSL_CTX_use_PrivateKey_file(ctx,key.c_str(),SSL_FILETYPE_PEM)!=1 ||
        SSL_CTX_check_private_key(ctx)!=1)
        return false;
    auto* leaf=SSL_CTX_get0_certificate(ctx);
    // Name must be SAN for the explicit authority; no CN fallback, no partial wildcards.
    return leaf && X509_check_host(leaf,host.c_str(),host.size(),
            X509_CHECK_FLAG_NEVER_CHECK_SUBJECT | X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS,nullptr)==1 &&
            X509_cmp_current_time(X509_get0_notBefore(leaf))<0 &&
            X509_cmp_current_time(X509_get0_notAfter(leaf))>0;
}

inline int verify_http(const httplib::Request& req, const std::string& configured_authority, const Digest& expected) {
    if (req.version!="HTTP/1.1" || req.get_header_value_count("Host")!=1 ||
        req.get_header_value("Host")!=configured_authority || req.has_header("Origin"))
        return 403;
    if (req.method!="POST" && req.method!="GET" && req.method!="DELETE") return 405;
    if (req.target!="/mcp" || req.path!="/mcp" || !req.params.empty()) return 404;
    if (req.get_header_value_count("Authorization")!=1) return 401;
    const auto auth=req.get_header_value("Authorization");
    std::string_view v(auth);
    constexpr std::string_view scheme="Bearer ";
    if (v.substr(0,scheme.size())!=scheme) return 401;
    v.remove_prefix(scheme.size());
    Digest seen{};
    if (!token(v) || !digest(v,seen) || CRYPTO_memcmp(seen.data(),expected.data(),expected.size())!=0)
        return 401;
    // Do not accept forwarding, alternate framing/body encodings, upgrade/WebSocket,
    // hidden GET bodies, or any legacy/REST. Bound plain JSON before body parser.
    if (req.has_header("Transfer-Encoding") || req.has_header("Content-Encoding") ||
        req.has_header("Trailer") || req.has_header("Expect") || req.has_header("Upgrade") ||
        req.get_header_value_count("Content-Length")>1)
        return 400;
    const auto length=req.get_header_value("Content-Length");
    if (req.has_header("Content-Length") && (!digits(length) || length.size()>6)) return 400;
    size_t n=0;
    for (auto c:length) n=n*10U+static_cast<unsigned>(c-'0');
    if (n>body_limit) return 413;
    if (req.method!="POST" && n!=0) return 400;
    if (req.method=="POST") {
        if (n==0) return 400;
        if (req.get_header_value_count("Content-Type")!=1) return 415;
        const auto type=req.get_header_value("Content-Type");
        if (type!="application/json" && type!="application/json; charset=utf-8") return 415;
    }
    return 0;
}
} // namespace native_tls

inline std::unique_ptr<httplib::Server> BuildNativeTLS(int port, const std::string& bind,
        const std::string& authority, const std::string& cert, const std::string& key, const std::string& bearer) {
    using namespace native_tls;
    std::string host;
    Digest secret{};
    if (port<1024 || port>65535 || !ipv4(bind) || !authority_dns(authority,port,host) ||
        !token(bearer) || !digest(bearer,secret) ||
        !safe_pem_path(cert,false) || !safe_pem_path(key,true))
        return {};
    auto server=std::make_unique<httplib::SSLServer>(
        [&](httplib::tls::ctx_t c){ return init(c,cert,key,host); });
    if (!server->is_valid()) return {};
    // A fixed small queue and total/per-wait deadlines; no dynamic worker growth.
    server->new_task_queue=[](){ return new httplib::ThreadPool(8,8,16); };
    server->set_payload_max_length(body_limit);
    server->set_read_timeout(4,0);
    server->set_write_timeout(5,0);
    server->set_keep_alive_max_count(1);
    server->set_pre_routing_handler([authority,secret](const httplib::Request& req, httplib::Response& res) {
        const int status=verify_http(req,authority,secret);
        if (!status) return httplib::Server::HandlerResponse::Unhandled;
        res.status=status;
        if (status==401) res.set_header("WWW-Authenticate","Bearer");
        res.set_header("Cache-Control","no-store");
        res.set_content(R"({"error":"Request refused"})","application/json");
        return httplib::Server::HandlerResponse::Handled;
    });
    return server;
}
} // namespace mcp
