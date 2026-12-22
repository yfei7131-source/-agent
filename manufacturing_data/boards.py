"""Read-only structural validation. Does not load footprints, write CAM, or run a CAD engine."""
import re,sys,xml.etree.ElementTree as ET,hashlib,json
from transport import Transport,save,utc
from acquire import read_audits,source,get
import base64
from manuals import content
from store45 import connect,Store,digest

BOARDS={
 "Sofle":("josefadamcik/SofleKeyboard","Sofle_v1/PCB/SofleKeyboard.kicad_pcb","MIT","adf1ae4f6308dd0123cf505333f04b5adab16753b076d279dcb6b8a660fc213d"),
 "Mysterium":("coseyfannitutti/mysterium","mysterium-pcb.kicad_pcb","GPL-3.0",None),
 "Launch":("system76/launch","pcb/launch.kicad_pcb","GPL-3.0",None),
 "KB2040":("adafruit/Adafruit-KB2040-PCB","Adafruit KB2040.brd","CC BY-SA 3.0","075dad5e5fc96c27014fabc269f4f5732909cffd178a486f546d982b6cf86b74")}
def parse(b):
    if len(b)>8_000_000 or b"<!ENTITY" in b.upper():raise ValueError("input")
    txt=b.decode("utf-8-sig").strip()
    if txt.startswith("<"):
        root=ET.fromstring(b)
        board=root.find("drawing/board")
        if root.tag!="eagle" or board is None:raise ValueError("format")
        fmt="eagle-"+root.get("version","?")
        packages=[e.get('package') for e in board.findall("elements/element")]
        tracks=len(board.findall("signals/signal/wire"))
        outline=len(board.findall("plain/wire[@layer='20']"))
        nets=len(board.findall("signals/signal"))
    elif txt.startswith("(kicad_pcb"):
        depth=0
        packages=[]
        tracks=outline=nets=0
        fmt=None
        for m in re.finditer(r'"(?:\\.|[^"\\])*"|"|\(|\)',txt):
            token=m[0]
            if token=='"':raise ValueError("string")
            if token==')':
                depth-=1
                if depth<0 or (depth==0 and m.end()!=len(txt)): raise ValueError("balance")
            elif token=='(':
                depth+=1
                if depth>128: raise ValueError("depth")
                start=txt[m.end():m.end()+160]
                if depth==2:
                    key=start.split(maxsplit=1)[0]
                    if key=="version":fmt="kicad-"+start.split()[1].split(")")[0]
                    if key in ("module","footprint"):packages.append(start.split()[1].strip('"'))
                    if key=="net":nets+=1
                    if key=="segment":tracks+=1
                if depth==3 and re.match(r'layer\s+"?Edge\.Cuts"?\)',start):outline+=1
        if depth:raise ValueError("balance")
    else:raise ValueError("format")
    if not all([packages,fmt,tracks,outline,nets]):raise ValueError("incomplete")
    return dict(format=fmt,packages=len(packages),nets=nets,tracks=tracks,outline=outline,
                fingerprint=digest([sorted(packages),tracks,nets,outline]))
def run(home):
    t=Transport(home)
    audited=read_audits(t)
    s=Store(connect(t.home/"live.sqlite"),"live")
    result={}
    for name,(repo,path,lic,expected) in BOARDS.items():
        a=audited[repo]
        row=result[name]=dict(utc=utc(),id=name,repo=repo,rev=a['rev'],path=path,license=lic)
        try:
            license_file=a['license']
            b=content(t,a,license_file)
            if expected:
                if hashlib.sha256(b).hexdigest()!=expected:raise PermissionError("license")
            elif a['license_id']!=lic or b"GNU GENERAL PUBLIC LICENSE" not in b:
                raise PermissionError("license")
            tree=get(t,repo,"/git/trees/"+a["rev"]+"?recursive=1")
            blob=next(x for x in tree["tree"] if x["path"]==path)
            if blob["size"]>8000000:raise ValueError("size")
            b=base64.b64decode(get(t,repo,"/git/blobs/"+blob["sha"])["content"])
            if len(b)!=blob["size"] or hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()!=blob["sha"]:raise ValueError("blob")
            row["blob"]=blob["sha"]
            stats=parse(b)
            row.update(stats,sha256=hashlib.sha256(b).hexdigest(),scope="PCB bytes",license_path=license_file)
            base="https://github.com/"+repo+"/blob/"+a['rev']+"/"
            d=source("pcb-"+name,"PCB",repo.split("/")[0],base+path.replace(" ","%20"),a["rev"],path,
                lic+" "+base+license_file,"design","structural parse only",index=False,family="pcb/"+name)
            d["rights"]["download"]["allowed"]=True
            payload=dict(layer="outline",geometry=stats,process="PCB",capability=None,boundary=None,measurement=row["sha256"])
            row["state"]=s.ingest(d,objects=[("DFM","board-"+name,payload)])
        except Exception as e:
            row["error"]=str(e) if type(e) in (ValueError,PermissionError) else type(e).__name__
        save(t.home/"boards.json",result)
        print(name,row.get("state",row.get("error")),flush=True)
if __name__=="__main__":run(sys.argv[1])
