# ROCTDOWN built-in HTTPS NativeAPI, review only

One EPF may load the component in the 1C process; no proxy, Python service,
bridge or extra runtime TLS DLL is part of this design. A 1C process must
actually be running on the intended host. Scheduling or a headless 1C server
registration is separate from network transport and was not implemented here.

The original v1.10.0 native component pins cpp-httplib 0.18.3. That version
is not eligible for serving a network address ([upstream advisory](https://github.com/advisories/GHSA-65rj-829h-6g8x)).
The optional build uses the patched HTTP stack [v0.72.0](https://github.com/yhirose/cpp-httplib/releases/tag/v0.72.0),
and pins its single header SHA-256:
`f80415b523826eba32ce12cbcea998e90b0af70074216335baa1b61c677e5ed6`.
The original non-TLS compile path does not acquire a new OpenSSL dependency.
In the **TLS build only**, legacy plaintext Start/StartQueued is loopback-only.

## API for ordinary 1C adapter

`StartQueuedTLS(port, bindIPv4, expectedAuthority, certChainPemPath, privateKeyPemPath, bearer) -> Bool`,
appended at NativeAPI index 13 (existing method IDs unchanged). This source
does not replace the previously packaged Windows DLL. A non-TLS build still
has the method but it returns false.

- Explicit interface IPv4 only, no wildcard or empty string, port 1024–65535.
  Bind/DNS/port must be selected on purpose. Never automatically expose the
  network even if the previous form was open.
- Use matching, lowercase, certificate DNS authority e.g.
  `mcp-ci.example.test:6443`; no scheme, path, tokens, or IP literal.
  TLS context is created before listen. The leaf SAN, validity and private key
  are checked. The **client** still validates CA chain and DNS identity.
- Use separate unpredictable 256-bit bearer from a secure generator.
  The listener stores only a digest; comparison uses CRYPTO_memcmp. No
  authorization header or token is included in queued 1C events. Only the
  internal successful StartQueuedTLS flag may bypass duplicate plaintext BSL
  auth; do not infer authorization in BSL from request fields.
- Exactly `/mcp`, HTTP/1.1 POST/GET/DELETE, without query or browser Origin.
  /health, legacy SSE routes, REST, upgrade and alternate request body framing
  are not exposed. Streamable HTTP SSE via the existing `/mcp` path is not a
  claim of implemented BSL lifecycle in this isolated transport test.
- TLS 1.2/1.3, explicit bounded listener pool and timeouts, max 64 KiB JSON.
  Invalid setup returns false, with no plaintext fallback. Stop wakes the queue,
  joins the listener, and destroys its TLS context.
- On Linux private key mode must not grant group or other permissions. On Win64
  source rejects UNC/maps/reparse points, and accepts only simple DACLs owned by
  the running account, LocalSystem or local Administrators with no extra allow
  trustees. Linux paths and Win64 narrow OpenSSL paths must be local and ASCII.
  Use an OS-protected directory (including parents); these path preflights are
  **not** a race-free guarantee against hostile directory owners. Win64 ACL
  behavior is awaiting actual Windows execution.

## Windows x64 build recipe (not yet run here)

1. Build on a disposable standard Win64 build environment with VS 2022 (MSVC
   Desktop C++ tools), CMake 3.24+, Perl and NASM. Obtain the immutable official
   [OpenSSL 3.5.10 release](https://github.com/openssl/openssl/releases/tag/openssl-3.5.10).
   The official GitHub release API publishes asset SHA-256
   `809c73022dfbda5dc7c6c6908cb838d59cbbace61c02f4e6b5cbf0b3c456ca03`.
   Confirm this with the [official release signature and key](https://openssl-library.org/source/).
   Separately obtain the httplib v0.72.0 source header and verify the pin above.
2. In an x64 Developer Command Prompt run from OpenSSL's extracted tree
   using a new local prefix (build-time only):

   ```bat
   perl Configure VC-WIN64A no-shared no-pinshared no-atexit no-autoload-config no-dso no-module no-engine no-legacy no-tests no-docs no-comp no-quic --prefix=C:\build\openssl-3510
   nmake
   nmake install_dev
   ```

3. Configure the component using that exact static prefix and reviewed header:

   ```bat
   cmake -S native_components/MCPHttpTransport -B build/native-tls-x64 -A x64 ^
     -DMCPHTTPTRANSPORT_NATIVE_TLS=ON -DMCPHTTPTRANSPORT_TLS_ABI_SMOKE=ON ^
     -DMCPHTTPTRANSPORT_TLS_HTTPLIB_HEADER=C:\build\reviewed\httplib.h ^
     -DOPENSSL_ROOT_DIR=C:\build\openssl-3510
   cmake --build build/native-tls-x64 --config Release
   dumpbin /headers build\native-tls-x64\Release\MCPHttpTransport.dll
   dumpbin /exports build\native-tls-x64\Release\MCPHttpTransport.dll
   dumpbin /dependents build\native-tls-x64\Release\MCPHttpTransport.dll
   ```

   Require x64 PE, exact NativeAPI exports from `MCPHttpTransport.def`,
   no imported OpenSSL/vcruntime/MinGW DLLs, and four successful clean process
   loads/reloads before embedding. The `find_package` request is static and
   exact version, but only reviewing the import table proves correct linkage.
4. Use a disposable workstation only. With trusted build-time openssl CLI and
   Python installed, run the ordinary TCP/TLS test:
   `python native_components/MCPHttpTransport/tests/native_tls_check.py build/native-tls-x64/Release/roctdown_tls_abi_smoke.exe`.
   The script provisions only ephemeral local certificates, keys and a
   127.0.0.2 listener; Python is a test tool, not a component requirement.
   Then verify explicit DACL refusal on an unsafe synthetic private key,
   insecure bind refused, accepted key in the proper DTO, repeated unload,
   and exact BSL runtime handshake from a second test computer. Be wary of
   different 1C platform/compatibility modes. Require actual Win64/UПП
   synthetic checks and keep disabled features disabled.

## What was actually run

Linux x64, OpenSSL 3.5.10 from distro's static archives, cpp-httplib pinned
v0.72.0, GNU g++17. NativeAPI shared-object ABI test delivered exactly one
authorized synthetic request through the real queue and suppressed its
credential. TLS 1.2 and 1.3, untrusted certificate refusal, wrong name/key,
legacy/plaintext refusal, wildcard refusal, role token acceptance, Stop/rebind
and no external libssl/libcrypto imports. No data object, real workstation,
production port, Windows DLL or 1C runtime was used. Linux distro libraries
are not the proposed restricted Win64 TLS library build.
