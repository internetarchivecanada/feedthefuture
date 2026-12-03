"""Pull the whole Wayback Machine capture index for feedthefuture.gov (all hosts under the name), one page at a time.

    python3 cdx_pull.py            # resumable: pages already on disk are never asked for again

One request at a time, a pause between requests, and a long, growing wait whenever the index
answers "temporarily offline" or times out. Every page is kept in pages/ as gzip text.
"""
import gzip, os, sys, time, urllib.request, urllib.parse, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
JOBS = {   # name -> (folder for its pages, url, matchType)
    "s3": ("pages_s3", "cg-281711fb-71ea-422c-b02c-ef79f539e9d2.s3.us-gov-west-1.amazonaws.com", "host"),   # where the site kept its uploads
    "site": ("pages", "feedthefuture.gov", "domain"),
}
UA = "WaybackMachineLabs-Inventory/1.0 (Internet Archive)"
BASE = "https://web.archive.org/cdx/search/cdx"
FL = "urlkey,timestamp,original,mimetype,statuscode,digest,length"
PAUSE = 3


def get(params, timeout=600):
    url = BASE + "?" + urllib.parse.urlencode(params)
    wait = 30
    for attempt in range(60):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
                if r.status == 200 and b"Temporarily Offline" not in body[:400]:
                    return body
                why = "status %s" % r.status
        except urllib.error.HTTPError as e:
            why = "HTTP %s" % e.code
        except Exception as e:
            why = type(e).__name__ + ": " + str(e)[:80]
        print(time.strftime("%H:%M:%S"), "no answer (%s); waiting %ss" % (why, wait), flush=True)
        time.sleep(wait)
        wait = min(wait * 2, 600)
    raise SystemExit("gave up")


def pull(name):
    folder, url, mt = JOBS[name]
    PAGES = os.path.join(HERE, folder)
    Q = dict(url=url, matchType=mt, fl=FL)
    os.makedirs(PAGES, exist_ok=True)
    npath = os.path.join(PAGES, "numpages.txt")
    if name == "site" and os.path.exists(os.path.join(HERE, "numpages.txt")):
        npath = os.path.join(HERE, "numpages.txt")
    if os.path.exists(npath):
        n = int(open(npath).read())
    else:
        # asked without the field list: with it the index answers a row of dashes instead of the number
        n = int(get(dict(url=url, matchType=mt, showNumPages="true")).strip())
        open(npath, "w").write(str(n))
    print(name, "pages:", n, flush=True)
    for p in range(n):
        path = os.path.join(PAGES, "p%05d.txt.gz" % p)
        if os.path.exists(path):
            continue
        body = get(dict(Q, page=p))
        tmp = path + ".tmp"
        with gzip.open(tmp, "wb") as f:
            f.write(body)
        os.rename(tmp, path)
        print(time.strftime("%H:%M:%S"), name, "page", p + 1, "of", n, len(body), "bytes", body.count(b"\n"), "rows", flush=True)
        time.sleep(PAUSE)
    print(name, "done", flush=True)


def main():
    for name in (sys.argv[1:] or list(JOBS)):
        pull(name)


if __name__ == "__main__":
    main()
