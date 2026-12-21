"""Pre-registered field test. Report misses as observed."""
from workflow import Flow,group,Path,hashtext,decide,candidate,json
from store45 import connect,HERE
from transport import utc,save
import time,tracemalloc,sys

def ratio(num,den):return {"n":num,"d":den,"rate":num/den if den else "N/A"}
def confusion(cases):
    tp,fp,fn,tn=[sum(a==x and b==y for a,b in cases) for x,y in [(1,1),(0,1),(1,0),(0,0)]]
    return dict(TP=tp,FP=fp,FN=fn,TN=tn,accuracy=ratio(tp+tn,len(cases)),FPR=ratio(fp,fp+tn),FNR=ratio(fn,fn+tp))
def gold():
    raw=(HERE/"blind.json").read_bytes().decode("utf8")
    if hashtext(raw)!="264d1d626698c8d2e5cf44d74ea4c1160d767bd0a62e5d08d1c45d1a146633a7":
        raise ValueError("blind registry modified")
    return json.loads(raw)["items"]
def live(home):
    s=Flow(connect(home/"live.sqlite",True),"live")
    out={"at":utc(),"preregistered":hashtext((HERE/"blind.json").read_bytes().decode("utf8"))}
    items=gold()
    for dom,q,key,n,token in items:
        if not key:continue
        row=s.rows("SELECT family,body FROM source JOIN evidence USING(project,id) WHERE project=? AND id=?",key)[0]
        if group(row["family"])!="test" or token not in row["body"].splitlines()[n-1]:
            raise ValueError("held reference "+key)
    tracemalloc.start()
    for mode in ("keyword","tfidf"):
        out[mode]={}
        for dom in ("SMT","DFM","NPI"):
            cases=[]
            for d,q,key,n,token in items:
                if d!=dom:continue
                begin=time.perf_counter()
                matches=s.search(d,q,mode)
                hits=[r for r in matches if r["source"]==key]
                citation=any(r["line"]==n and r["hash"]==s.source(key)["sha256"] and
                  r["version"]==s.source(key)["version"] and r["locator"]==s.source(key)["locator"] for r in hits)
                cases.append(dict(q=q,key=key,line=n,top=[(h["source"],h["line"]) for h in matches],
                    hit=bool(hits),cite=citation,abstain=not matches,ok=citation if key else not matches,
                    ms=round(1000*(time.perf_counter()-begin),2)))
            pos=[c for c in cases if c["key"]]
            neg=[c for c in cases if not c["key"]]
            out[mode][dom]=dict(cases=cases,hit3=ratio(sum(c["hit"] for c in pos),len(pos)),
                cite=ratio(sum(c["cite"] for c in pos),len(pos)),reject=ratio(sum(c["abstain"] for c in neg),len(neg)),
                answerability=confusion([(bool(c["key"]),not c["abstain"]) for c in cases]),
                pass_all=all(c["ok"] for c in cases))
    out["peak_python_bytes"]=tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    save(home/"blind-results.json",out)
    for mode in ("keyword","tfidf"):
        for dom,x in out[mode].items(): print(mode,dom,x["pass_all"],[c for c in x['cases'] if not c["ok"]])
if __name__=="__main__":live(Path(sys.argv[1]))
