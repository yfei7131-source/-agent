"""Single-writer Windows L4 exact replicas only. No command-line deletion."""
import contextlib,ctypes as ct,os,time,struct,shutil,json
from pathlib import Path
import storage_v3 as v
from storage_v3 import need
if os.name=='nt':
    import msvcrt
    api=ct.WinDLL('kernel32',use_last_error=True)
    api.CreateFileW.restype=ct.c_void_p
@contextlib.contextmanager
def writer():
    p=Path(os.environ['LOCALAPPDATA'])/'ZYD-Storage-Governance'/'writer.lck'
    v.plain(p)
    need(p.stat().st_nlink==1,'lock')
    with open(p,'r+b') as f:
        msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        try:yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
def identity(st):return [str(st.st_dev),hex(st.st_ino),st.st_size,st.st_mtime_ns,st.st_nlink]
def safe(p,target=False):
    p=v.plain(p)
    need(p.drive.upper()=='D:' and len(p.parts)>=4 and ':' not in str(p)[2:],'scope')
    v.relative('/'.join(p.parts[1:]))
    st=p.lstat()
    need(p.is_file() and st.st_nlink==1 and not st.st_file_attributes&(0x445610 | (7 if target else 0)),'attribute')
    if target:
        for q in p.parents:
            need(not os.path.lexists(q/'.git'),'worktree')
    return identity(st)
@contextlib.contextmanager
def locked(p,target=False):
    ident=safe(p,target)
    final=chr(92)*2+'?'+chr(92)+str(p)
    raw=api.CreateFileW(final,0x80010000 if target else 0x80000000,0 if target else 1,None,3,0x00200000,None)
    if raw==ct.c_void_p(-1).value:raise ct.WinError(ct.get_last_error())
    with os.fdopen(msvcrt.open_osfhandle(raw,os.O_RDONLY|os.O_BINARY),'rb') as f:
        h=ct.c_void_p(raw)
        name=ct.create_unicode_buffer(32768)
        need(api.GetFinalPathNameByHandleW(h,name,len(name),0) and name.value==final,'final path')
        need(identity(os.fstat(f.fileno()))==ident,'identity')
        info=ct.create_string_buffer(24)
        need(api.GetFileInformationByHandleEx(h,1,info,24),'allocation')
        alloc,n,links,pending,directory=struct.unpack_from('=qqIBB',info.raw)
        need(links==1 and not pending and not directory and n==ident[2],'changed')
        streams=ct.create_string_buffer(65536)
        need(api.GetFileInformationByHandleEx(h,7,streams,len(streams)),'streams')
        nxt,l,size=struct.unpack_from('=IIq',streams.raw)
        need(nxt==0 and n==size and streams.raw[24:24+l].decode('utf-16-le')=='::$DATA','ADS')
        yield f,h,ident,alloc
def audit_pair(target,keep,expected,root):
    p=Path(target)
    k=Path(keep)
    root=v.plain(root)
    need(p.is_relative_to(root) and len(root.parts)>=3 and not k.is_relative_to(root),'scope')
    with locked(k) as (f,_,kid,_),locked(p) as (g,_,pid,alloc):
        need(pid[2]==kid[2] and pid[2]>0 and v.transfer(g)==expected==v.transfer(f),'not identical')
        return dict(path=str(p),keep=str(k),root=str(root),sha256=expected,id=pid,kid=kid,allocated=alloc)
def fresh(epoch):need(0<=time.time()-epoch<900,'renew manifest')
def verify_one(r):
    with locked(Path(r['keep'])) as (f,_,kid,_):
        need(kid==r['kid'] and v.transfer(f)==r['sha256'],'lost keeper')
    need(not os.path.lexists(r['path']),'target present')
    return True
def active_proof(state,live):
    fresh(state['created'])
    need(live(state) is True,'busy or incomplete review')
def execute(state,records,journal,live,authorization=None,*,automatic=True):
    """Require an independently approved digest and a fresh activity/dependency callback.
    Manual historical governance needs its own evidence, never implicit fallback."""
    need(os.name=='nt' and records,'windows batch')
    need(authorization and authorization==v.digest(v.canonical([state,records,automatic])),'explicit approval binding')
    v.plain(Path(journal).parent)
    need(not Path(journal).exists(),'reconcile existing journal first')
    targets={Path(r['path']) for r in records}
    need(len(targets)==len(records) and not targets.intersection(Path(r['keep']) for r in records),'overlap')
    mode='AUTOMATIC_CLOSE' if automatic else 'HISTORICAL_REPLICA'
    need(state['mode']==mode and state['authorized'] is True,'mode')
    required=('delivery','remote_full','registration_readback','independent_restore','rebuild','owner_complete') if automatic else ('manual_scope','offline_restore','dependency_review')
    allowed={Path(p) for p in state['approved_roots']}
    for r in records:
        need(Path(r['root']) in allowed and len(Path(r['root']).parts)>=3 and r['allocated']>=0,'scope')
        need(Path(r['path']).is_relative_to(r['root']) and not Path(r['keep']).is_relative_to(r['root']),'bad root')
        v.inspect(state,r['path'])
    v.gates(state['proofs'],required)
    with writer():
        active_proof(state,live)
        with open(journal,'x',encoding='utf8') as log:
            def append(r,status):
                log.write(json.dumps([time.time(),r['path'],status],ensure_ascii=False)+'\n')
                log.flush()
                os.fsync(log.fileno())
            for r in records:
                fresh(state['created'])
                active_proof(state,live)
                v.inspect(state,r['path'])
                v.gates(state['proofs'],required)
                p=Path(r['path'])
                k=Path(r['keep'])
                with locked(k) as (f,_,kid,_):
                    need(kid==r['kid'] and v.transfer(f)==r['sha256'],'source changed')
                    with locked(p,True) as (g,h,pid,a):
                        need(pid==r['id'] and pid[2]==kid[2] and pid[2]>0 and a==r['allocated'] and v.transfer(g)==r['sha256'],'target changed')
                        need(identity(os.fstat(g.fileno()))==pid,'identity')
                        active_proof(state,live)
                        append(r,'PREPARED')
                        fresh(state['created'])
                        if not api.SetFileInformationByHandle(h,4,ct.byref(ct.c_int(1)),4):raise ct.WinError(ct.get_last_error())
                    need(not os.path.lexists(p),'pending')
                    append(r,'UNLINKED')
                verify_one(r)
                append(r,'VERIFIED')
def reconcile(records):
    result={}
    for r in records:
        if os.path.lexists(r['path']):result[r['path']]='REVIEW_AGAIN'
        else:
            verify_one(r)
            result[r['path']]='ABSENT_SOURCE_OK'
    return result

