"""Local only. Print statistics without queries, hits, private IDs or contents."""

import hashlib
import json
import statistics
import sys
import threading
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from integration.catalog import DATA, Catalog, Query, coverage


def compare(path: Path):
    raw = (DATA / "blind.json").read_bytes()
    assert (
        hashlib.sha256(raw).hexdigest()
        == "264d1d626698c8d2e5cf44d74ea4c1160d767bd0a62e5d08d1c45d1a146633a7"
    )
    items = json.loads(raw)["items"]
    before = hashlib.sha256(path.read_bytes()).digest()
    source = Catalog(path, "live")
    results = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "usage": "approved local R45 snapshot, read only",
        **coverage(source),
    }
    ref = []
    for route in ("cli", "sqlite"):
        proc = psutil.Process()
        running = threading.Event()
        peaks = [0, 0]

        def sample(proc=proc, running=running, peaks=peaks):
            while not running.wait(0.012):
                try:
                    peaks[0] = max(peaks[0], proc.memory_info().rss)
                    peaks[1] = max(
                        peaks[1], sum(c.memory_info().rss for c in proc.children())
                    )
                except psutil.NoSuchProcess:
                    pass

        watcher = threading.Thread(target=sample, daemon=True)
        watcher.start()
        times = []
        comparison = []
        stats = {}
        try:
            for mode in ("keyword", "tfidf"):
                stats[mode] = {}
                for domain, q, key, n, token in items:
                    t = time.perf_counter()
                    hits = source.search(Query(domain, q, mode), route)
                    times.append(round(1000 * (time.perf_counter() - t), 3))
                    comparison.append(hits)
                    d = stats[mode].setdefault(
                        domain, {"hit": 0, "exact": 0, "refuse": 0, "n": 0}
                    )
                    d["n"] += 1
                    if key:
                        with source.open() as db:
                            body = db.execute(
                                "select body from evidence where project='live' and id=?",
                                (key,),
                            ).fetchone()[0]
                        assert token in body.splitlines()[n - 1]
                        d["hit"] += int(any(h["source"] == key for h in hits))
                        d["exact"] += int(
                            any(
                                h["source"] == key
                                and h["line"] == n
                                and hashlib.sha256(body.encode()).hexdigest()
                                == h["sha256"]
                                for h in hits
                            )
                        )
                    else:
                        d["refuse"] += int(not hits)
            if not ref:
                ref = comparison
        finally:
            running.set()
            watcher.join()
        results[route] = {
            "queries": len(times),
            "cold_ms": times[0],
            "median_ms": statistics.median(times),
            "p95_nearest_rank_ms": max(times),
            "process_peak_rss_sampled": peaks[0],
            "child_peak_rss_sampled": peaks[1],
            "matched": sum(a == b for a, b in zip(ref, comparison, strict=True)),
            "results": stats,
            "latencies_ms": times,
        }
    assert hashlib.sha256(path.read_bytes()).digest() == before
    results["unchanged"] = True
    print(json.dumps(results, indent=1))
    assert results["sqlite"]["matched"] == 18
    for route in ("cli", "sqlite"):
        for domains in results[route]["results"].values():
            for d in domains.values():
                assert list(d.values()) == [2, 2, 1, 3]


if __name__ == "__main__":
    compare(Path(sys.argv[1]))
