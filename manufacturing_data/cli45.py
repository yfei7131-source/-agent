"""Offline read interface, and explicit operator-only migration and event commands."""
import sys,json,argparse,re
from pathlib import Path
from store45 import connect,FIELDS,encode,hashtext
from workflow import Flow,attach,cases
R2="695cd5c344abe7849aee32666215d496e3688b32"
def adapter(s,row,source,expected_revision):
    # External binding is required. R2's policy version is not a document revision.
    fields="id rule object value op limit unit tolerance status xy source note raw version".split()
    if not all(k in row for k in fields) or not isinstance(row["source"],list) or not row["version"]:
        raise ValueError("R2 row")
    d=s.binding(source)
    if expected_revision!=d["revision"]:raise ValueError("stale binding")
    return dict(interface="R45/1",ref=R2,project=s.p,row_id=row["id"],policy_version=row["version"],
                source=source,locator=d["locator"],version=d["version"],sha256=d["sha256"],status=d["state"],
                release=False)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("database",type=Path)
    p.add_argument("project")
    p.add_argument("op",choices="init search list get candidates labels snapshot restore feedback review revoke withdraw attach r2".split())
    p.add_argument("args",nargs="*")
    p.add_argument("--mode",choices=("keyword","tfidf"),default="tfidf")
    a=p.parse_args()
    write=a.op in ("init","restore","feedback","review","revoke","withdraw","attach")
    con=connect(a.database,not write)
    s=Flow(con,a.project)
    def snapshot():
        for row in s.snapshot():print(row)
    def restore(path,manifest):
        with open(path,encoding="utf8") as f:s.restore(f,set(Path(manifest).read_text().splitlines()))
    def simulated(path,source,revision):
        return adapter(s,json.loads(Path(path).read_text(encoding="utf8")),source,revision)
    result={"init":lambda:"v1","get":s.source,"list":s.objects,"candidates":s.candidates,
            "labels":s.rebuild,"snapshot":snapshot,"restore":restore,"withdraw":s.withdraw,
            "feedback":s.feedback,"review":s.review,"revoke":s.revoke,"attach":lambda:(attach(s),cases(s)),
            "r2":simulated,"search":lambda d,q:s.search(d,q,a.mode)}[a.op](*a.args)
    if result is not None:print(encode(result))
    con.close()
if __name__=="__main__":main()
