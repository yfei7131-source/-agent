"""Controlled ingestion. Source bodies and audit details remain outside the repository."""
import re, json, sys,sqlite3, hashlib,xml.etree.ElementTree as ET
from transport import Transport,utc,lines,save,Path
from store45 import Store,connect,rights,hashtext,encode,digest
from papers import ROOT
from upstreams import get,quote,REPOS

CHOICE={
"SMT":"5456432 12654156 8235500 6835952 13609102 6190031 11435804 10386478 9025100 11436030 9954869 9320656 9448760 9735467 13567207 8347834 12653441 11888845 11263390 9307836 13414090",
"DFM":"11395713 10819676 13720271 12627585 11723001 11595679 11795051 8512263 8952574 12992108 13469679 7693744",
"NPI":"6119856 5570359 11175230 13594911 10217640 7512425 13597355 10665736 9701789 6407850 6164126"
}
def source(key,domain,pub,url,version,loc,basis,kind,condition,lang="en",region="UNKNOWN",index=True,family=None,etag=None):
    return dict(id=key,domain=domain,publisher=pub,region=region,language=lang,url=url,version=version,
      locator=loc,family=family or key,rights=rights(basis,"discover download index derive commercial" if index else "discover"),
      collected=utc(),kind=kind,applicability=condition,unit="as published; no threshold",etag=etag)

def text(node):
    return " ".join("".join(node.itertext()).split()) if node is not None else ""
def paper(t,meta,domain):
    key=meta["pmcid"]
    if not re.fullmatch("PMC[0-9]+",key) or key[3:] not in CHOICE[domain].split() or meta["isOpenAccess"]!="Y":
        raise PermissionError()
    base="https://pmc-oa-opendata.s3.amazonaws.com/"+key+".1/"+key+".1"
    info=base+".json"
    status,raw,_=t.fetch(info,{info})
    if status!=200:raise ValueError(str(status))
    facts=json.loads(raw)
    if facts.get("is_retracted") is not False or facts.get("license_code")!="CC BY" or not facts["is_pmc_openaccess"]:
        raise PermissionError("metadata")
    url=base+".xml"
    status,b,h=t.fetch(url,{url})
    if status!=200:raise ValueError(str(status))
    if b"<!ENTITY" in b.upper():raise ValueError("entity")
    root=ET.fromstring(b)
    front=root.find("front/article-meta")
    if front is None or root.get('article-type') in ('retraction','correction'):raise ValueError("type")
    ids=[text(x) for x in front.findall("article-id")]
    if key not in ids and key[3:] not in ids:raise ValueError("identity")
    doi=meta["doi"]
    if not doi or doi.lower() not in [s.lower() for s in ids]: raise ValueError("DOI")
    lic=front.find("permissions/license")
    link=lic.get("{http://www.w3.org/1999/xlink}href","") if lic is not None else ""
    match=re.search(r'https?://creativecommons.org/licenses/by/[234]\.0/?',link+" "+text(lic))
    if not match:raise PermissionError("license")
    pub=text(root.find("front/journal-meta/publisher/publisher-name"))
    region="Europe" if any(k in pub for k in ("MDPI","Springer Nature","Frontiers Media")) else "UNKNOWN"
    title=text(front.find("title-group/article-title"))
    paragraphs=[text(x) for x in root.findall("body//p") if len(text(x))>40]
    if not title or not pub or not paragraphs:raise ValueError("body")
    body=title+"\n"+"\n".join(paragraphs)
    d=source(key,domain,pub,url,meta['pubYear']+"/"+doi,"JATS body//p (>=41 chars), 1-"+str(len(paragraphs)),
           match[0]+" | "+key+"/front/article-meta/permissions/license","research",
           title,family=doi.lower(),region=region,etag=h.get("ETag"))
    return d,body,[]

def read_audits(t):
    return {a["repo"]:a for name in ["audit","more"] for a in lines(t.home/(name+".jsonl"))}
def import_repos(t,s):
    for repo,a in read_audits(t).items():
        if a.get("error") or not a.get("license") or a.get("mirror") or a["archived"] or a["license_id"] in (None,"NOASSERTION"):continue
        key=repo.replace("/","-")
        d=source(key,"GitHub",repo.split("/")[0],"https://github.com/"+repo,a["rev"],a["license"],
             a["license_id"]+" "+a["license_blob"],"software",a["fit"],index=False)
        d.update(collected=a["utc"])
        s.ingest(d,objects=[("github",key,a)])
def batch(t,s,name,items,fetch):
    done=s.done(name)
    for key,item in items:
        if key in done:continue
        try:
            d,body,objs=fetch(*item)
            status=s.ingest(d,body,objs)
        except sqlite3.IntegrityError as e:
            status="duplicate" if "UNIQUE" in str(e) else "integrity"
        except Exception as e:
            if isinstance(e,PermissionError) and str(e) in ("license","license review","metadata"):
                s.withdraw(key)
            status=type(e).__name__+(" "+str(e) if type(e) in (ValueError,PermissionError) and re.fullmatch(r'[\w ]{1,40}',str(e)) else "")
        s.checkpoint(name,key,status)
        print(name,key,status,flush=True)
        if status.startswith("BlockingIOError"):break

def run(home,name,stage):
    t=Transport(home)
    db=connect(t.home/"live.sqlite")
    s=Store(db,"live")
    if stage=="papers":
        pool={r['pmcid']:r for r in lines(t.home/"papers.jsonl")}
        items=[(i,(t,pool[i],domain)) for domain,c in CHOICE.items() for n in c.split() if (i:="PMC"+n) in pool]
        batch(t,s,name,items,paper)
    if stage=="repo":import_repos(t,s)
    if stage=="docs":
        from manuals import manuals
        manuals(t,s,name)
    db.close()
if __name__=="__main__":run(*sys.argv[1:])
