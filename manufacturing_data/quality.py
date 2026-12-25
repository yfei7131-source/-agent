"""Static audit only. Confirm test artifacts at the same commit without running any of them."""
from acquire import read_audits,Transport,Path,save,utc,json,sys,quote
from upstreams import PREFIX

TARGETS={
"Argmaster/pygerber":("test/e2e/test_gerber/test_shapely.py","Gerber to planar cross-check; GEOS"),
"FreeCAD/FreeCAD":("src/Mod/Draft/drafttests/test_dxf.py","DXF mechanical exchange; OpenCascade"),
"InvenTree/InvenTree":("src/backend/InvenTree/build/test_audit.py","assembly audit trail; Django"),
"LibrePCB/LibrePCB":("tests/unittests/core/export/gerbergeneratortest.cpp","Gerber generation; Qt"),
"fonttools/pyclipper":("tests/test_pyclipper.py","integer clearance offsets; C++ extension"),
"frappe/erpnext":("erpnext/stock/test_stock_balance.py","stock reconciliation; Frappe"),
"hathach/tinyusb":("test/hil/usbtmc_test.py","instrument test fixtures; MCU toolchain"),
"libexpat/libexpat":("expat/tests/test_xmlwf.py","BOM XML syntax; C compiler"),
"libgeos/geos":("tests/unit/geom/PolygonTest.cpp","pad geometry; C++"),
"libusb/libusb":("tests/stress.c","fixture transport; OS driver"),
"libvips/libvips":("test/test-suite/test_colour.py","AOI preprocessing; GLib"),
"microsoft/onnxruntime":("winml/test/image/imagetests.cpp","AOI runtime only; execution provider"),
"mikedh/trimesh":("tests/test_mesh.py","mesh interference; NumPy"),
"mozman/ezdxf":("integration_tests/test_iterdxf.py","DXF geometry; Python"),
"openpnp/openpnp":("src/test/java/ReferenceBottomVisionOffsetTest.java","placement alignment; Java/OpenCV"),
"openscopeproject/InteractiveHtmlBom":("tests/test_board_clipping.py","board/BOM overlay; EDA parser"),
"pandas-dev/pandas":("pandas/tests/io/excel/test_odf.py","BOM spreadsheets; ODF engine"),
"scipy/scipy":("scipy/stats/tests/test_fit.py","yield distribution fit; NumPy"),
"shapely/shapely":("src/shapely/tests/test_geometry.py","keepout geometry; GEOS"),
"yaqwsx/KiKit":("test/system/drc.bats","panel DRC; KiCad"),
"zxing/zxing":("core/src/test/java/com/google/zxing/aztec/decoder/DecoderTest.java","matrix code traceability; Java")}
def verify(folder):
    t=Transport(folder)
    a=read_audits(t)
    visits=json.loads((t.home/"revisit.json").read_text())
    path=t.home/"engineering.json"
    prior=json.loads(path.read_text()) if path.exists() else {}
    for repo,(test,notes) in TARGETS.items():
        if prior.get(repo,{}).get("verified"):continue
        info=a[repo]
        visit=next(x for x in visits if x["id"]==repo)
        row=prior[repo]={k:info[k] for k in ("rev","pushed","archived","license_id","license","license_blob",
              "public","fork","mirror","limit","fit","dependencies","ci","truncated")}
        row.update(at=utc(),test=test,assessment=notes)
        try:
            if test not in (t.home/(repo.replace("/","_")+".paths")).read_text(encoding="utf8").splitlines():
                raise ValueError("missing")
            url=PREFIX+repo+"/contents/"+quote(test)+"?ref="+info["rev"]
            code,_,_=t.fetch(url,{url},method="HEAD")
            row.update(status=code,verified=code==200 and not info["truncated"] and
                all(visit[k] for k in ["identity","version","rights","citation"]))
        except Exception as e:row["error"]=type(e).__name__
        save(path,prior)
        print(repo,row.get("verified"),flush=True)
if __name__=="__main__":verify(sys.argv[1])
