"""A bounded document list. Revalidate the license before reading any document."""
from acquire import source,read_audits,batch,hashtext,get,quote
from store45 import FIELDS
OP="opulo-inc/docs"
LP="LibrePCB/librepcb-doc"
IN="InvenTree/InvenTree"
ES="espressif/esp-hardware-design-guidelines"
ED="espressif/esp-dev-kits"
LICENSES={
 OP:("LICENSE","CC BY-SA 4.0","23515bea8fd3bb933e640dbb692bbc97ba8f6bfb5ad61c1cf25677d29f967a25","North America"),
 LP:("LICENSE.txt","CC0-1.0",None,"Europe"),
 IN:("docs/LICENSE","MIT","a5d89739ab1b4a7868d11c9795182b2a961a3dc2578d3418a93f8b2ffe4ab01f","UNKNOWN"),
 ES:("README.md","CC BY-SA 4.0","70ec51ce1a6a7d694c119e46df40892ddaeecdc8489fd24f88a141be2aa7760e","Asia"),
 ED:("README.md","CC BY-SA 4.0","e7bbfd8b1066fcf2b018da3c50f47dd75a9893ecf0b73ca3056c81d3f5de4e9a","Asia")}
P="docs/openpnp/v4-2/"
DOCS={
 "placement":(OP,"SMT",P+"issues-solutions/n1-offset-precise/index.md"),
 "pcb-layout":(ES,"DFM","docs/zh_CN/pcb-layout-design.rst"),
 "revision":(IN,"NPI","docs/docs/part/revision.md"),
 "feeder-pick":(OP,"SMT","docs/feeders/7-setting-pick-position/setting-pick-position.md"),
 "feeder-debug":(OP,"SMT","docs/feeders/8-troubleshooting/troubleshooting.md"),
 "vision":(OP,"SMT","docs/openpnp/v4/vision-pipeline-adjustment/5-part-identification-pipeline.md"),
 "settling":(OP,"SMT",P+"issues-solutions/camera-settling/index.md"),
 "nozzles":(OP,"SMT",P+"preflight/home-lumenpnp-install-nozzle-tips/index.md"),
 "board-check":(OP,"NPI",P+"validation/board-validation/index.md"),
 "pilot":(OP,"NPI",P+"validation/job-validation/index.md"),
 "feeder-check":(OP,"NPI",P+"validation/feeder-validation/index.md"),
 "lumen-dfm":(OP,"DFM","docs/guides/design-for-lumenpnp/index.md"),
 "esp32-p4":(ES,"DFM","docs/zh_CN/pcb-layout-design-esp32p4.rst"),
 "esp32-schematic":(ES,"DFM","docs/zh_CN/schematic-checklist.rst"),
 "esp32-p4-schematic":(ES,"DFM","docs/zh_CN/schematic-checklist-esp32p4.rst"),
 "prog2":(ED,"NPI","docs/zh_CN/esp-prog-2/user_guide.rst"),
 "prog1":(ED,"NPI","docs/zh_CN/esp-module-prog-1-r/user_guide.rst"),
 "package":(LP,"DFM","modules/library-conventions/pages/packages.adoc"),
 "layers":(LP,"DFM","modules/user-manual/pages/layers.adoc"),
 "package-create":(LP,"DFM","modules/quickstart/pages/create-library-elements/package.adoc"),
 "board":(LP,"DFM","modules/quickstart/pages/create-project/board.adoc"),
 "output":(LP,"NPI","modules/user-manual/pages/project-editor/output-jobs.adoc"),
 "variant":(LP,"NPI","modules/user-manual/pages/project-editor/assembly-data.adoc"),
 "ordering":(LP,"NPI","modules/quickstart/pages/create-project/order.adoc"),
 "cli":(LP,"NPI","modules/cli/pages/open-project.adoc"),
 **{k:(IN,"NPI","docs/docs/"+path+".md") for k,path in [
 ("test","part/test"),("bom","manufacturing/bom"),("allocation","manufacturing/allocate"),
 ("build","manufacturing/build"),("issue","manufacturing/output"),("stock-test","stock/test"),
 ("required","manufacturing/required"),("trace","stock/traceability"),("manufacturer","purchasing/manufacturer")]}}
def content(t,a,path):
    return get(t,a["repo"],"/contents/"+quote(path)+"?ref="+a["rev"],True)
def manual(t,a,key,cache):
    repo,domain,path=DOCS[key]
    license_path,lic,checksum,region=LICENSES[repo]
    if a["repo"]!=repo or not a['public'] or a['fork']:raise ValueError("upstream")
    base="https://github.com/"+repo+"/blob/"+a["rev"]+"/"
    if repo not in cache:
        b=content(t,a,license_path).decode()
        if (checksum and hashtext(b)!=checksum) or (not checksum and
           (a["license_id"]!=lic or "CC0" not in b)):raise PermissionError("license review")
        cache.add(repo)
    body=content(t,a,path).decode("utf8")
    if len(body)<120:raise ValueError("stub")
    lang="zh" if "zh_CN" in path else "en"
    kind="manufacturer" if repo in (OP,ES,ED) else "tool"
    d=source(key,domain,repo.split('/')[0],base+path,a["rev"],path+"#L1-L"+str(len(body.splitlines())),
        lic+" | "+base+license_path,kind,repo+" "+key,lang,region,family=repo+"/"+path)
    return d,body,[]
def manuals(t,s,name):
    cache=set()
    audit=read_audits(t)
    batch(t,s,name,[(k,(t,audit[r],k,cache)) for k,(r,domain,p) in DOCS.items()],manual)

KITS="""esp32-c3-devkitc-02 esp32-c3-devkitm-1 esp32-c5-devkitc-1 esp32-c6-devkitc-1
esp32-c6-devkitm-1 esp32-c61-devkitc-1 esp32-devkitc esp32-devkitm-1 esp32-h2-devkitm-1
esp32-pico-devkitm-2 esp32-s2-devkitc-1 esp32-s2-devkitm-1 esp32-s3-devkitm-1
esp8684-devkitc-02 esp8684-devkitm-1 esp32-ethernet-kit esp-wrover-kit esp32-p4-eye
esp32-p4-function-ev-board esp32-s3-usb-bridge esp32-s3-usb-otg esp32-s3-lcd-ev-board""".split()
DOCS.update({k:(ED,"part","docs/zh_CN/"+k+"/user_guide.rst") for k in KITS})
