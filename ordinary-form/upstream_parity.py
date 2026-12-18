#!/usr/bin/env python3
"""ROCTUP v1.10.0 ordinary-mode source parity. Not a 1C interpreter.
No network, package install, database, external component, or configuration write.
Inputs: git checkout with the upstream commit; optional read-back ordinary Form.obj.bsl.
"""
import argparse, hashlib, json, re, subprocess, sys
from dataclasses import dataclass
from pathlib import Path

REV = "ca14a987fa642c8268f77ff2b1ea78716658b1c8"
BASE = "1c/MCPToolkit/MCPToolkit"
OBJECT = BASE + "/Ext/ObjectModule.bsl"
PIN = "2cd671325e347f64dfae1b3d01bcba78b714c05f0dd715566c846072d4727f94"
WIRES = """ТокенЗапросаРазрешен ОшибкаAcceptSSE РазобратьMCPPost НайтиСтарейшуюМСПСессию
ПодготовитьРезультатInitialize СформироватьJSONRPCОтвет СформироватьJSONRPCОшибку""".split()
# Auditable cap independent of the graph: accidental new calls are not automatically imported.
WIRE_ALLOWED = WIRES + """ПолучитьЗначениеОбъекта ВалидныйФорматСессии ОшибкаAcceptPOST
ОшибкаПротоколВерсию ОшибкаСессию ПрочитатьJSON2 jsonПрочитатьИнициализация
НастройкаАвтоматическоеПриведениеОбъектаКСтруктуре jsonПрочитать
jsonПрочитатьПропуститьФорматирование jsonПрочитатьСтроку ЗаписатьJSON2
jsonЗаписатьИнициализация jsonЗаписать jsonЗаписатьСтроку
НастройкаМаскированиеКириллицы НастройкаПолноеМаскированиеСимволов""".split()
CHECK_ROOTS = {
    "query_read": "ВыполнитьЗапрос", "metadata_list": "ПолучитьСписокМетаданных",
    "metadata_summary": "ПолучитьСводкуМетаданных", "metadata_detail": "ПолучитьДетальныеМетаданные",
    "metadata_full": "ПолучитьМетаданные", "access_rights": "ПолучитьПраваДоступа",
}
DECL = re.compile(r"(?mi)^[ \t]*(?:Асинх[ \t]+)?(Функция|Процедура)[ \t]+(\w+)[ \t]*\(")
END = re.compile(r"(?mi)^[ \t]*Конец(Функции|Процедуры)\b[^\n]*")
# Keep newlines and offsets; BSL doubles literal quotes. String matches from quote to quote
# including vertical-bar continuation lines; line-comment matches cannot cross to next line.
NONCODE = re.compile(r'"(?:[^"]|"")*"|//[^\n]*')
CALL = re.compile(r"(?<![\w.])(\w+)\s*\(")
FIELDS = re.compile(r"\b(?:КонтекстРантайма|Рантайм)\s*\.\s*(\w+)",re.I)

def digest(b): return hashlib.sha256(b).hexdigest()
def fail(msg): raise ValueError(msg)
def git(repo, *args): return subprocess.check_output(["git","-C",str(repo),*args])
def mask(t): return NONCODE.sub(lambda m: re.sub(r"[^\n]"," ",m.group()),t)
def folded(xs): return {x.casefold() for x in xs}
def filehash(b): return digest(b.replace(b"\r\n",b"\n"))
@dataclass
class Entry:
    name:str; start:int; end:int; decl:bool; src:str; code:str; before:str

def parse(raw):
    t = raw.decode("utf-8-sig").replace("\r\n","\n")
    c = mask(t)
    st = list(DECL.finditer(c)); en = list(END.finditer(c))
    if len(st)!=len(en): fail("unbalanced routine declarations")
    lines=[0]
    lines += [n+1 for n,ch in enumerate(c) if ch=="\n"]
    from bisect import bisect_right
    out={};last=0
    for s,e in zip(st,en):
        k=s[2].casefold()
        if s.start()<last or e.start()<=s.start() or (s[1].casefold()=="функция")!=(e[1].casefold()=="функции") or k in out:
            fail("overlap, duplicate or wrong end: "+k)
        # Match the terminator itself, not end-of-line whitespace or explanatory comments.
        end=re.compile(r"[ \t]*Конец(?:Функции|Процедуры)\b",re.I).match(c,e.start()).end()
        code=c[s.start():end]
        head=code.index(')')
        tail=code[head+1:]; exported=re.match(r"[ \t]*Экспорт\b",tail,re.I) is not None
        before = c[last:s.start()]
        out[k]=Entry(s[2],bisect_right(lines,s.start()),bisect_right(lines,end-1),exported,
                     t[s.start():end],code[head+1:],before)
        last=end
    return out

def graph(entries):
    return {k:folded(CALL.findall(x.code))&entries.keys() for k,x in entries.items()}

def reach(g,names):
    q=list(folded(names)); seen=set()
    while q:
        k=q.pop()
        if k not in g: fail("undefined root "+k)
        if k in seen: continue
        seen.add(k);q.extend(g[k]-seen)
    return seen

def wire(entries):
    g=graph(entries); ns=reach(g,WIRES)
    if ns!=folded(WIRE_ALLOWED): fail("wire dependency pin mismatch "+repr(sorted(ns^folded(WIRE_ALLOWED))))
    # No execution, listeners, data access, or special user privileges in the library slice.
    forbidden = re.compile(r"(?ui)\b(Выполнить|Вычислить|УстановитьПривилегированныйРежим|НачатьТранзакцию|УстановитьБезопасныйРежим|ПодключитьВнешнююКомпоненту|ПолучитьИзВременногоХранилища)\s*\(|\bНовый\s+(Запрос|HTTPСоединение|Файл)\b")
    for k in ns:
        if forbidden.search(entries[k].code): fail("unexpected runtime operation in wire slice: "+k)
        if re.search(r"(?mi)^[ \t]*#",entries[k].code): fail("conditional build boundary in wire slice")
    return ns

def verify(entries,actual,roots):
    other=parse(actual)
    if not roots: fail("empty policy")
    return {entries[k].name: ("missing" if k not in other else
                              "modified" if entries[k].src!=other[k].src else "exact")
            for k in sorted(roots)}

def getcore(repo):
    raw=(repo/OBJECT).read_bytes()
    if filehash(raw)!=PIN: fail("upstream object pin mismatch")
    return parse(raw)

def classified(entries,mode):
    g=graph(entries)
    for k,e in entries.items():
        mods=re.findall(r"(?mi)^[ \t]*&(\w+)",e.before)
        yield {"name":e.name,"start":e.start,"end":e.end,"export":e.decl,
               "origin":mode,"directive":mods[-1] if mods else None,
               "source_lf_sha256":digest(e.src.encode()),"local_calls":[entries[d].name for d in sorted(g[k])],
               "context_fields":sorted(set(FIELDS.findall(e.code))),
               "dynamic_calls":bool(re.search(r"\b(?:Вычислить|Выполнить)\s*\(",e.code,re.I))}
def inventory(repo):
    obj=getcore(repo); g=graph(obj); wr=wire(obj)
    paths=git(repo,"ls-tree","-r","--name-only","-z",REV,"--",BASE).decode().split("\0")
    result={"tag":"1.10.0","commit":REV,"modules":{},"object_method_closures":{},
            "wire_slice":[obj[k].name for k in sorted(wr)],
            "limitations":"Static, module-local named calls only; no platform, form event/metadata, dynamic invocation or RLS runtime proof."}
    for path in sorted(p for p in paths if p.endswith(".bsl")):
        raw=git(repo,"show",REV+":"+path); entries=parse(raw)
        origin=("object" if path==OBJECT else "managed-form")
        result["modules"][path]={"raw_sha256":digest(raw),"lf_sha256":filehash(raw),"routines":list(classified(entries,origin))}
    for key,name in CHECK_ROOTS.items():
        result["object_method_closures"][key]=[obj[k].name for k in sorted(reach(g,[name]))]
    return result

def cli():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("repo",type=Path)
    p.add_argument("--inventory",action="store_true",help="emit all six modules, routine hashes, local graph")
    p.add_argument("--emit-wire",action="store_true",help="emit ONLY vetted upstream helpers (not a server)")
    p.add_argument("--compare",type=Path,help="read-back ordinary BSL, not EPF outer container")
    p.add_argument("--require",choices=["wire","query_read"],default="wire")
    a=p.parse_args()
    if [a.inventory,a.emit_wire,a.compare is not None].count(True)>1: p.error("choose one output mode")
    e=getcore(a.repo); w=wire(e)
    if a.inventory: print(json.dumps(inventory(a.repo),ensure_ascii=False,indent=2)); return 0
    if a.emit_wire: print("\n\n".join(x.src for k,x in e.items() if k in w)); return 0
    if a.compare:
        ns=w if a.require=="wire" else reach(graph(e),[CHECK_ROOTS[a.require]])
        report=verify(e,a.compare.read_bytes(),ns)
        print(json.dumps(report,ensure_ascii=False,indent=2))
        return 0 if all(v=="exact" for v in report.values()) else 1
    print(f"{REV}: {len(e)} object routines, {sum(x.decl for x in e.values())} exported, {len(w)} vetted wire routines")
    for key,name in CHECK_ROOTS.items(): print(key, len(reach(graph(e),[name])))
    return 0
if __name__=="__main__": sys.exit(cli())
