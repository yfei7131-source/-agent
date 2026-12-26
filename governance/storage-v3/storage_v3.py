"""ZYD storage lifecycle 3.0. Python 3.11+. Local read-only CLI, explicit writer API."""
import argparse,base64,bisect,hashlib,io,json,os,re,shutil,stat,subprocess,time,uuid,zipfile
from pathlib import Path, PureWindowsPath
BLOCK=1024*1024
LEVELS=('E0','E1','E2','E3','E4')
GATES=tuple('G%02d'%i for i in range(1,16))
class Blocked(ValueError):pass
def need(ok,why):
    if not ok:raise Blocked(why)
def canonical(x):
    return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
def digest(b):return hashlib.sha256(b).hexdigest()
def transfer(src,dst=None):
    z=hashlib.sha256()
    while data:=src.read(BLOCK):
        if dst:dst.write(data)
        z.update(data)
    return z.hexdigest()
def sha(p):
    with open(p,'rb') as f:return transfer(f)
def load(p):return json.loads(Path(p).read_text('utf-8-sig'))
def store(p,data):
    p=Path(p)
    t=p.with_name(p.name+'.'+uuid.uuid4().hex+'.partial')
    with t.open('xb') as f:
        f.write(canonical(data))
        f.flush()
        os.fsync(f.fileno())
    os.replace(t,p)
def relative(s):
    bad='<>:"\\|?*'
    need(s and all(ord(c)>=32 and c not in bad for c in s),'unsafe name')
    for part in s.split('/'):
        need(part and part.rstrip(' .')==part and not PureWindowsPath(part).is_reserved() and part.casefold()!='.git','unsafe part')
    return s
def plain(p):
    p=Path(p)
    need(p.is_absolute() and p.resolve(strict=True)==p,'path not canonical')
    for q in (p,*p.parents):
        st=q.lstat()
        need(not stat.S_ISLNK(st.st_mode) and not getattr(st,'st_file_attributes',0)&0x445400,'link or placeholder')
    return p
def snapshot(root,names):
    root=plain(root)
    result={}
    keys=set()
    for name in sorted(names):
        p=plain(root/relative(name))
        need(p.is_file() and name.casefold() not in keys,'duplicate or non-file')
        keys.add(name.casefold())
        st=p.stat()
        h=sha(p)
        st2=p.stat()
        need((st.st_ino,st.st_size,st.st_mtime_ns)==(st2.st_ino,st2.st_size,st2.st_mtime_ns),'changed')
        result[name]=[st.st_size,h]
    return result
def delta(base,current,parent):
    need(re.fullmatch('[a-f0-9]{40}',parent),'parent pin')
    return dict(parent=parent,base=digest(canonical(base)),current=digest(canonical(current)),
        changes={p:('DROP' if p not in current else 'ADD' if p not in base else 'MODIFY' if base[p]!=current[p] else 'INHERIT') for p in sorted(set(base)|set(current))})
def newdir(root):
    root=Path(root)
    plain(root.parent)
    root.mkdir(exist_ok=False)
    return plain(root)
def materialize(base,overlay,dest,manifest,changes):
    need(digest(canonical(manifest))==changes['current'],'manifest')
    root=newdir(dest)
    for name,(n,h) in manifest.items():
        src=plain(Path(base if changes['changes'][name]=='INHERIT' else overlay)/relative(name))
        p=root/name
        p.parent.mkdir(parents=True,exist_ok=True)
        plain(p.parent)
        with src.open('rb') as f,p.open('xb') as g:need(transfer(f,g)==h and g.tell()==n,'dependency')
    need(snapshot(root,manifest)==manifest,'incremental restore')
class Sink:
    def __init__(self,f):self.f=f;self.z=hashlib.sha256()
    def tell(self):return self.f.tell()
    def write(self,data):
        n=self.f.write(data)
        need(n==len(data),'short write')
        self.z.update(data)
        return n
    def flush(self):self.f.flush()
def pack(root,manifest,output,context):
    root=plain(root)
    output=Path(output)
    plain(output.parent)
    need(output.suffix.lower()=='.zip' and not output.is_relative_to(root) and manifest,'one external ZIP')
    need(not {'manifest.json','sha256sums'}.intersection(s.casefold() for s in manifest),'reserved name')
    need({'HANDOFF.md','VERSION_INDEX.json','GITHUB_RECEIPT.json'}<=set(manifest),'delivery contract')
    need(not any(zipfile.is_zipfile(plain(root/relative(s))) for s in manifest),'nested ZIP')
    need(snapshot(root,manifest)==manifest,'inputs changed')
    with output.open('xb') as f:
        sink=Sink(f)
        with zipfile.ZipFile(sink,'w',zipfile.ZIP_DEFLATED,allowZip64=True) as z:
            for name,(n,h) in sorted(manifest.items()):
                with plain(root/relative(name)).open('rb') as src,z.open(name,'w',force_zip64=True) as dst:
                    need(transfer(src,dst)==h and src.tell()==n,'source changed')
            inner=canonical(dict(context=context,files=manifest))
            z.writestr('MANIFEST.json',inner)
            z.writestr('SHA256SUMS',sums(manifest,inner))
            members=[[e.filename,e.file_size,e.compress_type,e.compress_size] for e in z.infolist()]
        sink.flush()
        os.fsync(f.fileno())
        result=dict(bytes=f.tell(),sha256=sink.z.hexdigest(),members=members,files=manifest,context=context)
    verify(output,result)
    return result
def sums(files,inner):
    items={**files,'MANIFEST.json':[len(inner),digest(inner)]}
    return ''.join(v[1]+'  '+n+chr(10) for n,v in sorted(items.items())).encode()
def verify(data,index,dest=None):
    if hasattr(data,'seek'):
        data.seek(0)
        need(transfer(data)==index['sha256'] and data.tell()==index['bytes'],'overall hash')
        data.seek(0)
    else:need(plain(data).stat().st_size==index['bytes'] and sha(data)==index['sha256'],'ZIP hash')
    with zipfile.ZipFile(data) as z:
        names=z.namelist()
        files=index['files']
        need(names==sorted(files)+['MANIFEST.json','SHA256SUMS'] and len({n.casefold() for n in names})==len(names),'order or collision')
        need([[e.filename,e.file_size,e.compress_type,e.compress_size] for e in z.infolist()]==index['members'],'central directory')
        need(z.read('MANIFEST.json')==canonical(dict(context=index['context'],files=files)),'inner manifest')
        inner=z.read('MANIFEST.json')
        need(z.read('SHA256SUMS')==sums(files,inner),'checksums')
        if dest:
            root=newdir(dest)
            for n in ('MANIFEST.json','SHA256SUMS'):
                with (root/n).open('xb') as g:g.write(z.read(n))
        for name,(n,h) in files.items():
            e=z.getinfo(relative(name))
            need(e.file_size==n and not stat.S_ISLNK(e.external_attr>>16),'entry')
            with z.open(e) as f:
                if dest:
                    p=root/name
                    p.parent.mkdir(parents=True,exist_ok=True)
                    plain(p.parent)
                    with p.open('xb') as g:v=transfer(f,g)
                else:v=transfer(f)
                need(v==h,'member hash')
        if dest:need(snapshot(root,files)==files,'restored bytes')
    return True
def gitid(b):return hashlib.sha1(b'blob %d\0'%len(b)+b).hexdigest()
def send(path,index,put,fetch,checkpoint,size=4*BLOCK):
    need(0<size<=8*BLOCK,'part size')
    verify(path,index)
    tag=digest(canonical(index))
    state=load(checkpoint) if Path(checkpoint).exists() else dict(tag=tag,size=size,parts=[])
    need(state['tag']==tag and state['size']==size,'wrong checkpoint')
    parts=state['parts']
    with open(path,'rb') as f:
        j=0
        while data:=f.read(size):
            r=dict(part=j,offset=j*size,bytes=len(data),sha256=digest(data),oid=gitid(data))
            if j<len(parts):need(parts[j]==r,'changed receipt')
            try:ok=j<len(parts) and fetch(r['oid'])==data
            except (FileNotFoundError,KeyError):ok=False
            if not ok:
                need(put(data)==r['oid'] and fetch(r['oid'])==data,'readback')
                if j==len(parts):parts.append(r)
                store(checkpoint,state)
            j+=1
    need(j==len(parts),'extra part')
    return parts
class Readback(io.RawIOBase):
    """Bounded memory, seekable SHA-checked remote range reader."""
    def __init__(self,index,parts,fetch):
        self.fetch=fetch
        self.parts=parts
        self.pos=self.n=0
        self.starts=[]
        self.prev=-1
        for j,r in enumerate(parts):
            need(r['part']==j and r['offset']==self.n and 0<r['bytes']<=8*BLOCK,'range')
            self.starts.append(self.n)
            self.n+=r['bytes']
        need(parts and self.n==index['bytes'],'missing')
    def seekable(self):return True
    def tell(self):return self.pos
    def seek(self,n,whence=0):
        self.pos=(0,self.pos,self.n)[whence]+n
        need(self.pos>=0,'seek')
        return self.pos
    def read(self,n=-1):
        stop=self.n if n<0 else min(self.n,self.pos+n)
        result=bytearray()
        while self.pos<stop:
            j=bisect.bisect_right(self.starts,self.pos)-1
            r=self.parts[j]
            if self.prev!=j:
                b=self.fetch(r['oid'])
                need(len(b)==r['bytes'] and digest(b)==r['sha256'] and gitid(b)==r['oid'],'remote chunk')
                self.buf=b
                self.prev=j
            at=self.pos-self.starts[j]
            piece=self.buf[at:at+stop-self.pos]
            result.extend(piece)
            self.pos+=len(piece)
        return bytes(result)
def tool(spec,version):
    need(spec['version']==version and version not in ('','UNVERIFIED'),'version conflict')
    p=plain(spec['path'])
    need(spec['sha256']==sha(p),'tool bytes')
    return p
def query(paths,candidate):
    p=Path(candidate)
    return [x for x in paths if Path(x)==p or Path(x) in p.parents or p in Path(x).parents]
def evidence(row):
    need(row['status']=='PASS' and row['sha256']==sha(plain(row['file'])),'missing evidence')
def gates(proofs,required=GATES):
    for k in required:evidence(proofs[k])
    return True
def classify(row):
    need(row['level'] in LEVELS,'experiment class')
    if row['level'] in ('E3','E4'):evidence(row['proof'])
    return row['level']
def inspect(state,candidate):
    need(state['project'] and state['version'] and state['owner'],'owner')
    paths=[]
    for group in ('active','baseline','shared','keepers','cross_project','history','unique','worktrees','experiments'):
        paths.extend(state[group])
    need(not query(paths,candidate),'protected path')
    need(state['level']=='L4' and state['unique_excluded'] is True,'not L4')
    gates(state['proofs'],('G01','G04','G06','G12','G13','G14','G15'))
    return True
def main():
    a=argparse.ArgumentParser()
    a.add_argument('action',choices=['audit','verify','lookup','gates','preflight','tool'],default='audit',nargs='?')
    a.add_argument('--record')
    a.add_argument('--target')
    a.add_argument('--version')
    x=a.parse_args()
    obj=load(x.record or Path(__file__).with_name('policy.json'))
    if x.action=='verify':print(verify(x.target,obj))
    elif x.action=='lookup':print(query(obj['keepers'],x.target))
    elif x.action=='gates':print(gates(obj['proofs']))
    elif x.action=='preflight':print(inspect(obj,x.target))
    elif x.action=='tool':print(tool(obj,x.version))
    else:print(json.dumps(obj,ensure_ascii=False,indent=2))
if __name__=='__main__':main()

