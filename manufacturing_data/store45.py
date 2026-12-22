"""Project-scoped SQLite store. Only trusted local operators ingest data."""
import sqlite3, json, hashlib, re, math
from pathlib import Path
from data import encode,digest,words,Catalog
from transport import utc

HERE=Path(__file__).resolve().parent
FIELDS={
    "DFM":"layer geometry process capability boundary measurement",
    "SMT":"material step equipment window unit defect verification",
    "NPI":"board version variant change stage required open",
    "stencil":"pad aperture thickness assumptions ratio spi",
    "github":"repo rev license pushed archived testing fit limit",
    "part":"maker mpn package revision land assembly",
    "quality":"failure characteristic metric sample control",
    "machine":"maker model configuration capability anomaly repair",
    "case":"anonymous conditions observation hypothesis cause action retest status links"
}
USES="discover download index derive commercial redistribute train".split()
def rights(basis,allow="discover"):
    return {k:dict(allowed=k in allow.split(),evidence=basis) for k in USES}
def permit(r,*uses):
    return all(r[k]["allowed"] is True and r[k]["evidence"].strip() for k in uses)
def connect(path,readonly=False):
    db=sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro" if readonly else path,uri=readonly)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    v=db.execute("PRAGMA user_version").fetchone()[0]
    if readonly: db.execute("PRAGMA query_only=ON")
    if not v and not readonly: db.executescript((HERE/"001.sql").read_text())
    elif v!=1: raise ValueError("schema version")
    return db
def hashtext(text):
    return hashlib.sha256(text.encode()).hexdigest()
def split(family):
    group=int(digest(family)[:8],16)%10
    return "test" if group>=8 else "validation" if group>=6 else "train"
class Store:
    def __init__(self,db,project):
        if not re.fullmatch('[A-Za-z0-9_-]{1,64}',project): raise ValueError('project')
        self.db,self.p=db,project
    def rows(self,sql,*params):
        return [dict(r) for r in self.db.execute(sql,(self.p,*params))]
    def source(self,key):
        return next(iter(self.rows("SELECT * FROM source WHERE project=? AND id=?",key)),None)
    def event(self,key,action,old=None,new=None):
        self.db.execute("INSERT INTO event(project,id,at,action,previous,current) VALUES(?,?,?,?,?,?)",
            (self.p,key,utc(),action,old,new))
    def clear(self,key):
        for table in ("object","evidence"):
            self.db.execute(f"DELETE FROM {table} WHERE project=? AND id=?",(self.p,key))
    def withdraw(self,key):
        with self.db:
            old=self.source(key)
            if not old or old["state"]=="withdrawn": return False
            self.clear(key)
            self.db.execute("UPDATE source SET state='withdrawn',reviewer=NULL WHERE project=? AND id=?",(self.p,key))
            self.event(key,"withdraw",old["revision"])
            return True
    def ingest(self,d,body="",objects=(),restore=False):
        d=dict(d)
        key=d["id"]
        old=self.source(key)
        if old and old["state"]=="withdrawn" and not restore: raise ValueError("withdrawal tombstone")
        r=d["rights"]
        if not permit(r,"discover") or (body and not permit(r,"download","index")):
            self.withdraw(key)
            raise PermissionError("rights")
        if self.p=="live" and d["kind"] in ("synthetic","hypothesis"): raise ValueError("fixture")
        if old and old["kind"]=="standard" and body:raise PermissionError("standard")
        if old and old["state"]!="withdrawn" and old["url"]!=d["url"] and old["family"]!=d["family"]:
            raise ValueError("identifier collision")
        if body and d["kind"]=="standard": raise PermissionError("standard index only")
        if any(not str(d[k]).strip() for k in "id family domain publisher version locator url applicability unit".split()):
            raise ValueError("required field")
        d.update(project=self.p,rights=encode(r),state="pending" if body else "index",reviewer=None)
        stable={k:v for k,v in d.items() if k not in ("collected","etag","reviewer","state")}
        d.update(sha256=hashtext(body) if body else digest(stable),hash_scope="parsed UTF-8" if body else "metadata JSON")
        d["revision"]=digest([stable,d["sha256"]])
        if old and old["revision"]==d["revision"] and old["state"]!="withdrawn": return "unchanged"
        columns=[r[1] for r in self.db.execute("PRAGMA table_info(source)")]
        with self.db:
            if old:
                self.clear(key)
                self.db.execute("DELETE FROM source WHERE project=? AND id=?",(self.p,key))
            self.db.execute("INSERT INTO source VALUES("+",".join("?" for _ in columns)+")",[d.get(k) for k in columns])
            if body:self.db.execute("INSERT INTO evidence VALUES(?,?,?)",(self.p,key,body))
            for lib,oid,obj in objects:self.object(key,lib,oid,obj)
            self.event(key,"replace" if old else "new",old and old["revision"],d["revision"])
        return "changed" if old else "new"
    def object(self,key,lib,oid,obj):
        src=self.source(key)
        if not src or src['state']=='withdrawn' or not all(k in obj for k in FIELDS[lib].split()):
            raise ValueError("schema or source")
        if lib=="case":
            if not all(obj.get(k) for k in ["anonymous","conditions","observation","links"]):raise ValueError("trace")
            if obj["status"]=="closed" and (src["kind"] not in ("production","synthetic") or
                not all(obj[k] for k in ["cause","action","retest"]) or
                not {"machine","quality","SMT"}<=set(x.split('/')[0] for x in obj["links"])):
                raise ValueError("no closure")
        if lib=="case" and obj.get("links"):
            for link in obj["links"]:
                lib2,oid2=link.split("/",1)
                linked=self.rows("SELECT kind FROM object JOIN source USING(project,id) WHERE project=? AND library=? AND oid=?",lib2,oid2)
                if not linked or ((src['kind']=='synthetic')!=(linked[0]['kind']=='synthetic')):raise ValueError("invalid link")
        self.db.execute("INSERT INTO object VALUES(?,?,?,?,?)",(self.p,lib,oid,key,encode(obj)))
        if lib=="case":
            for link in obj["links"]:
                self.db.execute("INSERT INTO relation VALUES(?,?,?,?,?)",(self.p,lib,oid,*link.split("/",1)))
    def objects(self,lib):
        if lib not in FIELDS:raise ValueError("library")
        return self.rows("""SELECT oid,id,payload,kind,state,version,locator,sha256 FROM object JOIN source
        USING(project,id) WHERE project=? AND library=? AND state!='withdrawn' ORDER BY oid""",lib)
    def search(self,domain,q,mode="tfidf"):
        if mode not in ('tfidf','keyword'):raise ValueError("mode")
        c=Catalog()
        for d in self.rows("""SELECT * FROM source JOIN evidence USING(project,id)
        WHERE project=? AND domain=? AND state IN ('pending','reviewed','limited') ORDER BY id""",domain):
            if not permit(json.loads(d['rights']),"index","download"):continue
            c.docs[self.p,d["id"]]=dict(project=self.p,source=d["id"],version=d["version"],locator=d["locator"],
                 evidence=d["body"],hash=d["sha256"],url=d["url"],rule={"id":d["id"],"condition":d["applicability"]},
                 status=d["state"],unit=d["unit"],rights=json.loads(d["rights"]))
            if d["reviewer"]:c.review[self.p,d["id"]]=d["reviewer"]
        found=[]
        tokens=set(words(q))
        for h in c.search(self.p,q,mode):
            ref={k:v for k,v in h.items() if k not in ("evidence","rights","rule")}
            lines=h["evidence"].splitlines()
            ref["line"]=max(range(len(lines)),key=lambda i:len(tokens.intersection(words(lines[i]))))+1
            found.append(ref)
        return found
    def checkpoint(self,batch,key,state):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO checkpoint VALUES(?,?,?,?,?)",(self.p,batch,key,state,utc()))
    def done(self,batch):
        return {r["id"] for r in self.rows("SELECT id FROM checkpoint WHERE project=? AND batch=? AND outcome IN ('new','unchanged','changed','duplicate')",batch)}
    def snapshot(self):
        for d in self.rows("SELECT * FROM source WHERE project=? AND state!='withdrawn' ORDER BY id"):
            r=json.loads(d["rights"])
            if not permit(r,"redistribute"):continue
            if self.rows("SELECT 1 FROM object WHERE project=? AND id=? AND library='case' AND json_extract(payload,'$.status')='needs_review'",d['id']):continue
            obj=self.rows("SELECT library,oid,payload FROM object WHERE project=? AND id=? ORDER BY library,oid",d['id'])
            body=self.rows("SELECT body FROM evidence WHERE project=? AND id=?",d["id"])
            yield encode(dict(schema="0.2.45",source=d,objects=obj,body=body[0]["body"] if body else ""))
    def restore(self,stream,approved):
        # Only operator-approved digests. Re-import resets reviews and cannot undo withdrawal.
        records=[]
        for line in stream:
            if hashtext(line.rstrip('\r\n')) not in approved:raise PermissionError("manifest")
            row=json.loads(line)
            d=row["source"]
            if row["schema"]!="0.2.45" or d["project"]!=self.p:raise ValueError("project")
            d["rights"]=json.loads(d["rights"])
            for k in ("sha256","hash_scope","revision","reviewer","state"):d.pop(k)
            records.append((d,row["body"],[(x["library"],x["oid"],json.loads(x["payload"])) for x in row["objects"]]))
        for d,body,obj in sorted(records,key=lambda r:any(o[0]=="case" for o in r[2])):
            self.ingest(d,body,obj)
