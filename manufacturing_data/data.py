"""Standalone, metadata-only discovery and curated local evidence sandbox."""
import argparse, hashlib, http.client, ipaddress, json, math, re, socket, ssl, time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False)

def digest(obj):
    return hashlib.sha256(encode(obj).encode()).hexdigest()

SOURCES = {
    "pcb": ("DFM", "https://docs.kicad.org/10.0/en/pcbnew/pcbnew.html"),
    "steel": ("SMT", "https://www.ipc.org/TOC/IPC-7525C_TOC.pdf"),
    "release": ("NPI", "https://api.github.com/repos/INTI-CMNB/KiBot"),
    "geometry": ("DFM", "https://api.github.com/repos/shapely/shapely"),
}
ACTIONS = ('discover', 'download', 'index', 'redistribute', 'train')
last = 0.0

def request(url, method, etag=''):
    """Caller supplies only compiled endpoints. TLS to a pinned public IPv4."""
    global last
    u = urlsplit(url)
    allowed = [v for _,v in SOURCES.values()]
    if url not in allowed and url not in [v+'/commits?per_page=1' for v in allowed if urlsplit(v).hostname=='api.github.com']:
        raise ValueError('outside allowlist')
    time.sleep(max(0, last + 1 - time.monotonic()))
    last = time.monotonic()
    ip = ipaddress.ip_address(socket.gethostbyname(u.hostname))
    if not ip.is_global or ip.is_multicast:
        raise ValueError('non-public')
    c = http.client.HTTPSConnection(u.hostname,timeout=6)
    try:
        with socket.create_connection((str(ip),443),timeout=6) as sock:
            c.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=u.hostname)
            c.request(method,u.path+('?' + u.query if u.query else ''),
                      headers={'User-Agent':'MFG-Data/0.2',**({'If-None-Match':etag} if etag else {})})
            r = c.getresponse()
            if r.status != 200:
                return r.status, {}, ''
            return 200, json.loads(r.read(262145)) if method=='GET' else {}, r.getheader('ETag','')
    finally:
        c.close()

def discover(key, prior=None, fetch=request):
    domain,url = SOURCES[key]
    gh = url.startswith('https://api.github.com/')
    status,meta,etag = fetch(url,'GET' if gh else 'HEAD',(prior or {}).get('etag','') if not gh else '')
    if status == 304 and prior and prior['url']==url:
        return prior
    rec = dict(domain=domain,url=url,status=status,etag=etag,
               rights={a:{'allowed':a=='discover','evidence':url,'basis':'approved metadata only'} for a in ACTIONS})
    if status in (404,410):
        return dict(rec,state='withdrawn')
    if status!=200:
        raise ValueError('blocked '+str(status))
    if gh:
        if meta.get('private') is not False or meta.get('full_name','').lower()!=url.split('repos/')[1].lower():
            raise ValueError('not verified public')
        code,items,_=fetch(url+'/commits?per_page=1','GET')
        if code!=200 or not items or not re.fullmatch('[0-9a-f]{40}',items[0]['sha']):
            raise ValueError('revision unknown')
        rec.update(upstream=meta['html_url'],version=items[0]['sha'],
                   license=(meta.get('license') or {}).get('spdx_id') or 'UNKNOWN',
                   pushed=meta.get('pushed_at'),archived=meta.get('archived'),fit=domain+' candidate only')
    return dict(rec,state='metadata-only')

def granted(rights, action):
    item = rights.get(action)
    return (isinstance(item,dict) and item.get("allowed") is True
            and isinstance(item.get("evidence"),str) and bool(item["evidence"].strip()))

def words(s):
    return re.findall('[a-z0-9]+|[一-鿿]',s.casefold())

def validate(rule):
    return (rule['unit'] in {'mm','count'} and rule['condition'].strip()
            and rule['id'].strip() and type(rule['value']) in (int,float)
            and math.isfinite(rule['value']) and rule['value']>0
            and (rule['unit']!='count' or type(rule['value']) is int))

class Catalog:
    def __init__(self):
        self.docs, self.events, self.review = {}, [], {}

    def update(self,project,source,version,locator,text,rule,family,rights):
        key=(project,source)
        if not all(x.strip() for x in (*key,version,locator,family)):
            raise ValueError('missing identity')
        if not all(granted(rights,a) for a in ACTIONS[:3]):
            self.withdraw(project,source)
            return False
        if not validate(rule):
            raise ValueError('invalid rule')
        doc=dict(project=project,source=source,version=version,locator=locator,
                 evidence=text,rule=rule,family=family,rights=rights)
        h=digest(doc)
        if self.docs.get(key,{}).get('hash') == h:
            return False
        self.docs[key]=json.loads(encode(dict(doc,hash=h)))
        self.review.pop(key,None)
        self.events.append(['candidate',*key,h])
        return True

    def withdraw(self,project,source):
        key=(project,source)
        old=self.docs.pop(key,None)
        self.review.pop(key,None)
        if old:
            self.events.append(['withdraw',*key,old['hash']])

    def conflict(self,d):
        r=d['rule']
        return any(x['project']==d['project'] and x['rule']['id']==r['id']
                   and x['rule']['condition']==r['condition'] and x['rule']!=r for x in self.docs.values())

    def approve(self,key,h,reviewer):
        d=self.docs[key]
        if not reviewer.strip() or h!=d['hash'] or self.conflict(d):
            raise ValueError('review blocked')
        self.review[key]=reviewer
        self.events.append(['review',*key,h,reviewer])

    def records(self,project):
        for key,d in self.docs.items():
            if key[0]==project:
                status='conflict' if self.conflict(d) else 'reviewed' if key in self.review else 'candidate'
                yield dict(d,status=status,reviewer=self.review.get(key),schema='0.2.0')

    def search(self,project,q,mode='tfidf'):
        docs=list(self.records(project))
        bags=[Counter(words(d['evidence'])) for d in docs]
        df=Counter(w for bag in bags for w in bag)
        def vector(bag):
            return {w:c*(1+math.log((1+len(bags))/(1+df[w]))) for w,c in bag.items()}
        def norm(v):
            return math.sqrt(sum(x*x for x in v.values())) or 1
        query=vector(Counter(words(q)))
        hits=[]
        for d,b in zip(docs,bags):
            v=vector(b)
            overlap=query.keys() & v.keys()
            if not overlap or len(overlap)<len(query)*0.75:
                continue
            score=len(overlap) if mode=='keyword' else math.fsum(query[w]*v[w] for w in overlap)/(norm(query)*norm(v))
            hits.append(dict(d,score=score))
        return sorted(hits,key=lambda d:(-d['score'],d['source']))[:3]

    def export(self,project):
        docs=sorted((d for d in self.records(project) if granted(d['rights'],'redistribute')),key=lambda d:d['source'])
        by_content={}
        for d in docs:
            group=int(digest(d['family'])[:8],16)%10
            d['split']='train' if group<8 else 'validation' if group==8 else 'test'
            by_content.setdefault(tuple(words(d['evidence'])),set()).add(d['split'])
        def pack(rows):
            return ''.join(encode(d)+'\n' for d in rows)
        return {'candidates':pack(docs),'eligible':pack(d for d in docs if d['status']=='reviewed'
                and granted(d['rights'],'train') and len(by_content[tuple(words(d['evidence']))])==1),
                'manifest':{'schema':'0.2.0','hash':digest(docs),'count':len(docs),
                            'versions':[(d['source'],d['version'],d['hash']) for d in docs]}}

def fixture():
    c=Catalog()
    for src,loc,body,unit in [('s','§S1','钢网开口 stencil aperture','mm'),
                              ('d','§D1','铜到板边 copper setback','mm'),
                              ('n','§N1','首件检查 first article','count')]:
        c.update('demo',src,'v1',loc,body,dict(id=src,unit=unit,condition='DEMO ONLY',value=1),
                 src,{a:dict(allowed=True,evidence='synthetic self-authored') for a in ACTIONS})
    return c

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--discover',choices=SOURCES)
    p.add_argument('--query')
    p.add_argument('--mode',choices=['keyword','tfidf'],default='tfidf')
    args=p.parse_args()
    print(encode(discover(args.discover) if args.discover else fixture().search('demo',args.query,args.mode)
                 if args.query else fixture().export('demo')))
