"""Revisit identities at explicit revisions and actual license/locator targets."""
from acquire import *
from manuals import manual,DOCS,content
from upstreams import PREFIX
from workflow import Flow,attach
from html.parser import HTMLParser

STORE="https://shop.standards.ie/en-ie/standards/ipc-7525c-2021-574516_saig_ipc_ipc_3201543/"
def standard():
    return source("IPC-7525C","standard","IPC",STORE,"C (2021-11)","catalog IPC-7525C:2021",
        "catalog only; contract G02; supersedes B; subsequent replacement unverified",
        "standard","stencil design; licensed access via catalog",index=False)

class Visible(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blocked=False
        self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag in ("style","script"):self.blocked=True
    def handle_endtag(self,tag):
        if tag in ("style","script"):self.blocked=False
    def handle_data(self,text):
        if not self.blocked and text.strip():self.parts.append(" ".join(text.split()))
def kicad(t):
    url="https://docs.kicad.org/9.0/en/pcbnew/pcbnew.html"
    code,b,h=t.fetch(url,{url})
    if code!=200:raise ValueError(str(code))
    if b"creativecommons.org/licenses/by/3.0" not in b:raise PermissionError("license")
    p=Visible()
    p.feed(b.decode())
    body="\n".join(p.parts)
    match=re.search(r"Documentation revision:\s*([0-9a-f]{7,40})",body)
    if not match or "annular" not in body.lower():raise ValueError("revision or section")
    d=source("kicad9","DFM","KiCad",url,"9.0/"+match[1],"PCB Editor / Board Setup / Constraints",
        "CC BY 3.0 | "+url+" Copyright","tool","KiCad rules and editor limits",etag=h.get("ETag"))
    return d,body,[]
def check(home):
    t=Transport(home)
    s=Flow(connect(t.home/"live.sqlite"),"live")
    s.ingest(standard())
    attach(s)
    audit=read_audits(t)
    pool={r["pmcid"]:r for r in lines(t.home/"papers.jsonl")}
    prior=t.home/"revisit.json"
    records=[x for x in json.loads(prior.read_text()) if all(x.get(k) for k in ["identity","version","citation","rights"])] if prior.exists() else []
    done={x["id"] for x in records}
    for key in ("placement","feeder-pick","vision","esp32-p4","package","layers","revision","pilot","output",
                "PMC11395713","PMC9954869","PMC6119856","esp32-s3-usb-bridge","esp32-s3-usb-otg","esp32-s3-lcd-ev-board"):
        if key in done:continue
        row=dict(id=key,at=utc())
        try:
            old=s.source(key)
            d,b,_=(manual(t,audit[DOCS[key][0]],key,set()) if key in DOCS else paper(t,pool[key],old["domain"]))
            row.update(domain=old["domain"],identity=d["url"]==old["url"],version=d["version"]==old["version"],
                citation=d["locator"]==old["locator"] and hashtext(b)==old["sha256"],rights=encode(d["rights"])==old["rights"])
            if key=="PMC11395713" and all(row.values()):
                s.checkpoint("pmc2",key,s.ingest(d,b))
        except Exception as e:row["error"]=type(e).__name__
        records.append(row)
        save(t.home/"revisit.json",records)
    for r in s.objects("github"):
        a=json.loads(r["payload"])
        if not a["testing"] or not a["dependencies"]:continue
        repo=a["repo"]
        if repo in done:continue
        row=dict(id=repo,domain="GitHub",at=utc())
        try:
            m=get(t,repo)
            lic=get(t,repo,"/license?ref="+a["rev"])
            row.update(identity=not m["private"] and not m["fork"] and not m["archived"] and m["full_name"].lower()==repo.lower(),
              version=lic["html_url"].split("/blob/")[-1].startswith(a["rev"]),
              rights=lic["sha"]==a["license_blob"] and lic["license"]["spdx_id"]==a["license_id"])
            checks=[]
            for k in ["dependencies","testing","ci"]:
                path=a[k][0]
                u=PREFIX+repo+"/contents/"+quote(path)+"?ref="+a["rev"]
                status,_,h=t.fetch(u,{u},method="HEAD")
                checks.append(status)
            row.update(checks=checks,citation=checks==[200]*3)
        except Exception as e:row["error"]=type(e).__name__
        records.append(row)
        save(t.home/"revisit.json",records)
        print(repo,row.get("checks"),row.get("error"),flush=True)
if __name__=="__main__":check(sys.argv[1])
