"""Europe PMC REST open subset. Save bibliographic facts only at discovery."""
import json,sys
from urllib.parse import urlencode
from transport import Transport,PMC,utc
ROOT='https://'+PMC+'/europepmc/webservices/rest/'
QUERIES={
'SMT':['"solder paste"','"reflow soldering"','"printed circuit board" AND "optical inspection"','"surface mount technology" AND solder','"solder joint" AND inspection'],
'DFM':['"printed circuit board" AND fabrication AND (via OR drilling OR copper OR etching)','"printed circuit boards" AND (drilling OR plating OR "microvia")','"printed circuit board" AND "solder mask"','"design for manufacturability" AND electronics'],
'NPI':['"process failure mode" AND manufacturing','"PFMEA"','"new product introduction" AND manufacturing','"first article inspection"','"manufacturing" AND "control plan" AND quality','"design transfer" AND "medical device"','"pilot production" AND "quality control"']}
def find(t):
    seen=set()
    with (t.home/'papers.jsonl').open('a') as f:
        for domain,terms in QUERIES.items():
            for term in terms:
                q='('+term+') AND OPEN_ACCESS:Y AND LICENSE:"cc by" AND HAS_FT:Y'
                url=ROOT+'search?'+urlencode(dict(query=q,format='json',pageSize=35,resultType='lite'))
                try:
                    s,b,h=t.fetch(url,{url})
                    if s!=200:print(term,s);continue
                    result=json.loads(b)
                    print(term,result['hitCount'],flush=True)
                    for r in result['resultList']['result']:
                        key=r.get("pmcid")
                        if not key or key in seen:continue
                        seen.add(key)
                        print(json.dumps(dict(domain=domain,term=term,at=utc(),**{k:r.get(k) for k in
                            ('pmcid','title','doi','journalTitle','pubYear','isOpenAccess','license')})),file=f,flush=True)
                except Exception as e: print(type(e).__name__,flush=True);return
if __name__=='__main__': find(Transport(sys.argv[1]))

def extension(t):
    global QUERIES
    QUERIES={"NPI":['"control plan" AND (PFMEA OR "process capability" OR "quality planning")',
                       '"stage gate" AND ("product development" OR "new product") AND manufacturing',
                       '"pilot production" AND (PCB OR electronic OR semiconductor) AND manufacturing',
                       '"control plan" AND (DMAIC OR "six sigma") AND manufacturing']}
    find(t)
