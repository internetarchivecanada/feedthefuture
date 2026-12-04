"""Copy feedthefuture.gov's pages and files from the Wayback Machine, as archived (id_), into DATA/raw.

    python -m ftf.copy run        # everything reachable from src/seeds.tsv; safe to stop and start again
    python -m ftf.copy status

Each address gets its best good capture (src/captures.jsonl.gz lists them, best first). A copy is kept only if it
passes a check for its type: a page must be a real page and not the "temporarily unavailable" notice; a PDF must
start and end like a PDF and not be exactly 1 MiB (the size at which some uploads to the Wayback Machine were cut);
other files must not be an error page. If the best capture fails, the next one is tried.

DATA/manifest.jsonl gets one line per address copied; DATA/missing.jsonl one per address a page asked for that has
no good capture. Pages and style sheets are read for the files they use, and those are copied too, including style
sheets, scripts and fonts the site loaded from other hosts.
"""
import collections, gzip, hashlib, json, os, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

from .common import (DATA, END, RAW, ROOT, SCRIPT_HOSTS, STYLE_HOSTS, UA, UP_HOST, WP_FROM, Versions, canon, ext_key,
                     host, key, load_captures, local_path, own, raw_path, read_manifest)

WORKERS = int(os.environ.get("FTF_WORKERS", "5"))
PDF_CACHE = os.environ.get("FTF_PDF_CACHE", "")        # folder of PDFs already fetched for the inventory check
NOTICE = b"This site is temporarily unavailable"
CSSURL = re.compile(r"""url\(\s*['"]?([^'")]+?)['"]?\s*\)""")
ABS_OWN = re.compile(r"https?:(?:\\?/){2}(?:(?:www\.)?feedthefuture\.gov|" + re.escape(UP_HOST) + r")[^\s\"'()<>\\,]*(?:\\/[^\s\"'()<>\\,]*)*", re.I)
ATTRS = ("href", "src", "data-src", "data-lazy-src", "data-bg", "data-background", "data-image", "poster")
SETS = ("srcset", "data-srcset")
NOT_FILES = re.compile(r"/wp-json|/xmlrpc|/wp-admin|/feed/?$|[?&]s=|/wp-login|/embed/?$|/search/?(\?|$)", re.I)
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".ico")
IMAGE_MAGIC = (b"\xff\xd8", b"\x89PNG", b"GIF8", b"RIFF", b"BM", b"II*", b"MM\x00*", b"\x00\x00\x01\x00", b"\x00\x00\x02\x00")
MAGIC = {".zip": b"PK", ".docx": b"PK", ".xlsx": b"PK", ".pptx": b"PK", ".woff": b"wOFF", ".woff2": b"wOF2"}


def looks_html(data):
    head = data[:600].lstrip().lower()
    return head.startswith(b"<!doctype html") or head.startswith(b"<html")


def check(data, mime, url, group):
    """'' when the copy is good, else the reason it is not."""
    if not data:
        return "empty"
    path = urlsplit(url).path.lower()
    ext = os.path.splitext(path)[1]
    if group in ("page", "page-list"):
        if len(data) < 1500 or b"<html" not in data[:3000].lower():
            return "not a full page"
        if NOTICE in data:
            return "the unavailable notice"
        return ""
    if "pdf" in (mime or "") or ext == ".pdf":
        if b"%PDF" not in data[:1024]:
            return "does not start like a PDF"
        if len(data) == 1048576:
            return "cut at exactly 1 MiB"
        if b"%%EOF" not in data[-4096:]:
            return "no PDF end marker"
        return ""
    if ext in IMAGE_EXT:
        if not data.startswith(IMAGE_MAGIC):
            return "not an image"
    elif ext in MAGIC:
        if not data.startswith(MAGIC[ext]):
            return "not a %s file" % ext[1:]
    elif looks_html(data) and "html" not in (mime or "") and ext not in (".html", ".htm", ""):
        return "an HTML page, not the file"
    if len(data) == 1048576 and ext not in (".css", ".js", ".svg"):
        return "cut at exactly 1 MiB"
    return ""


class Job:
    def __init__(self):
        self.caps = load_captures()
        self.versions = Versions(self.caps)
        self.manifest = read_manifest()
        self.lock = threading.Lock()
        self.local = threading.local()
        self.stats = collections.Counter()
        self.seen = set()
        self.missing = {}
        os.makedirs(os.path.join(DATA, "raw"), exist_ok=True)
        self.mf = open(os.path.join(DATA, "manifest.jsonl"), "a", encoding="utf-8")

    # -------------------------------------------------------------- fetching
    def session(self):
        if not hasattr(self.local, "s"):
            self.local.s = requests.Session()
            self.local.s.headers["User-Agent"] = UA
        return self.local.s

    def get(self, ts, url):
        """(bytes, timestamp served) or (None, reason)"""
        r = None
        for attempt in range(6):
            try:
                r = self.session().get(RAW.format(ts=ts, url=url), timeout=(20, 300))
            except requests.RequestException:
                r = None
                time.sleep(10 + 10 * attempt)
                continue
            if r.status_code in (429, 500, 502, 503, 504) or b"Temporarily Offline" in r.content[:400]:
                time.sleep(20 + 20 * attempt)
                r = None
                continue
            break
        if r is None:
            return None, "no answer"
        if r.status_code != 200:
            return None, "HTTP %s" % r.status_code
        data = r.content
        if data[:2] == b"\x1f\x8b":
            try:
                data = gzip.decompress(data)
            except Exception:
                pass
        m = re.search(r"/web/(\d{14})", r.url)
        return data, (m.group(1) if m else ts)

    def cached_pdf(self, srckey, ts):
        if not PDF_CACHE:
            return None
        h = hashlib.sha1(srckey.encode(), usedforsecurity=False).hexdigest()
        p = os.path.join(PDF_CACHE, h[:2], "%s-%s.pdf" % (h, ts))
        if os.path.exists(p):
            return open(p, "rb").read()
        return None

    def save(self, k, url, ts, mime, data, group, note=""):
        ext = os.path.splitext(urlsplit(url).path)[1].lower()
        if not re.match(r"^\.[a-z0-9]{1,5}$", ext):
            ext = ".html" if "html" in (mime or "") else ""
        rp = raw_path(k, ext)
        f = os.path.join(DATA, rp)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f + ".tmp", "wb") as out:
            out.write(data)
        os.replace(f + ".tmp", f)
        rec = dict(k=k, url=url, ts=ts, mime=mime, raw=rp, path=local_path(url, mime), bytes=len(data),
                   sha1=hashlib.sha1(data, usedforsecurity=False).hexdigest(), g=group)
        if note:
            rec["note"] = note
        with self.lock:
            self.manifest[k] = rec
            self.mf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            self.mf.flush()
            self.stats["copied " + group] += 1
        return rec

    def copy_own(self, k, url, frm):
        rec = self.caps.get(k)
        if not rec:
            with self.lock:
                self.stats["asked for, no good capture"] += 1
                self.missing.setdefault(k, dict(k=k, url=url, frm=frm))
            return None
        group = rec["g"]
        tried, kept_bad = [], None
        for ts, orig, mime, _len, srckey in rec["c"]:
            if group in ("page", "page-list") and not (WP_FROM <= ts < END):
                continue
            data = self.cached_pdf(srckey, ts) if orig.lower().split("?")[0].endswith(".pdf") else None
            served = ts
            if data is None:
                data, served = self.get(ts, orig)
                if data is None:
                    tried.append("%s %s" % (ts, served))
                    continue
            if group in ("page", "page-list") and served >= END:
                tried.append("%s served a later capture" % ts)
                continue
            why = check(data, mime, orig, group)
            if not why:
                note = ""
                if tried:
                    note = "newer captures not usable: " + "; ".join(tried)
                if srckey != k:
                    note = (note + " | " if note else "") + "copied from the file's earlier address"
                return self.save(k, orig, served, mime, data, group, note)
            tried.append("%s %s" % (ts, why))
            if kept_bad is None and ("1 MiB" in why or "end marker" in why):
                kept_bad = (orig, served, mime, data, why)
        if kept_bad:                                   # nothing whole exists: keep the cut copy and say so
            orig, served, mime, data, why = kept_bad
            return self.save(k, orig, served, mime, data, group, "INCOMPLETE: " + why + " | tried: " + "; ".join(tried))
        with self.lock:
            self.stats["no usable copy"] += 1
            self.missing.setdefault(k, dict(k=k, url=url, frm=frm, tried=tried))
        return None

    def copy_ext(self, k, url, ts, frm):
        """a style sheet, script or font the site loaded from another host: the capture nearest the page's own"""
        data, served = self.get(ts, url)
        if data is None or not data or looks_html(data):
            with self.lock:
                self.stats["other-host file, no capture"] += 1
                self.missing.setdefault(k, dict(k=k, url=url, frm=frm, ext=1))
            return None
        path = urlsplit(url).path.lower()
        mime = "text/css" if (path.endswith(".css") or "css" in url) and b"{" in data[:5000] else ("text/javascript" if path.endswith(".js") else "")
        return self.save(k, url, served, mime, data, "other-host")

    # -------------------------------------------------------------- discovery
    def discover(self, rec):
        """[(key, url, kind, timestamp of the page)] this page or style sheet needs"""
        f = os.path.join(DATA, rec["raw"])
        base = rec["url"]
        out = []
        is_css = "css" in (rec.get("mime") or "") or rec["path"].endswith(".css")
        is_page = rec["g"] in ("page", "page-list")
        if not (is_css or is_page):
            return out
        raw = open(f, "rb").read()
        refs, ext_refs = [], []
        if is_page:
            soup = BeautifulSoup(raw, "html.parser")
            for tag in soup.find_all(True):
                for a in ATTRS:
                    v = tag.get(a)
                    if v and isinstance(v, str):
                        u = urljoin(base, v.strip())
                        if tag.name == "a" and a == "href":
                            refs.append(u)
                        elif own(u):
                            refs.append(u)
                        elif tag.name == "script" and host(u) in SCRIPT_HOSTS:
                            ext_refs.append(u)
                        elif tag.name == "link" and "stylesheet" in " ".join(tag.get("rel") or []) and host(u) in STYLE_HOSTS:
                            ext_refs.append(u)
                for a in SETS:
                    for part in (tag.get(a) or "").split(","):
                        if part.strip():
                            refs.append(urljoin(base, part.strip().split()[0]))
                if tag.get("style"):
                    refs += [urljoin(base, m) for m in CSSURL.findall(tag["style"])]
            for st in soup.find_all("style"):
                refs += [urljoin(base, m) for m in CSSURL.findall(st.get_text())]
            text = raw.decode("utf-8", "replace")
            refs += [m.group(0).replace("\\/", "/") for m in ABS_OWN.finditer(text)]
        else:
            text = raw.decode("utf-8", "replace")
            for m in CSSURL.findall(text):
                if m.startswith("data:"):
                    continue
                u = urljoin(base, m.strip())
                (refs if own(u) else ext_refs).append(u)
            for m in re.findall(r"""@import\s+['"]([^'"]+)['"]""", text):
                u = urljoin(base, m)
                (refs if own(u) else ext_refs).append(u)
        for u in refs:
            u = u.split("#")[0]
            if not u.startswith("http") or not own(u) or NOT_FILES.search(u):
                continue
            k = canon(key(u))
            if not k:
                continue
            r = self.caps.get(k)
            if r is None:
                near = self.versions.nearest(k, rec["ts"])      # the same file saved under another version number
                if near:
                    out.append((near, self.caps[near]["c"][0][1], "own", rec["ts"]))
                    continue
                # a page that was never saved is not chased; a file is recorded as missing
                looks_file = re.search(r"\.[a-z0-9]{2,5}$", urlsplit(u).path.lower()) is not None
                if looks_file or host(u) == UP_HOST:
                    out.append((k, u, "own", rec["ts"]))
                continue
            out.append((k, u, "own", rec["ts"]))
        for u in ext_refs:
            u = u.split("#")[0]
            if u.startswith("//"):
                u = "https:" + u
            if not u.startswith("http") or host(u) not in STYLE_HOSTS:
                continue
            k = ext_key(u)
            out.append((k, k[4:], "ext", rec["ts"]))
        return out

    # -------------------------------------------------------------- the run
    def one(self, item):
        k, url, kind, ts, frm = item
        rec = self.manifest.get(k)
        if rec is None:
            rec = self.copy_ext(k, url, ts, frm) if kind == "ext" else self.copy_own(k, url, frm)
            time.sleep(0.15)
        if rec is None:
            return []
        try:
            return [(a, b, c, d, rec["url"]) for a, b, c, d in self.discover(rec)]
        except Exception:                       # one odd page must not stop the run
            with self.lock:
                self.stats["could not read for links"] += 1
            return []

    def run(self):
        queue = collections.deque()
        for line in open(os.environ.get("FTF_SEEDS") or os.path.join(ROOT, "src", "seeds.tsv"), encoding="utf-8"):
            k, group = line.rstrip("\n").split("\t")
            k = canon(k)
            rec = self.caps.get(k)
            if rec and k not in self.seen:
                self.seen.add(k)
                queue.append((k, rec["c"][0][1], "own", "", "seed"))
        print(time.strftime("%T"), "seeds:", len(queue), " already copied:", len(self.manifest), flush=True)
        t0 = time.time()
        with ThreadPoolExecutor(WORKERS) as ex:
            while queue:
                batch = [queue.popleft() for _ in range(min(len(queue), 80))]
                for found in ex.map(self.one, batch):
                    for item in found:
                        if item[0] not in self.seen:
                            self.seen.add(item[0])
                            queue.append(item)
                print(time.strftime("%T"), "queue", len(queue), "held", len(self.manifest), dict(self.stats), flush=True)
        with open(os.path.join(DATA, "missing.jsonl"), "w", encoding="utf-8") as f:
            for r in self.missing.values():
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        print("done in %.0f min" % ((time.time() - t0) / 60), dict(self.stats), "held:", len(self.manifest), "missing:", len(self.missing), flush=True)


def status():
    m = read_manifest()
    c = collections.Counter(r["g"] for r in m.values())
    print("copied:", len(m), dict(c), " bytes: %.2f GB" % (sum(r["bytes"] for r in m.values()) / 1e9))
    print("with a note:", sum(1 for r in m.values() if r.get("note")), " incomplete:", sum(1 for r in m.values() if r.get("note", "").startswith("INCOMPLETE")))
    p = os.path.join(DATA, "missing.jsonl")
    if os.path.exists(p):
        print("missing:", sum(1 for _ in open(p)))


if __name__ == "__main__":
    cmd = (sys.argv[1:] or [""])[0]
    if cmd == "run":
        Job().run()
    elif cmd == "status":
        status()
    else:
        print(__doc__)
