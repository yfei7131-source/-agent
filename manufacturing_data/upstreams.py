"""Read public repository metadata and static quality indicators. Never execute upstream files."""
import json, re, hashlib
from urllib.parse import quote
from transport import Transport, API, utc, Path

REPOS = {
"INTI-CMNB/KiBot":("manufacturing export","KiCad version and plugin compatibility"),
"openscopeproject/InteractiveHtmlBom":("BOM placement cross-check","visual aid only; no assembly tolerance"),
"Argmaster/pygerber":("Gerber parser","macro and dialect coverage needs fixtures"),
"shapely/shapely":("planar clearance","requires GEOS; preserve input scale"),
"fonttools/pyclipper":("polygon offsets","integer scaling and winding"),
"trimesh/trimesh":("mechanical interference","mesh repair and units"),
"opencv/opencv":("AOI image processing","optics and calibration required"),
"scikit-image/scikit-image":("defect segmentation","validate lighting and segmentation bias"),
"openpnp/openpnp":("placement job format","machine profiles; no control access"),
"KiCad/kicad-source-mirror":("EDA board import","mirror; do not count"),
"LibrePCB/LibrePCB":("EDA fabrication outputs","native format and Qt dependency"),
"yaqwsx/KiKit":("panelization","depends on KiCad APIs"),
"easyw/kicadStepUpMod":("MCAD exchange","FreeCAD version compatibility"),
"pcb-tools/pcb-tools":("CAM reading","legacy; compare dialect support"),
"PyGerber/pygerber":("CAM reading","check renamed upstream"),
"pnp-software/gerbv":("CAM inspection","potential mirror"),
"microsoft/onnxruntime":("offline AOI inference","runtime only; no validated model"),
"numpy/numpy":("measurement arrays","precision and missing data"),
"scipy/scipy":("process statistics","check distribution assumptions"),
"pandas-dev/pandas":("BOM reconciliation","preserve leading zeros and NA strings"),
"openpyxl/openpyxl":("spreadsheet parsing","mirror risk"),
"libexpat/libexpat":("BOM XML","disable external entities"),
"libgeos/geos":("geometry predicates","coordinate precision"),
"CGAL/cgal":("computational geometry","package-specific license"),
"AngusJohnson/Clipper2":("polygon clipping","scaling range and offsets"),
"libvips/libvips":("inspection image tiles","colour management and tiling"),
"zxing/zxing":("traceability barcode","read quality unknown"),
"opulo-inc/lumenpnp":("machine hardware","hardware and software have distinct rights"),
"opulo-inc/lumenpnp-docs":("assembly procedures","model revision"),
"opulo-inc/docs":("assembly procedures","model revision"),
"InvenTree/InvenTree":("build order and BOM","requires release controls"),
"frappe/erpnext":("quality and work orders","local process configuration"),
"LibrePCB/librepcb-doc":("PCB documentation","release version"),
"kitspace/kitspace":("design metadata","source-specific licensing"),
"adafruit/Adafruit-Feather-RP2040-PCB":("PCB design","design rights check"),
"sparkfun/SparkFun_Qwiic_Button":("PCB design","design rights check"),
}
PREFIX = "https://"+API+"/repos/"
def get(t,repo,path="",raw=False):
    if repo not in REPOS or not re.fullmatch(r"(?:/git/(?:ref/heads/[\w./%-]+|trees/[0-9a-f]{40}\?recursive=1)|/git/blobs/[0-9a-f]{40}|/license\?ref=[0-9a-f]{40}|/contents/[\w./%()+-]+\?ref=[0-9a-f]{40}|)",path):
        raise ValueError("repository scope")
    url=PREFIX+repo+path
    s,b,h=t.fetch(url,{url},raw=raw,cap=12_000_000)
    if s!=200: raise ValueError(str(s))
    return b if raw else json.loads(b)

def audit(t,repo):
    result=dict(repo=repo,utc=utc(),fit=REPOS[repo][0],limit=REPOS[repo][1])
    try:
        m=get(t,repo)
        if m["private"] or m['full_name'].lower()!=repo.lower() or m["fork"] or m["visibility"]!="public":
            raise ValueError("identity")
        result.update(public=True,fork=False,archived=m["archived"],mirror=bool(m.get("mirror_url") or
            re.search("mirror",m.get("description") or "",re.I) or "mirror" in repo),pushed=m["pushed_at"],
            branch=m["default_branch"],spdx=(m.get('license') or {}).get('spdx_id'))
        rev=get(t,repo,"/git/ref/heads/"+quote(m["default_branch"]))['object']['sha']
        result.update(rev=rev)
        try:
            lic=get(t,repo,"/license?ref="+rev)
            result.update(license=lic["path"],license_blob=lic["sha"],license_id=lic["license"]["spdx_id"])
        except ValueError as e:
            result.update(license_error=str(e))
        tree=get(t,repo,"/git/trees/"+rev+"?recursive=1")
        paths=[r["path"] for r in tree["tree"] if r["type"]=="blob"]
        for key,rx in {"testing":r'(^|/)(tests?|testing|specs?)/|(^|/)test_',
                       "dependencies":r'(^|/)(pom.xml|requirements.*txt|pyproject.toml|setup.py|CMakeLists.txt|meson.build|package.json|Gemfile|.*\.csproj|build.gradle|vcpkg.json|conanfile.*|configure.ac)$',
                       "ci":r'^(\.github/workflows/|\.travis.yml|\.gitlab-ci|appveyor)',
                       "licenses":r'^(license|licence|copying)'}.items():
            result[key]=sorted([p for p in paths if re.search(rx,p,re.I)],key=len)[:3]
        result["truncated"]=tree["truncated"]
        (t.home/(repo.replace("/","_")+".paths")).write_text("\n".join(paths),encoding="utf8")
    except Exception as e:
        result["error"]=str(e) if type(e) is ValueError and str(e).isalnum() else type(e).__name__
    return result

def collect(t,repos,filename):
    log=t.home/filename
    done={json.loads(s)["repo"] for s in log.read_text().splitlines()} if log.exists() else set()
    for repo in repos:
        if repo in done: continue
        row=audit(t,repo)
        with log.open("a") as f: print(json.dumps(row),file=f)
        print(repo,row.get("license_id"),row.get("error"),flush=True)
        if row.get("error")=="BlockingIOError": break

if __name__=="__main__":
    import sys
    collect(Transport(sys.argv[1]),list(REPOS)[::-1],"audit.jsonl")

MORE={
"espressif/esp-hardware-design-guidelines":("hardware guide","verify target"),
"espressif/esp-dev-kits":("development board","document scope"),
"foostan/crkbd":("keyboard PCB","exclude revisions"),
"josefadamcik/SofleKeyboard":("keyboard PCB","exclude revisions"),
"coseyfannitutti/discipline":("keyboard PCB","exclude revisions"),
"coseyfannitutti/mysterium":("keyboard PCB","exclude revisions"),
"ai03-2725/Contra":("keyboard PCB","exclude revisions"),
"keebio/lets-split":("keyboard PCB","exclude revisions"),
"system76/launch":("keyboard PCB","exclude revisions"),
"joric/jorne":("keyboard PCB","fork check"),
"adafruit/Adafruit-KB2040-PCB":("controller PCB","license check"),
"arturo182/BBQ20KBD":("keyboard PCB","exclude revisions"),
"bastardkb/Charybdis":("keyboard PCB","exclude revisions"),
"bastardkb/Scylla":("keyboard PCB","exclude revisions"),
"hathach/tinyusb":("USB production jig","target hardware"),
"KiCad/kicad-footprints":("land patterns","archival status"),
"libusb/libusb":("USB device access","no production communication"),
"sigrokproject/libsigrok":("logic analyzer","check mirror"),
"FreeCAD/FreeCAD":("3D PCB mechanical integration","heavy runtime"),
"kicad-python/kicad-python":("EDA API","verify official upstream"),
"mikedh/trimesh":("3D collision","mesh precision"),
"pallets/click":("local job CLI","no physical validation"),
"ezdxf/ezdxf":("DXF drawings","unit metadata"),
"mozman/ezdxf":("DXF drawings","units and projection"),
}
REPOS.update(MORE)
