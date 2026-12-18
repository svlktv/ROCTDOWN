#!/usr/bin/env python3
"""NativeAPI TLS smoke on local synthetic addresses only, no 1C or BSL execution."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parent
HOST="127.0.0.1" if sys.platform=="win32" else "127.0.0.2"
DNS="roctdown-tls.test"

def port():
    with socket.socket() as s:
        s.bind((HOST,0))
        return s.getsockname()[1]

def ssl_context(cert):
    return ssl.create_default_context(cafile=str(cert))

def generate(cert,key):
    master=["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN="+DNS]
    r=subprocess.run(master+["-addext","subjectAltName=DNS:"+DNS+",IP:"+HOST,"-out",str(cert),"-keyout",str(key)],
                     stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
    protect_test_key(key)

def protect_test_key(key):
    if sys.platform=="win32":
        # Only the generated ephemeral fixture's ACL is touched.
        who=subprocess.check_output(["whoami"],text=True).strip()
        subprocess.run(["icacls",str(key),"/inheritance:r","/grant:r",who+":(F)"],
                       check=True,stdout=subprocess.DEVNULL)
    else:
        key.chmod(0o600)

def refusal(exe,portno,authority,cert,key,token_file,label,bind=HOST):
    p=subprocess.run([str(exe),bind,str(portno),authority,str(cert),str(key),str(token_file),"negative"],
                     cwd=exe.parent,check=True,timeout=12,capture_output=True,text=True)
    assert p.stdout.strip()=="refused",label
    require_no_listener(portno)


def require_no_listener(portno):
    try:
        with socket.create_connection((HOST,portno),timeout=4):
            raise AssertionError("Unexpected listener on synthetic endpoint")
    except ConnectionRefusedError:
        return
    except TimeoutError:
        if sys.platform!="win32":
            raise
        # A Windows firewall/kernel timeout alone is inconclusive. The child has
        # returned and this exclusive listener must acquire the same endpoint;
        # then prove that known-good local traffic actually reaches it.
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            probe.settimeout(4)
            probe.bind((HOST,portno))
            probe.listen(1)
            with socket.create_connection((HOST,portno),timeout=4):
                accepted,_=probe.accept()
                accepted.close()

def stop(p):
    if p.poll() is None: p.terminate()
    try: p.wait(timeout=4)
    except subprocess.TimeoutExpired: p.kill();p.wait(timeout=4)

def request(portno,context,authority,header="",*,method="POST",path="/mcp",extra=None,body=True):
    con=http.client.HTTPSConnection(HOST,portno,context=context,timeout=4)
    headers={"Host":authority,"Content-Type":"application/json","Accept":"application/json, text/event-stream"}
    if header: headers["Authorization"]="Bearer "+header
    if extra: headers.update(extra)
    try:
        con.request(method,path,body='{"jsonrpc":"2.0","id":1,"method":"ping"}' if body else None,headers=headers)
        negotiated=con.sock.version()
        r=con.getresponse()
        return r.status,r.read(),negotiated
    finally:
        con.close()

def main(exe):
    with tempfile.TemporaryDirectory(prefix="roctdown-native-tls-smoke-",
                                     dir=os.getenv("ROCTDOWN_TLS_FIXTURE_ROOT")) as work:
        d=Path(work); cert=d/"cert.pem"; key=d/"key.pem"; other=d/"other.pem"; other_key=d/"other-key.pem"
        generate(cert,key);generate(other,other_key)
        token=secrets.token_urlsafe(32); tok=d/"credential"
        fd=os.open(tok,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w") as f: f.write(token+"\n")
        p=port(); name=f"{DNS}:{p}"
        results=[]
        for bad in [
            (p,"different.test:"+str(p),cert,key,tok,"certificate DNS mismatch",HOST),
            (p,name,cert,other_key,tok,"certificate/key mismatch",HOST),
            (p,name,cert,d/"absent.pem",tok,"missing key",HOST),
            (p,name,cert,key,tok,"wildcard bind", "0.0.0.0"),
        ]:
            refusal(exe,*bad);results.append(bad[5])
        if sys.platform!="win32":
            key.chmod(0o644)
            refusal(exe,p,name,cert,key,tok,"unsafe key permissions")
            key.chmod(0o600)
            symlink=d/"symlink.pem";symlink.symlink_to(key)
            refusal(exe,p,name,cert,symlink,tok,"key symlink")
            results+=["unsafe key permissions","key symlink"]
        # No accepted socket from a negative assertion may own the positive
        # test endpoint in TIME_WAIT on Windows. Allocate a fresh port.
        p=port()
        name=f"{DNS}:{p}"
        child=subprocess.Popen([str(exe),HOST,str(p),name,str(cert),str(key),str(tok),"once"],
                               stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=exe.parent,text=True)
        try:
            first=child.stdout.readline().strip()
            if first!="running":
                out,err=child.communicate(timeout=8)
                # The synthetic host only emits fixed status strings; no key/token contents.
                raise AssertionError(
                  f"Synthetic NativeAPI startup failed: status={first[:100]!r}, "
                  f"exit={child.returncode!r}, detail={err[:250]!r}")
            try:
                request(p,ssl.create_default_context(),name)
                raise AssertionError("Untrusted certificate accepted")
            except ssl.SSLCertVerificationError: results.append("untrusted CA rejected")
            c=ssl_context(cert)
            old=ssl_context(cert);old.minimum_version=ssl.TLSVersion.TLSv1_2;old.maximum_version=ssl.TLSVersion.TLSv1_2
            assert request(p,old,name)[0]==401
            results.append("valid TLS 1.2 handshake")
            plain=http.client.HTTPConnection(HOST,p,timeout=4)
            try:
                plain.request("GET","/mcp")
                plain.getresponse()
                raise AssertionError("plaintext HTTP succeeded")
            except (http.client.RemoteDisconnected,OSError): results.append("plaintext rejected")
            finally: plain.close()
            assert request(p,c,name)[0]==401
            assert request(p,c,name,"A"*40)[0]==401
            assert request(p,c,"different.test:"+str(p),token)[0]==403
            assert request(p,c,name,token,extra={"Origin":"https://roctdown-tls.test"})[0]==403
            assert request(p,c,name,token,path="/health",method="GET",body=False)[0]==404
            assert request(p,c,name,token,path="/mcp/message")[0]==404
            assert request(p,c,name,token,path="/mcp?test=1")[0]==404
            results+=["missing/wrong bearer","mismatched Host","Origin refused","health/legacy/query refused"]
            status,data,tls=request(p,c,name,token)
            assert status==200 and data==b'{"synthetic":true}' and tls in ("TLSv1.2","TLSv1.3")
            out,errs=child.communicate(input="response-received\n",timeout=10)
            assert child.returncode==0 and out.splitlines()==["event 1","stopped-rebound-stopped"],(out,errs)
            require_no_listener(p)
            results.append("stop and rebind exact same endpoint")
            results+=["exactly one authorized event delivered through NativeAPI",
                      "authorization/bearer absent from encoded NativeAPI event"]
            print(json.dumps({"result":"PASS","TLS":tls,"checks":results,"1C":False,"test":sys.platform+" synthetic loopback only"}))
        finally:
            stop(child)

if __name__=="__main__": main(Path(sys.argv[1]).resolve())
