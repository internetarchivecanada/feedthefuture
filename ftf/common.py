"""Names, dates and small helpers shared by the copy job and the build."""
import gzip, hashlib, json, os, re
from urllib.parse import urlsplit, unquote

import surt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("FTF_DATA", os.path.join(ROOT, "data"))
PUBLIC = os.environ.get("FTF_PUBLIC", os.path.join(ROOT, "public"))
BASE = os.environ.get("FTF_BASE", "/feedthefuture/")
SERVICE = "feedthefuture"                      # the studio service name; also what the shared bar marks as "this site"

SITE_HOSTS = {"feedthefuture.gov", "www.feedthefuture.gov"}
UP_HOST = "cg-281711fb-71ea-422c-b02c-ef79f539e9d2.s3.us-gov-west-1.amazonaws.com"   # where the WordPress site kept its uploads
MAIN = "gov,feedthefuture)"
UP = "com,amazonaws,us-gov-west-1,s3,cg-281711fb-71ea-422c-b02c-ef79f539e9d2)"

# Observed in the capture index and in captures read on 2026-12-03 (UTC); see README.
WP_FROM = "20181025000000"     # first capture of a WordPress file
LAST_HOME = "20250124211921"   # last capture of the full homepage
END = "20250126000000"         # from here every page that answered was the "temporarily unavailable" notice
SITEMAP_DAY = "20241103"       # the site's own sitemaps were captured 2024-11-03 to 2024-11-07

# Scripts from other hosts are copied and served only when they are plain libraries from one of these hosts.
# Everything else a page loaded from elsewhere (widgets, maps, trackers, sign-up forms) is left out: a copy of it
# would not work without its live service, and the live service must not be loaded from a rebuilt page.
SCRIPT_HOSTS = {"cdn.jsdelivr.net", "ajax.googleapis.com", "code.jquery.com", "cdnjs.cloudflare.com", "unpkg.com"}
STYLE_HOSTS = SCRIPT_HOSTS | {"fonts.googleapis.com", "fonts.gstatic.com", "use.fontawesome.com", "maxcdn.bootstrapcdn.com", "stackpath.bootstrapcdn.com"}

UA = "WaybackMachineLabs-FeedTheFutureRebuild/1.0 (Internet Archive)"
RAW = "https://web.archive.org/web/{ts}id_/{url}"
WB = "https://web.archive.org/web/{ts}/{url}"


def key(u):
    """The capture index's key for an address (host reversed, lower case, no www, no trailing slash)."""
    try:
        return surt.surt(u)
    except Exception:
        return None


def host(u):
    return (urlsplit(u).hostname or "").lower()


def own(u):
    h = host(u)
    return h in SITE_HOSTS or h == UP_HOST


def ext_key(u):
    """The name under which a file from another host is kept. Library hosts carry the version in the path, so the
    "?ver=..." the site added (its WordPress version at the time) is dropped: one copy serves every page."""
    u = u.split("#")[0]
    if u.startswith("//"):
        u = "https:" + u
    if host(u) in SCRIPT_HOSTS:
        u = u.split("?")[0]
    return "ext:" + u


def canon(k):
    """One name for an upload whichever address it was served from: before 2019 the site served its uploads from
    www.feedthefuture.gov/wp-content/uploads/, afterwards from the storage host under /uploads/."""
    if k and k.startswith(MAIN + "/wp-content/uploads/"):
        return UP + k[len(MAIN + "/wp-content"):]
    return k


def load_captures():
    """key -> record from src/captures.jsonl.gz; uploads known at both addresses are merged under the storage-host key."""
    recs = {}
    with gzip.open(os.path.join(ROOT, "src", "captures.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            r["c"] = [c + [r["k"]] for c in r["c"]]
            recs[r["k"]] = r
    out = {}
    for k, r in recs.items():
        ck = canon(k)
        if ck == k:
            out.setdefault(k, r)
            if out[k] is not r:                 # the old-address twin came first: put the storage-host captures ahead
                out[k] = dict(r, c=r["c"] + out[k]["c"])
        else:
            if ck in out:
                out[ck]["c"] = out[ck]["c"] + r["c"]
            else:
                out[ck] = dict(r, k=ck, g="upload")
    return out


class Versions:
    """The site's style sheets and scripts carry a version number in their address (index.css?ver=202523) that changed
    every few weeks. Many of those exact addresses were never saved, though the same file was saved under another
    number. For an address with no good copy, this finds the saved address of the same file whose copy is nearest
    in time to the page that asks for it."""

    def __init__(self, caps):
        self.by_path = {}
        for k, r in caps.items():
            if r["g"] == "asset":
                self.by_path.setdefault(k.split("?", 1)[0], []).append((self.day(r["c"][0][0]), k))

    @staticmethod
    def day(ts):
        import datetime
        try:
            return datetime.date(int(ts[:4]), int(ts[4:6]), int(ts[6:8])).toordinal()
        except ValueError:
            return 0

    def nearest(self, k, ts):
        sibs = self.by_path.get(k.split("?", 1)[0])
        if not sibs:
            return None
        d = self.day(ts)
        return min(sibs, key=lambda x: (abs(x[0] - d), x[1]))[1]


def raw_path(k, ext=""):
    h = hashlib.sha1(k.encode("utf-8"), usedforsecurity=False).hexdigest()
    return os.path.join("raw", h[:2], h + ext)


EXT_OK = re.compile(r"^\.[A-Za-z0-9]{1,5}$")


def local_path(url, mime=""):
    """Where an address lives in the rebuilt site (no leading slash, percent-decoding done)."""
    sp = urlsplit(url)
    h = (sp.hostname or "").lower()
    path = unquote(sp.path) or "/"
    path = re.sub(r"/{2,}", "/", path)
    if h == UP_HOST:
        path = "/wp-content" + path            # uploads go back where the site itself first served them from
    elif h not in SITE_HOSTS:
        path = "/_ext/" + h + path             # a style sheet, script or font the site loaded from another host
    page = "html" in (mime or "")
    root, ext = os.path.splitext(path)
    if not EXT_OK.match(ext) and not page:      # a style sheet or script served from an address with no file ending
        add = ".css" if "css" in (mime or "") else (".js" if "javascript" in (mime or "") else "")
        if add:
            path = path.rstrip("/") + add
    if sp.query:
        m = re.match(r"^pg=(\d+)$", sp.query)
        if page and m:
            return (path.rstrip("/") + "/pg-" + m.group(1) + "/index.html").lstrip("/")
        hq = hashlib.sha1(sp.query.encode(), usedforsecurity=False).hexdigest()[:8]
        root, ext = os.path.splitext(path)
        if page or not EXT_OK.match(ext):
            return (path.rstrip("/") + "/q-" + hq + "/index.html").lstrip("/")
        return (root + "-q" + hq + ext).lstrip("/")
    root, ext = os.path.splitext(path)
    if path.endswith("/") or (page and ext.lower() not in (".html", ".htm")) or (not ext and not mime):
        return (path.rstrip("/") + "/index.html").lstrip("/")
    return path.lstrip("/")


def read_manifest():
    """key -> newest record from data/manifest.jsonl (later lines replace earlier ones)."""
    m = {}
    p = os.path.join(DATA, "manifest.jsonl")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                m[r["k"]] = r
    return m
