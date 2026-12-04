"""Fetch Wayback Machine captures of PDFs (id_: the file as archived), keep them, and record whether each is whole.

    python3 pdf_fetch.py LIST.tsv OUT.tsv [workers]     # LIST: urlkey <tab> timestamp <tab> original address

Files go to files/<xx>/<sha1 of urlkey>-<timestamp>.pdf next to this script; a capture already in OUT is not asked for again.
OUT columns: urlkey, asked timestamp, served timestamp, http status, bytes, sha1, starts with %PDF (1/0),
end marker %%EOF in the last 2,048 bytes (1/0), note ("exactly 1 MiB", "gzip removed", "not a PDF: ...").
"""
import gzip, hashlib, os, re, sys, threading, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.join(HERE, "files")
UA = "WaybackMachineLabs-Inventory/1.0 (Internet Archive)"
LOCK = threading.Lock()


def get(ts, url, tries=7):
    wait = 15
    for _ in range(tries):
        try:
            req = urllib.request.Request("https://web.archive.org/web/%sid_/%s" % (ts, url), headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=300) as r:
                body = r.read()
                if b"Temporarily Offline" in body[:400]:
                    raise IOError("offline")
                return r.status, r.geturl(), body
        except urllib.error.HTTPError as e:
            if e.code in (404, 403, 451):
                return e.code, e.geturl(), b""
        except Exception:
            pass
        time.sleep(wait)
        wait = min(wait * 2, 300)
    return 0, "", b""


def one(row, out):
    key, ts, url = row
    st, final, body = get(ts, url)
    note = []
    if body[:2] == b"\x1f\x8b":
        try:
            body = gzip.decompress(body)
            note.append("gzip removed")
        except Exception:
            note.append("bad gzip")
    m = re.search(r"/web/(\d{14})", final or "")
    served = m.group(1) if m else ""
    head = 1 if b"%PDF" in body[:1024] else 0
    eof = 1 if b"%%EOF" in body[-2048:] else 0
    if len(body) == 1048576:
        note.append("exactly 1 MiB")
    if body and not head:
        note.append("not a PDF: " + re.sub(r"\s+", " ", body[:50].decode("latin-1")))
    sha = hashlib.sha1(body, usedforsecurity=False).hexdigest() if body else ""
    if body:
        name = hashlib.sha1(key.encode(), usedforsecurity=False).hexdigest()
        d = os.path.join(FILES, name[:2])
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "%s-%s.pdf" % (name, ts)), "wb") as f:
            f.write(body)
    with LOCK:
        out.write("\t".join([key, ts, served, str(st), str(len(body)), sha, str(head), str(eof), "; ".join(note)]) + "\n")
        out.flush()
    time.sleep(0.3)


def main():
    lst, outp = sys.argv[1], sys.argv[2]
    workers = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    done = set()
    if os.path.exists(outp):
        for line in open(outp):
            p = line.split("\t")
            done.add((p[0], p[1]))
    rows = [tuple(l.rstrip("\n").split("\t")[:3]) for l in open(lst)]
    rows = [r for r in rows if (r[0], r[1]) not in done]
    print(time.strftime("%H:%M:%S"), "to fetch:", len(rows), flush=True)
    with open(outp, "a") as out, ThreadPoolExecutor(workers) as ex:
        for i, _ in enumerate(ex.map(lambda r: one(r, out), rows), 1):
            if i % 100 == 0:
                print(time.strftime("%H:%M:%S"), i, "fetched", flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
