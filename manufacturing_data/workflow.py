"""Rule candidates and annotations. No function authorizes production or starts training."""
from fractions import Fraction as F
from difflib import SequenceMatcher
from store45 import Store,encode,digest,permit,split,words,json,hashtext
from pathlib import Path
import re

HOLD={"10.3390/mi17091034","10.3390/e25020268","10.3390/ma11081469","InvenTree/InvenTree",
      "LibrePCB/librepcb-doc","espressif/esp-hardware-design-guidelines"}
def group(family):
    key="/".join(family.split("/")[:2])
    return "test" if key in HOLD else split(key)

def ratio(length,width,thickness):
    a,b,t=map(lambda n:F(str(n)),(length,width,thickness))
    if min(a,b,t)<=0:raise ValueError("geometry")
    return a*b/(2*(a+b)*t)

def decide(rule,x,unit,*,evidence,conflict=False):
    if not evidence or conflict or x is None or not rule.get("condition") or not rule.get("locator"):
        return "REVIEW"
    try:
        if rule["algorithm"]=="area_ratio":
            if unit not in ("um","mm"):return "REVIEW"
            return str(ratio(*x))
        op=rule["algorithm"]
        if unit!=rule["unit"] or unit not in ("mm","count","um","%"):return "REVIEW"
        v=F(str(x))
        if v<0 or (unit=="count" and v.denominator!=1):return "REVIEW"
        target=F(str(rule["boundary"]))
        ok={"min":v>=target,"max":v<=target,"exact":v==target,"above":v>target}[op]
        return "IN_RANGE" if ok else "OUT_OF_RANGE"
    except (ValueError,TypeError,KeyError,ZeroDivisionError):return "REVIEW"

def candidate(lib,condition,unit,algorithm,boundary,locator):
    return dict(library=lib,condition=condition,unit=unit,algorithm=algorithm,boundary=boundary,
         locator=locator,conversion="x0.001 mm" if unit=="um" else "identity",version="1",
         approval="candidate only",release=False)

class Flow(Store):
    def binding(self,key):
        d=self.source(key)
        if not d or d["state"] in ("withdrawn","index") or not permit(json.loads(d["rights"]),"index","derive"):
            raise PermissionError("unavailable")
        return d
    def propose(self,key,cid,r):
        d=self.binding(key)
        if (not cid or not r["condition"].strip() or not r["locator"].strip() or
            r["library"] not in ("SMT","DFM","NPI","stencil") or r["release"] is not False or
            decide(r,[1,1,1] if r["algorithm"]=="area_ratio" else 1,r["unit"],evidence=True)=="REVIEW"):
            raise ValueError("invalid rule")
        h=digest([d["revision"],cid,r])
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO candidate VALUES(?,?,?,?,NULL,?)",
                (self.p,key,cid,encode(r),h))
            self.event(key,"propose",None,h)
        return h
    def candidates(self):
        rows=self.rows("SELECT * FROM candidate WHERE project=? ORDER BY id,cid")
        for row in rows:row["payload"]=json.loads(row["payload"])
        for x in rows:
            r=x["payload"]
            x["conflict"]=any(y["cid"]==x["cid"] and y["payload"]["condition"]==r["condition"] and
              any(y["payload"][k]!=r[k] for k in ("unit","algorithm","boundary")) for y in rows)
            if x["conflict"]:x["reviewer"]=None
        return rows
    def evaluate(self,key,cid,value,unit):
        for r in self.candidates():
            if (key,cid)==(r["id"],r["cid"]):
                return decide(r["payload"],value,unit,evidence=self.binding(key),conflict=r["conflict"])
        return "REVIEW"
    def feedback(self,key,qid,question,answer,note):
        d=self.binding(key)
        if not all(s.strip() for s in [question,answer,note,qid]):raise ValueError("empty label")
        h=digest([d["revision"],qid,question,answer,note])
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO label VALUES(?,?,?,?,?,?,?,NULL,?)",
             (self.p,key,qid,question,answer,note,group(d["family"]),h))
            self.event(key,"feedback",None,h)
        return h
    def review(self,key,table,bound,reviewer):
        if not reviewer.strip() or table not in ("candidate","label"):raise ValueError("review")
        d=self.binding(key)
        if table=="candidate" and any(x["bound"]==bound and x["conflict"] for x in self.candidates()):
            raise ValueError("conflict")
        with self.db:
            if self.db.execute(f"UPDATE {table} SET reviewer=? WHERE project=? AND id=? AND bound=?",
                (reviewer,self.p,key,bound)).rowcount!=1:raise ValueError("stale")
            self.event(key,table+" review by "+reviewer,None,bound)
    def revoke(self,key,qid):
        with self.db:
            self.db.execute("DELETE FROM label WHERE project=? AND id=? AND qid=?",(self.p,key,qid))
            self.event(key,"revoke label "+qid)
    def rebuild(self):
        labels=self.rows("SELECT * FROM label JOIN source USING(project,id) WHERE project=? AND state!='withdrawn' ORDER BY id,qid")
        def norm(q):return " ".join(words(q))
        gold=json.loads(Path(__file__).with_name("blind.json").read_text(encoding="utf8"))
        questions=[("test",norm(row[1])) for row in gold["items"]]+[(x["split"],norm(x["question"])) for x in labels]
        eligible=[]
        for x in labels:
            q=norm(x["question"])
            x["leak"]=any(y!=x["split"] and SequenceMatcher(None,z,q,autojunk=False).ratio()>=0.85 for y,z in questions)
            if (x["reviewer"] and x["split"]=="train" and not x["leak"] and
                permit(json.loads(x["rights"]),"train","redistribute","index")):
                eligible.append(x["bound"])
        return dict(count=len(labels),manifest=digest(labels),leaks=sum(x["leak"] for x in labels),
                    authorized_ids=eligible,training_export=[])

def attach(s):
    # Evidence references are parsed UTF-8 line numbers, never a factory-wide specification.
    objects=[
     ("esp32-p4","DFM","p4-clock",dict(layer="PCB",geometry="crystal to clock pin",process="layout ESP32-P4",
        capability=None,boundary=">=4.5 mm, manufacturer recommendation L47",measurement=None)),
     ("PMC5456432","SMT","spi",dict(material="study solder paste",step="SPI",equipment="study reader",
        window="L40 volume >80%, height >=115",unit="um",defect="paste volume",verification="SPI study only")),
     ("pilot","NPI","job-check",dict(board="LumenPnP validation PCB",version="v4.2 guide",variant=None,
        change=None,stage="job setup",required="L18-23 bottom vision alignment test",open="actual job unverified")),
     ("layers","stencil","paste-layer",dict(pad="top/bottom",aperture="L219 paste geometry",thickness=None,
        assumptions="EDA representation only",ratio=None,spi=None)),
     ("PMC9954869","quality","aoi",dict(failure="chip solder joint",characteristic="AOI classification",
        metric="Chip-A joint images L40",sample=26521,control="AOI image inspection study")),
     ("lumen-dfm","machine","lumen",dict(maker="Opulo",model="LumenPnP",configuration="v4",capability="L16 pitch >=0.4 mm",
        anomaly=None,repair=None))]
    for key,pn,line in [("esp32-s3-usb-bridge","ESP32-S3-MINI-1-N4R2",93),("esp32-s3-usb-otg","ESP32-S3-MINI-1-N8",8),
                          ("esp32-s3-lcd-ev-board","ESP32-S3-WROOM-1-N16R16V",102)]:
        d=s.binding(key)
        if pn not in s.rows("SELECT body FROM evidence WHERE project=? AND id=?",key)[0]["body"].splitlines()[line-1]:
            raise ValueError("review mapping")
        objects.append((key,"part",pn,dict(maker="Espressif",mpn=pn,package="module",revision=d["version"],
           land=None,assembly="as fitted on "+key,line=line)))
    with s.db:
        for key,lib,oid,obj in objects:
            s.binding(key)
            if not any(d["oid"]==oid for d in s.objects(lib)):s.object(key,lib,oid,obj)
    for key,cid,r in [
      ("esp32-p4","clock-gap",candidate("DFM","ESP32-P4 crystal to clock pin recommendation","mm","min","4.5","L47")),
      ("PMC5456432","height",candidate("SMT","paper experiment only: SPI height","um","min",115,"L40")),
      ("PMC5456432","volume",candidate("SMT","paper experiment only: SPI volume","%","above",80,"L40")),
      ("test","missing",candidate("NPI","required test missing count, proposed gate","count","exact",0,"L44")),
      ("layers","rectangle",candidate("stencil","straight rectangular walls; project formula, no limit","mm","area_ratio",None,"L219 + contract G05"))]:
        if not any(x["cid"]==cid and x["id"]==key for x in s.candidates()):s.propose(key,cid,r)

def cases(s):
    """Controlled comparisons published by the experimenters; never infer factory closure."""
    data=[
      ("PMC9448760","BGA-hot-air","SMT","BGA rework","hot-air reflow adjacent components; W control vs Y/Z",
       "Fluke","Ti400","dye penetration at adjacent BGA joints; parsed L13,17",
       "thermal load from adjacent rework; study inference only","local shielding at heat source (L22,34)",
       "fewer affected joints in Y/Z vs W, dye/pull and thermal monitoring (L13,35-37)","affected joints"),
      ("PMC11723001","flex-IST","DFM","flex PCB","IST accelerated aging of plated holes in flexible circuits",
       None,None,"cross sections show PTH and microvia metallization cracks, L59-61",
       "thermal stress and geometry; factors not uniquely identified","manufacture verification samples with optimized factors L71",
       "authors report improved durability; residual uncertainty L72-75","IST and microsections")]
    with s.db:
        for key,oid,lib,material,env,maker,model,failure,cause,action,retest,metric in data:
            src=s.binding(key)
            if src["kind"]!="research":raise ValueError("study only")
            if any(x["oid"]==oid for x in s.objects("case")):continue
            obj=(dict(material=material,step="rework",equipment=model,window=None,unit="C",defect=failure,verification=metric)
              if lib=="SMT" else dict(layer="flex",geometry="PTH / microvia",process=env,capability=None,boundary=None,measurement="L59-61"))
            s.object(key,lib,oid,obj)
            s.object(key,"machine",oid,dict(maker=maker,model=model,configuration=None,
              capability="thermal imaging in experiment",anomaly=None,repair=None))
            s.object(key,"quality",oid,dict(failure=failure,characteristic=material,metric=metric,sample=None,control=action))
            s.object(key,"case",oid,dict(anonymous=oid,conditions=env,observation=failure,
              hypothesis=cause,cause=None,action=action,retest=retest,status="experimental",
              links=[l+"/"+oid for l in (lib,"machine","quality")]))
