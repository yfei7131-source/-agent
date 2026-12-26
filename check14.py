import json,tempfile,httpx
from pathlib import Path
from fastapi.testclient import TestClient
from run14 import app_for, PersonalAccess, ORIGIN

dim=dict(length_mm=0.5,width_mm=0.3,thickness_mm=0.1)
calls=[]
def mock(req):
    p=json.loads(req.content)
    calls.append(p)
    msg={"role":"assistant","content":"OK"}
    finish="stop"
    if len(calls)==1:
        finish="tool_calls"
        msg.update(content=None,tool_calls=[dict(id="a",type="function",function=dict(name="stencil_rectangle",arguments=json.dumps(dim)))])
    else:
        assert p["messages"][-1]["role"]=="tool"
        assert json.loads(p["messages"][-1]["content"])["volume_um3"]=="15000000"
    return httpx.Response(200,json={"model":p["model"],"id":"mock","choices":[{"message":msg,"finish_reason":finish}],"usage":{"prompt_tokens":20,"completion_tokens":5,"total_tokens":25}})

with tempfile.TemporaryDirectory() as home:
    a=PersonalAccess(home=Path(home),transport=httpx.MockTransport(mock))
    with TestClient(app_for(a),base_url=ORIGIN,headers={"Origin":ORIGIN,"X-MFG":"local"}) as c:
        assert c.get("/deepseek").status_code==200
        route="/api/r14/question"
        q=dict(question="stencil",dimensions=dim,confirm=True)
        assert c.post(route,json=q).json()["state"]=="BLOCKED" and not calls
        for d in [dict(op="mode",mode="hybrid"),dict(op="limit",provider="deepseek",micro=100000),dict(op="key",credential="mockcredential")]:
            assert c.post("/api/r9/user",json=d).status_code==200
        r=c.post(route,json=q).json()
        print(r)
        assert r["state"]=="SUCCESS" and len(calls)==2
        x=r["steps"][0]["output"]
        assert [x[k] for k in ("area_ratio","aspect_ratio","volume_mm3","volume_um3","volume_nL")]==["0.9375","3","0.015","15000000","15"]
        assert a.ledger.summary()["reserved"]==0
        from integration.stencil14 import execute
        for k,v in [("other",dim),("stencil_rectangle",{**dim,"width_mm":0.4})]:
            try: execute(dict(id="a",name=k,arguments=json.dumps(v)),dim)
            except ValueError: pass
            else: raise AssertionError()
        print("OFFLINE PASS")
