"""Discover bibliographic records only. No DOI redirects and no author or abstract fields."""
from acquire import *
from urllib.parse import urlencode
TOPICS=["manufacturing control plan PFMEA","Advanced product quality planning control plan manufacturing",
        "stage gate reviews new product development","pilot production electronic manufacturing new product introduction"]
def discover(t):
    existing=t.home/"crossref.json"
    pool=json.loads(existing.read_text(encoding="utf8")) if existing.exists() else {}
    for query in TOPICS:
        url="https://api.crossref.org/works?"+urlencode({"query.title":query,"rows":10,"select":"DOI,title,publisher,issued"})
        code,raw,_=t.fetch(url,{url})
        if code!=200:raise ValueError(str(code))
        for r in json.loads(raw)["message"]["items"]:
            k=r["DOI"].lower()
            if not r.get("title") or not re.fullmatch(r"10\.\d+/[\w./()-]+",k):continue
            pool[k]=r
            print(k,r["title"][0][:92])
        save(t.home/"crossref.json",pool)
    return pool
if __name__=="__main__":discover(Transport(sys.argv[1]))

APPROVED=["10.1201/9781003301523-15","10.1201/9780203009680-27","10.1016/j.procs.2026.07.121","10.1002/9780470636930.ch16",
          "10.1111/1467-9310.00298","10.1007/978-981-19-1457-7_58"]
def admit(home):
    t=Transport(home)
    s=Store(connect(t.home/"live.sqlite"),"live")
    pool=json.loads((t.home/"crossref.json").read_text(encoding="utf8"))
    for key in APPROVED:
        if key not in pool:continue
        r=pool[key]
        d=source("doi-"+hashtext(key)[:16],"NPI",r["publisher"],"https://doi.org/"+key,
          "-".join(map(str,r["issued"]["date-parts"][0])),"Crossref /works/"+key,
          "Crossref REST bibliographic facts only","catalog",r["title"][0],family=key,index=False)
        print(key,s.ingest(d))
