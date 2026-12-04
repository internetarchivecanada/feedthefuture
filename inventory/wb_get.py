"""Fetch Wayback Machine captures as archived (id_), one at a time, keeping every answer on disk.

    python3 wb_get.py 20250201000000 https://www.feedthefuture.gov/ [more ts url pairs...]

For each pair it follows the Wayback Machine's redirect to the nearest capture, saves the body under
samples/ and prints: asked timestamp, capture timestamp actually served, HTTP status, bytes, sha1, file.
A pair already fetched is read from samples/fetched.tsv and not asked for again.
"""
import hashlib, os, sys, time, urllib.request, urllib.error, re

HERE = os.path.dirname(os.path.abspath(__file__))
S = os.path.join(HERE, "samples")
LOG = os.path.join(S, "fetched.tsv")
UA = "WaybackMachineLabs-Inventory/1.0 (Internet Archive)"


def known():
    d = {}
    if os.path.exists(LOG):
        for line in open(LOG):
            p = line.rstrip("\n").split("\t")
            if len(p) >= 7:
                d[(p[0], p[1])] = p
    return d


def fetch(ts, url, tries=8):
    k = known()
    if (ts, url) in k:
        return k[(ts, url)]
    wait = 20
    for _ in range(tries):
        try:
            req = urllib.request.Request("https://web.archive.org/web/%sid_/%s" % (ts, url), headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=180) as r:
                body = r.read()
                final = r.geturl()
                status = r.status
            if b"Temporarily Offline" in body[:400]:
                raise IOError("temporarily offline")
            break
        except urllib.error.HTTPError as e:
            if e.code in (404, 403, 451):
                body, final, status = e.read(), e.geturl(), e.code
                break
            why = "HTTP %s" % e.code
        except Exception as e:
            why = type(e).__name__ + ": " + str(e)[:80]
        print("  no answer (%s); waiting %ss" % (why, wait), file=sys.stderr, flush=True)
        time.sleep(wait)
        wait = min(wait * 2, 300)
    else:
        return [ts, url, "", "fail", "0", "", ""]
    m = re.search(r"/web/(\d{14})", final)
    got = m.group(1) if m else ""
    sha = hashlib.sha1(body, usedforsecurity=False).hexdigest()
    name = "%s-%s.bin" % (got or ts, hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:10])
    open(os.path.join(S, name), "wb").write(body)
    row = [ts, url, got, str(status), str(len(body)), sha, name]
    with open(LOG, "a") as f:
        f.write("\t".join(row) + "\n")
    time.sleep(2)
    return row


if __name__ == "__main__":
    os.makedirs(S, exist_ok=True)
    a = sys.argv[1:]
    for i in range(0, len(a), 2):
        print("\t".join(fetch(a[i], a[i + 1])), flush=True)
