"""Generate private versioned ledgers, and a narrowly scoped public audit summary."""
from collections import Counter
from transport import Path,utc,lines,save,Transport
from store45 import connect,FIELDS,encode,json,digest,HERE,hashtext
from workflow import Flow,group
from acquire import read_audits
import sys,subprocess,platform,sqlite3

def ledgers(home,s):
    # Operator-only metadata views exclude all acquired body text.
    counts={}
    for table in ("source","object","candidate","label","event","checkpoint","relation"):
        rows=s.rows("SELECT * FROM "+table+" WHERE project=? ORDER BY rowid")
        content="".join(encode(dict(schema="0.2.45",table=table,row=r))+"\n" for r in rows)
        (home/(table+".jsonl")).write_text(content,encoding="utf8",newline="")
        counts[table]=dict(n=len(rows),sha256=hashtext(content))
    save(home/"manifest.json",counts)

def report(folder):
    t=Transport(folder)
    home=t.home
    s=Flow(connect(home/"live.sqlite",True),"live")
    def read(name):return json.loads((home/(name+".json")).read_text(encoding="utf8"))
    if s.db.execute("pragma integrity_check").fetchone()[0]!="ok" or s.db.execute("pragma foreign_key_check").fetchall():
        raise RuntimeError("integrity")
    ledgers(home,s)
    domains={}
    for dom in ("SMT","DFM","NPI","part","GitHub","PCB","standard"):
        data=s.rows("SELECT id,state,publisher,sha256 FROM source WHERE project=? AND domain=?",dom)
        indexed=[x for x in data if x["state"]=="index"]
        body=[x for x in data if x["state"]=="pending"]
        domains[dom]=dict(sources=len(data),metadata_only=len(indexed),searchable_pending=len(body),
           publishers_with_text=len(set(x["publisher"] for x in body)),unique_hashes=len(set(x["sha256"] for x in data)))
    for r in s.rows("SELECT id,sha256,body FROM source JOIN evidence USING(project,id) WHERE project=?"):
        if r["sha256"]!=hashtext(r["body"]):raise RuntimeError("evidence digest")
    audit=read_audits(t)
    reasons=Counter(a.get("error") or ("mirror" if a.get("mirror") else "license unresolved" if
       a.get("license_id") in (None,"NOASSERTION") else "archived" if a.get("archived") else "indexed") for a in audit.values())
    trace=list(lines(home/"requests.jsonl"))
    stats={}
    for x in trace:
        host=x["url"].split('/')[2]
        st=stats.setdefault(host,dict(first=x["utc"],requests=0,http=Counter(),error=Counter(),tls=Counter(),
                  dns_public=0,tcp=0,host_chain_ok=0,ms=0))
        st["last"]=x["utc"]
        st["requests"]+=1
        if x.get("http"):st["http"][x["http"]]+=1
        if x.get("error"):st["error"][x["error"]]+=1
        if x.get("tls"):st["tls"][x["tls"]]+=1
        st["dns_public"]+=int(x.get("public",False))
        st["tcp"]+=int(x.get("tcp",False))
        st["host_chain_ok"]+=int(x.get("validated",False))
        st["ms"]+=x["ms"]
    evidence=dict(generated=utc(),schema="0.2.45",python=platform.python_version(),sqlite=sqlite3.sqlite_version,
        by_domain=domains,objects={k:len(s.objects(k)) for k in FIELDS},github_exclusions=reasons,
        revisits=read("revisit"),verified_static=read("engineering"),boards=read("boards"),
        first_board_attempt=read("boards1"),network=stats,retest=read("final-crosscheck"),
        live=read("blind-results"),incremental=s.rows("SELECT batch,outcome,count(*) n FROM checkpoint WHERE project=? GROUP BY batch,outcome"),
        rules_pending=len(s.candidates()),labels=s.rebuild(),release=False,trained=False,
        checks={"integrity":"ok","unresolved_fk":0},production_test="NOT_RUN")
    for cmd in ("verify.py","test45.py"):
        res=subprocess.run([sys.executable,"-B",cmd],capture_output=True,cwd=HERE,check=True)
        evidence[cmd]=json.loads(res.stdout)
    save(home/"public.json",evidence)
    return domains
if __name__=="__main__":print(report(sys.argv[1]))
