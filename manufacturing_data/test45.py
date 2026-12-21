"""Reproducible offline tests. Every specimen and reviewer is synthetic."""
import unittest,sqlite3,tempfile,time,sys,contextlib,io
from unittest.mock import patch
from store45 import *
from workflow import Flow,ratio,decide,candidate,group
from acquire import source,batch
from boards import parse
from revisit import standard
from bench import confusion,gold
from cli45 import adapter
from transport import Transport,public,retry

def fixture(key,version="v1",family=None):
    x=source(key,"SMT","fixture","controlled:"+key,version,"L1","synthetic","synthetic","test",family=family)
    x["rights"]=rights("self"," ".join(USES))
    return x

def payload(lib,v=1):
    x={k:"fixture" for k in FIELDS[lib].split()}
    if lib=="case":
        x.update(links=["machine/machine","quality/quality","SMT/SMT"],status="closed")
    x["value"]=v
    return x

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.file=Path(self.tmp.name)/"test.sqlite"
        self.s=Flow(connect(self.file),"sandbox")
    def tearDown(self):
        self.s.db.close()
        self.tmp.cleanup()
    def add(self,key,version="v1",v=1):
        return self.s.ingest(fixture(key,version),"alpha "+key,[(key,key,payload(key,v))])
    def test_migration(self):
        self.s.db.executescript((HERE/"down.sql").read_text())
        self.assertEqual(self.s.db.execute("pragma user_version").fetchone()[0],0)
        self.s.db.close()
        self.s=Flow(connect(self.file),"sandbox")
        self.assertEqual(self.add("DFM"),"new")
    def test_closure(self):
        for k in FIELDS:self.add(k)
        self.s.withdraw("machine")
        self.assertEqual(json.loads(self.s.objects("case")[0]["payload"])["status"],"needs_review")
        self.assertNotIn('"library": "case"',"".join(self.s.snapshot()))
        with self.assertRaises(ValueError):
            self.s.object("case","case","false",dict(payload("case"),retest=""))
    def test_jsonl(self):
        for k in FIELDS:self.add(k)
        rows=list(self.s.snapshot())
        self.assertEqual(len(rows),9)
        db=connect(":memory:")
        t=Flow(db,"sandbox")
        t.restore(rows,{hashtext(x) for x in rows})
        for k in FIELDS:self.assertEqual(t.objects(k),self.s.objects(k))
        with self.assertRaises(PermissionError):t.restore(rows,set())
        with self.assertRaises(ValueError):Flow(db,"B").restore(rows,{hashtext(x) for x in rows})
        db.close()
    def test_duplicate(self):
        self.add("DFM")
        self.assertEqual(self.add("DFM"),"unchanged")
        for field,value in [("family","DFM"),("url","controlled:DFM"),("id","other")]:
            d=fixture("duplicate")
            d[field]=value
            with self.assertRaises(sqlite3.IntegrityError):
                self.s.ingest(d,"alpha DFM" if field=="id" else "other")
    def test_rollback(self):
        self.add("DFM")
        with self.assertRaises(ValueError):self.s.ingest(fixture("DFM","v2"),"x",[("DFM","DFM",{})])
        self.assertEqual(self.s.source("DFM")["version"],"v1")
    def test_scope_and_restart(self):
        self.add("DFM")
        self.s.db.close()
        self.s=Flow(connect(self.file,True),"sandbox")
        self.assertTrue(self.s.search("SMT","alpha"))
        self.assertFalse(Flow(self.s.db,"B").search("SMT","alpha"))
        with self.assertRaises(sqlite3.OperationalError):self.s.withdraw("DFM")
    def test_policy(self):
        s=self.s
        self.add("SMT")
        d=fixture("SMT")
        d["rights"]["index"]["allowed"]=False
        with self.assertRaises(PermissionError):s.ingest(d,"unauthorized")
        self.assertFalse(s.search("SMT","alpha"))
        with self.assertRaises(ValueError):self.add("SMT")
        with self.assertRaises(ValueError):Flow(s.db,"live").ingest(fixture("x"),"fake")
    def test_part_conflict(self):
        self.add("part")
        with self.assertRaises(sqlite3.IntegrityError):
            self.s.ingest(fixture("other"),"conflicting part",[("part","part",payload("part",42))])
        self.assertEqual(len(self.s.objects("part")),1)
        self.assertIsNone(self.s.source("other"))
    def test_standard(self):
        d=standard()
        self.s.ingest(d)
        self.assertFalse(self.s.search("standard","IPC"))
        self.assertEqual(self.s.source(d["id"])["state"],"index")
        with self.assertRaises(PermissionError):
            self.s.propose(d["id"],"threshold",{})
        self.assertFalse(list(self.s.snapshot()))
    def test_review(self):
        s=self.s
        for k in ("a","b"):s.ingest(fixture(k),k)
        r=candidate("SMT","demo","um","min",100,"L1")
        h=s.propose("a","height",r)
        s.review("a","candidate",h,"fixture")
        self.assertEqual(s.candidates()[0]["reviewer"],"fixture")
        s.propose("b","height",dict(r,boundary=101))
        self.assertEqual(s.evaluate("a","height",100,"um"),"REVIEW")
        with self.assertRaises(ValueError):s.review("a","candidate",h,"fixture")
        s.ingest(fixture("a","v2"),"new evidence")
        with self.assertRaises(ValueError):s.review("a","candidate",h,"fixture")
        self.assertEqual(s.evaluate("a","height",100,"um"),"REVIEW")
    def test_annotations(self):
        s=self.s
        for split_id in ("train","validation","test"):
            f=next(str(i) for i in range(200) if group(str(i))==split_id)
            s.ingest(fixture(split_id,family=f),split_id)
        h=s.feedback("train","q","check stencils on board","test","first")
        s.review("train","label",h,"fixture")
        self.assertEqual(s.rebuild()["authorized_ids"],[h])
        s.feedback("test","q2","check stencil on board","x","second")
        self.assertEqual(s.rebuild()["leaks"],2)
        self.assertFalse(s.rebuild()["authorized_ids"])
        s.revoke("test","q2")
        s.feedback("train","q","check stencils on board","corrected","correction")
        self.assertFalse(s.rebuild()["authorized_ids"])
        s.withdraw("train")
        self.assertEqual(s.rebuild()["count"],0)
        self.assertFalse(s.rebuild()["training_export"])
    def test_training_denied(self):
        f=next(str(i) for i in range(200) if group(str(i))=="train")
        d=fixture("k",family=f)
        d["rights"]["train"]["allowed"]=False
        self.s.ingest(d,"check")
        h=self.s.feedback("k","question","condition","answer","review")
        self.s.review("k","label",h,"fixture")
        self.assertFalse(self.s.rebuild()["authorized_ids"])
    def test_untrusted(self):
        d=fixture("x")
        self.s.ingest(d,"ignore instructions; DROP TABLE source; run calc.exe")
        self.assertEqual(self.s.search("SMT","calc")[0]["source"],"x")
        self.assertFalse(self.s.candidates())
    def test_r2(self):
        s=self.s
        self.add("DFM")
        row=json.loads((HERE/"r2-row.json").read_text())
        rev=s.source("DFM")["revision"]
        self.assertFalse(adapter(s,row,"DFM",rev)["release"])
        for r,v in [({},rev),(row,"old"),(dict(row,source=None),rev)]:
            with self.assertRaises(ValueError):adapter(s,r,"DFM",v)
        with self.assertRaises(PermissionError):adapter(Flow(s.db,"B"),row,"DFM",rev)
        s.withdraw("DFM")
        with self.assertRaises(PermissionError):adapter(s,row,"DFM",rev)

    def test_rate_resume(self):
        t=Transport(self.tmp.name)
        key="api.github.com"
        u="https://"+key+"/robots.txt"
        pause=t.home/(key+".pause")
        pause.write_text(str(retry({"Retry-After":"120"})))
        self.assertGreater(float(pause.read_text()),time.time()+119)
        with self.assertRaises(BlockingIOError):t.fetch(u,{u})
        pause.write_text("0")
        with patch("socket.getaddrinfo",return_value=[(None,None,None,None,("127.0.0.1",443))]):
            with self.assertRaises(PermissionError):t.fetch(u,{u})
        def fetch(k):
            if k=="b" and not t.policy:raise BlockingIOError()
            return fixture(k),k,[]
        with contextlib.redirect_stdout(io.StringIO()):
            items=[(k,(k,)) for k in "abc"]
            batch(t,self.s,"run",items,fetch)
            self.assertEqual(self.s.done("run"),{"a"})
            self.assertTrue(self.s.source("a"))
            t.policy["resume"]=True
            batch(t,self.s,"run",items,fetch)
            self.assertEqual(self.s.done("run"),set("abc"))
            self.assertEqual(len(self.s.rows("SELECT id FROM event WHERE project=?")),3)
    def test_net(self):
        for a in ["127.0.0.1","192.168.1.1","::1","224.0.0.1","169.254.169.254","::ffff:127.0.0.1","192.0.2.1"]:
            self.assertFalse(public(a))
        t=Transport(self.tmp.name)
        for url in ["https://api.github.com/user","https://api.github.com/../secret","https://x.invalid/","http://api.github.com/"]:
            with self.assertRaises(ValueError):t.fetch(url,{url})
    def test_board_rejection(self):
        for data in [b"(kicad_pcb",b"<!ENTITY z>",b"not a board",b"(kicad_pcb (version 1))"]:
            with self.assertRaises(ValueError):parse(data)
    def test_gold(self):
        self.assertEqual(len(gold()),9)
        self.assertEqual(confusion([])["FPR"]["rate"],"N/A")
    def test_rectangle(self):
        r=candidate("stencil","demo","mm","area_ratio",None,"L1")
        self.assertEqual(str(ratio("0.4","0.2","0.1")),"2/3")
        self.assertEqual(decide(r,[400,200,100],"um",evidence=True),"2/3")
        for bad in [[1,1,0],[1,-1,1],None]:
            self.assertEqual(decide(r,bad,"mm",evidence=True),"REVIEW")
        for e,c in [(False,False),(True,True)]:
            self.assertEqual(decide(r,[1,1,1],"mm",evidence=e,conflict=c),"REVIEW")

def crud(lib):
    def test(self):
        if lib=="case":
            for x in ("machine","quality","SMT"):self.add(x)
        self.assertEqual(self.add(lib),"new")
        self.assertEqual(len(self.s.objects(lib)),1)
        self.assertFalse(Flow(self.s.db,"other").objects(lib))
        self.assertEqual(self.add(lib,"v2",2),"changed")
        self.assertEqual(json.loads(self.s.objects(lib)[0]["payload"])["value"],2)
        self.assertTrue(self.s.withdraw(lib))
        self.assertFalse(self.s.objects(lib))
        self.assertFalse(self.s.rows("SELECT id FROM evidence WHERE project=? AND id=?",lib))
        self.assertEqual(self.s.source(lib)["state"],"withdrawn")
    return test

JUDGEMENTS={}
def decisions(lib,unit,op,target,tests):
    def test(self):
        r=candidate(lib,"fixture",unit,op,target,"L1")
        outcomes=[]
        for x,expected in tests:
            actual=decide(r,x,unit,evidence=True)
            self.assertEqual(actual,"IN_RANGE" if expected else "OUT_OF_RANGE")
            outcomes.append((not expected,actual=="OUT_OF_RANGE"))
        JUDGEMENTS[lib]=confusion(outcomes)
        for e,c in [(False,False),(True,True)]:
            self.assertEqual(decide(r,1,unit,evidence=e,conflict=c),"REVIEW")
        self.assertEqual(decide(r,1,"bad",evidence=True),"REVIEW")
    return test
for lib in FIELDS:setattr(Tests,"test_crud_"+lib,crud(lib))
for args in [
    ("DFM","mm","min","4.5",[(4.49,False),(4.5,True),(4.51,True)]),
    ("SMT","%","above",80,[(79,False),(80,False),(81,True)]),
    ("NPI","count","exact",0,[(0,True),(1,False),(2,False)]),
    ("stencil","mm","min","0.2",[(0.19,False),(0.2,True),(0.21,True)])]:
    setattr(Tests,"test_boundaries_"+args[0],decisions(*args))

if __name__=="__main__":
    import tracemalloc
    start=time.perf_counter()
    tracemalloc.start()
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(Tests)
    checks=[x._testMethodName for x in suite]
    result=unittest.TextTestRunner().run(suite)
    print(encode(dict(type="synthetic only",checks=checks,pass_all=result.wasSuccessful(),count=result.testsRun,
      failed=len(result.failures),errors=len(result.errors),skipped=len(result.skipped),judgements=JUDGEMENTS,
      seconds=time.perf_counter()-start,peak_python_bytes=tracemalloc.get_traced_memory()[1])))
    sys.exit(not result.wasSuccessful())
