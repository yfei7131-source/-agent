"""Single-flight HTTPS. Only statically reviewed services, pinned public addresses, no redirects."""
import datetime as dt
import email.utils
import http.client
import ipaddress
import json
import re
import socket
import ssl
import subprocess
import time
import urllib.request
import urllib.robotparser
from pathlib import Path
from urllib.parse import urlsplit

API = "api.github.com"
PMC = "www.ebi.ac.uk"
HOSTS = {API, PMC,"api.crossref.org","pmc-oa-opendata.s3.amazonaws.com", "docs.kicad.org", "www.ti.com", "www.ipc.org",
         "www.global-electronics.org","jlcpcb.com","www.jlc.com","www.analog.com","www.st.com"}
def utc():
    return dt.datetime.now(dt.UTC).isoformat()

def public(ip):
    a = ipaddress.ip_address(ip)
    return (a.is_global and not a.is_reserved and not a.is_multicast and
            not a.is_loopback and not a.is_link_local and not a.is_unspecified and
            not getattr(a,"ipv4_mapped",None) and not getattr(a,"sixtofour",None))

def permitted_path(u):
    if u.path=="/robots.txt":return not u.query
    if u.hostname==API:
        from upstreams import REPOS
        parts=u.path.split("/")
        if len(parts)<4 or parts[1]!="repos" or "/".join(parts[2:4]) not in REPOS:return False
        suffix="/".join(parts[4:])+("?"+u.query if u.query else "")
        return bool(re.fullmatch(r"(?:git/ref/heads/[\w./%-]+|git/trees/[a-f0-9]{40}\?recursive=1|git/blobs/[a-f0-9]{40}|(?:license|contents/[\w./%()+-]+)\?ref=[0-9a-f]{40}|)",suffix))
    if u.hostname=="pmc-oa-opendata.s3.amazonaws.com":
        return not u.query and bool(re.fullmatch(r"/(PMC\d+\.1)/\1\.(?:json|xml)",u.path))
    if u.hostname==PMC:return u.path=="/europepmc/webservices/rest/search"
    if u.hostname=="api.crossref.org":return u.path=="/works"
    return u.hostname=="docs.kicad.org" and u.path=="/9.0/en/pcbnew/pcbnew.html" and not u.query

def retry(h):
    now = time.time()
    v = h.get("Retry-After", "60")
    try:
        delay = int(v)
    except ValueError:
        delay = email.utils.parsedate_to_datetime(v).timestamp() - now
    return max(now + max(60,delay), float(h.get("X-RateLimit-Reset",0)) if
               h.get("X-RateLimit-Remaining") == "0" else 0)

class Transport:
    def __init__(self, folder):
        self.home = Path(folder)
        self.home.mkdir(parents=True, exist_ok=True)
        self.policy = {}
        self.last = {}
        self.auth = None
        self.pool = {}

    def fetch(self, url, approved, method="GET", tag="", raw=False, cap=5_000_000):
        u = urlsplit(url)
        host = u.hostname
        if (host not in HOSTS or u.netloc != host or u.scheme != "https" or
            u.fragment or url not in approved or not permitted_path(u) or method not in ("GET","HEAD") or
            re.search(r'[\s\\]|(?:^|/)\.\.(?:/|$)|%2e|%2f',u.path,re.I)):
            raise ValueError("allowlist")
        robots = "https://" + host + "/robots.txt"
        if url != robots:
            if host not in self.policy:
                status,body,_ = self.fetch(robots,{robots},cap=512000)
                if status not in (200,404):
                    raise PermissionError("robots unavailable")
                policy = urllib.robotparser.RobotFileParser()
                policy.parse(body.decode("utf8","replace").splitlines() if status==200 else [])
                self.policy[host] = policy
            if not self.policy[host].can_fetch("MFGData",url):
                raise PermissionError("robots denied")
        hold = self.home/(host+".pause")
        if hold.exists() and float(hold.read_text()) > time.time():
            raise BlockingIOError("in backoff")
        interval = max(1,(self.policy[host].crawl_delay("MFGData") or 1) if host in self.policy else 1)
        time.sleep(max(0,self.last.get(host,0)+interval-time.monotonic()))
        start = self.last[host] = time.monotonic()
        log = dict(utc=utc(),url=url,method=method,route="pinned HTTPS",proxy_configured=bool(
            urllib.request.getproxies().get("https") and not urllib.request.proxy_bypass(host)))
        try:
            addrs = list(dict.fromkeys(v[4][0] for v in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)))
            log.update(dns=len(addrs),public=bool(addrs) and all(map(public,addrs)))
            if not log["public"]:
                raise PermissionError("unsafe DNS")
            c = self.pool.get(host)
            if not c or not c.sock or c.sock.getpeername()[0] not in addrs:
                if c: c.close()
                c = http.client.HTTPSConnection(host,timeout=12)
                self.pool[host] = c
                for ip in sorted(addrs,key=lambda a: ':' in a)[:2]:
                    try:
                        s = socket.create_connection((ip,443),timeout=18)
                        break
                    except OSError:
                        continue
                else:
                    raise ConnectionError("TCP")
                log["tcp"] = True
                with s:
                    c.sock = ssl.create_default_context().wrap_socket(s,server_hostname=host)
            log.update(tcp=True,tls=c.sock.version(),validated=True)
            headers = {"Accept-Encoding":"gzip","User-Agent":"MFGData/0.2 (+https://github.com/yfei7131-source/-agent)"}
            if host.endswith(".amazonaws.com"): headers["Connection"]="close"
            if tag: headers["If-None-Match"] = tag
            if host == API and url != robots:
                if self.auth is None:
                    self.auth = subprocess.check_output(["gh","auth","token","--hostname",API[4:]],
                        stderr=subprocess.DEVNULL,timeout=10).decode("ascii").strip()
                headers.update(Authorization="Bearer "+self.auth,
                    Accept="application/vnd.github."+("raw+" if raw else "")+"json")
            c.request(method,u.path+("?"+u.query if u.query else ""),headers=headers)
            r = c.getresponse()
            log.update(http=r.status,remaining=r.getheader("X-RateLimit-Remaining"))
            if r.status in (429,503) or r.getheader("Retry-After") or (
                r.status==403 and (host==API or log["remaining"]=="0")):
                hold.write_text(str(retry(r.headers)))
            if r.status != 200:
                c.close()
                return r.status,b"",{}
            if method=="HEAD":
                r.read()
                r.close()
            buf = bytearray()
            while method!="HEAD" and len(buf)<=cap:
                if time.monotonic()-start>75: raise TimeoutError()
                part=r.read1(65536)
                if not part: break
                buf.extend(part)
            if r.length: raise EOFError("truncated response")
            if len(buf)>cap: raise ValueError("size")
            if r.getheader("Content-Encoding")=="gzip":
                import gzip, io
                with gzip.GzipFile(fileobj=io.BytesIO(buf)) as gz:
                    buf = gz.read(cap+1)
                if len(buf)>cap: raise ValueError("inflated size")
            log["bytes"] = len(buf)
            return r.status,bytes(buf),{k:r.getheader(k) for k in ("ETag","Last-Modified","Content-Type")}
        except Exception as e:
            if host in self.pool: self.pool.pop(host).close()
            log["error"]=type(e).__name__
            raise
        finally:
            log["ms"]=round((time.monotonic()-start)*1000)
            with (self.home/"requests.jsonl").open("a",encoding="utf8") as f:
                print(json.dumps(log),file=f)

def lines(path):
    if path.exists():
        with path.open(encoding="utf8") as f:
            for line in f:
                yield json.loads(line)

def save(path,obj):
    tmp = path.with_suffix(path.suffix+".tmp")
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf8")
    tmp.replace(path)
