"""Build the static site in PUBLIC from the copies in DATA.

    python -m ftf.build            # everything, then the search index
    python -m ftf.build nosearch   # skip the search index (quicker, for looking at pages)

Every saved page is written with its links pointing inside the rebuild (or, for anything not held, at the Wayback
Machine), with the shared "USAID, Rebuilt" bar, a notice saying which capture it is, and the Labs footer. Tracking
scripts and share buttons are taken out. Pages the rebuild adds (About, search, the complete lists, documents,
what is not saved, 404, sitemap.xml) are made in ftf/pages.py.
"""
import collections, html, html.entities, os, re, shutil, subprocess, sys, time
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

from . import pages, rebuilt_strip
from .common import (BASE, DATA, PUBLIC, SCRIPT_HOSTS, SERVICE, SITE_HOSTS, SITEMAP_DAY, STYLE_HOSTS, UP_HOST, WB,
                     Versions, canon, ext_key, host, key, load_captures, own, read_manifest)

DROP_SCRIPTS = re.compile(r"googletagmanager|google-analytics|gtag\(|GoogleAnalyticsObject|dap\.digitalgov|Universal-Federated-Analytics|siteimproveanalytics|go-mpulse|BOOMR", re.I)
DROP_RELS = {"https://api.w.org/", "edituri", "wlwmanifest", "shortlink", "pingback", "dns-prefetch", "preconnect", "profile"}
CSSURL = re.compile(r"""url\(\s*['"]?([^'")]+?)['"]?\s*\)""")
LEFT = re.compile(r"(https?://web\.archive\.org/web/\d+[a-z_]*/)?(https?:(?:\\?/){2}(?:(?:www\.)?feedthefuture\.gov|" + re.escape(UP_HOST) + r")[^\s\"'()<>\\,]*(?:\\/[^\s\"'()<>\\,]*)*)", re.I)
ATTRS = ("href", "src", "data-src", "data-lazy-src", "data-bg", "data-background", "data-image", "poster")
SETS = ("srcset", "data-srcset")
LISTING = re.compile(r"/page/\d+/|^(stories|resources|newsletters)/\d+/|/pg-\d+/")
ITEM = ("article", "resource", "press", "photo", "video")
# the site's own names for its filters -> the names the rebuild's search page uses
PARAM = {"q": "q", "s": "q", "countries": "country", "sel_country": "country", "tag": "tag", "sectors": "sector",
         "resource_type": "rtype", "sel_rtype": "rtype", "sel_topic": "topic", "sel_year": "year", "types": "type",
         "article_type": "atype"}
TYPE_OF = {"article": "article", "resource": "resource", "press": "press", "photo": "photo", "video": "video", "country": "country"}
# what each of the site's list pages listed, in the rebuild's search terms (its Press page listed the press releases)
LIST_TYPE = {"/press": [("type", "article"), ("atype", "press-release")], "/resources": [("type", "resource")], "/stories": [("type", "article")]}


# Browsers decode a few dozen old entity names even when the closing semicolon is missing ("&nbspMissed" shows as a
# space, then "Missed"). Python's parser does not, and would print them as text. So, in the text of a page (never
# inside tags, scripts or styles, where the rule differs), the semicolon is put back before parsing.
_LEGACY = sorted((k for k in html.entities.html5 if not k.endswith(";")), key=len, reverse=True)
LEGACY = re.compile(r"&(%s)(?!;)" % "|".join(_LEGACY))
NOT_TEXT = re.compile(r"<(script|style)\b.*?</\1\s*>|<!--.*?-->|<[^>]*>", re.S | re.I)


def read_page(path):
    text = open(path, "rb").read().decode("utf-8", "replace")
    if "&" not in text:
        return text
    out, pos = [], 0
    for m in NOT_TEXT.finditer(text):
        if m.start() > pos:
            out.append(LEGACY.sub(r"&\1;", text[pos:m.start()]))
        out.append(m.group(0))
        pos = m.end()
    out.append(LEGACY.sub(r"&\1;", text[pos:]))
    return "".join(out)


def fmt_day(ts):
    return time.strftime("%B %-d, %Y", time.strptime(ts[:8], "%Y%m%d"))


def strip_index(p):
    return p[: -len("index.html")] if p.endswith("index.html") else p


class Build:
    def __init__(self):
        self.caps = load_captures()
        self.versions = Versions(self.caps)
        self.held = read_manifest()
        self.out = PUBLIC + ".next"
        self.now = time.localtime()
        self.labels = collections.defaultdict(dict)      # filter -> slug -> label, for the search page
        self.meta = {}                                   # key -> what the lists and the search index say about a page
        self.docs = collections.defaultdict(list)        # document key -> keys of the pages that link to it
        self.stats = collections.Counter()

    # ---------------------------------------------------------------- links
    def href(self, rec):
        return BASE + quote(strip_index(rec["path"]))

    def search_link(self, sp):
        """the rebuild's own page for one of the site's search, filter or page-number addresses; None if it is not one"""
        path = sp.path.rstrip("/").lower()
        qs = parse_qsl(sp.query, keep_blank_values=False)
        if not (path == "/search" or (qs and (path in LIST_TYPE or path.startswith("/topic/")))):
            return None
        out = []
        if path in LIST_TYPE:
            out += LIST_TYPE[path]
        if path.startswith("/topic/"):
            out.append(("topic", path.split("/")[2]))
        seen = set(out)
        for name, val in qs:
            n = PARAM.get(re.sub(r"(\[\d*\]|%5b\d*%5d)$", "", name.lower()))
            if n and val and (n, val) not in seen:
                seen.add((n, val))
                out.append((n, val if n == "q" else val.lower()))
        if path in ("/stories", "/resources") and len(out) == 1:      # nothing but a page number: the complete list
            return BASE + ("all-pages/stories/" if path == "/stories" else "all-pages/resources/")
        return BASE + "search/" + ("?" + urlencode(out) if out else "")

    def rewrite(self, u, base, ts, what="link"):
        u = (u or "").strip()
        if not u or u.startswith(("#", "mailto:", "tel:", "javascript:", "data:", "about:", "blob:")):
            return u
        full = urljoin(base, u)
        frag = ("#" + full.split("#", 1)[1]) if "#" in full else ""
        full = full.split("#")[0]
        sp = urlsplit(full)
        if sp.scheme not in ("http", "https"):
            return u
        if own(full):
            k = canon(key(full))
            r = self.held.get(k)
            if r is None and k not in self.caps:
                r = self.held.get(self.versions.nearest(k, ts))     # the same file saved under another version number
                if r:
                    self.stats["style sheets and scripts taken from another version number"] += 1
            if r:
                return self.href(r) + frag
            if host(full) in SITE_HOSTS:
                s = self.search_link(sp)
                if s:
                    return s
                if sp.path in ("", "/") and not sp.query:
                    return BASE + frag
            c = self.caps.get(k)
            self.stats["links to own addresses not held"] += 1
            t = c["c"][0][0] if c else ts
            if what == "img":
                return "https://web.archive.org/web/%sim_/%s" % (t, full)
            return WB.format(ts=t, url=full) + frag
        r = self.held.get(ext_key(full)) if host(full) in STYLE_HOSTS else None
        if r:
            return self.href(r)
        if what == "img":
            return "https://web.archive.org/web/%sim_/%s" % (ts, full)
        if what == "frame":
            return "https://web.archive.org/web/%sif_/%s" % (ts, full)
        return WB.format(ts=ts, url=full) + frag

    # ---------------------------------------------------------------- what each page is
    def read_meta(self, k, rec, soup):
        path = rec["path"]
        section = path.split("/")[0] if "/" in path else ""
        main = soup.find("main") or soup.find(id="main")
        h1 = (main or soup).find("h1")
        title = h1.get_text(" ", strip=True) if h1 else ""
        title = re.sub(r"\s+", " ", title.replace("&nbsp;", " ").replace("\xa0", " ")).strip()   # some headlines print a stray "&nbsp;"
        if not title and soup.title:
            title = re.sub(r"\s*\|\s*Feed the Future\s*$", "", soup.title.get_text(" ", strip=True))
        date = ""
        t = main.find("time", class_=re.compile(r"article-heading__date|hero__date")) if main else None
        if t is not None:
            date = (t.get("datetime") or "")[:10]
            if not re.match(r"^\d{4}-\d\d-\d\d$", date):
                date = ""
        item = section in ITEM and path.count("/") == 2
        filters = collections.defaultdict(set)
        filters["type"].add(TYPE_OF.get(section, "page") if item or section == "country" else "page")
        if main is not None and item:
            for a in main.select(".article__taxonomy a[href]"):
                sp = urlsplit(urljoin(rec["url"], a["href"]))
                label = a.get_text(" ", strip=True)
                for name, val in parse_qsl(sp.query):
                    n = PARAM.get(re.sub(r"(\[\d*\]|%5b\d*%5d)$", "", name.lower()))
                    if n and n != "q" and val:
                        val = val.lower()
                        if n == "type":
                            continue                     # the page's own section already says what it is
                        filters[n].add(val)
                        if label:
                            self.labels[n].setdefault(val, label)
                m = re.match(r"^/topic/([^/]+)/?$", sp.path)
                if m:
                    filters["topic"].add(m.group(1).lower())
                    if label:
                        self.labels["topic"].setdefault(m.group(1).lower(), label)
        if date:
            filters["year"].add(date[:4])
        listing = bool(LISTING.search(path)) or rec["g"] == "page-list"
        docs = []
        if main is not None:
            for a in main.find_all("a", href=True):
                u = urljoin(rec["url"], a["href"]).split("#")[0]
                if own(u) and re.search(r"\.(pdf|docx?|xlsx?|pptx?|zip|csv)$", urlsplit(u).path, re.I):
                    dk = canon(key(u))
                    if dk in self.held and dk not in docs:
                        docs.append(dk)
        if not listing:
            for dk in docs:
                self.docs[dk].append(k)
        self.meta[k] = dict(title=title, date=date, section=section, item=item, listing=listing,
                            filters={n: sorted(v) for n, v in filters.items()}, has_main=main is not None)

    # ---------------------------------------------------------------- one saved page
    def note_html(self, k, rec):
        e = html.escape
        cap = self.caps.get(k) or {}
        m = self.meta.get(k, {})
        extra = ""
        older = rec["g"] == "page" and not cap.get("sm") and rec["ts"][:8] < SITEMAP_DAY and not m.get("listing")
        if older:
            extra += " The site&rsquo;s own list of its pages from November 2024 does not include this page."
        if cap.get("gone"):
            extra += " On %s the Wayback Machine found this address answering &ldquo;not found&rdquo;." % fmt_day(cap["gone"])
        return (
            '<div id="ftf-note" role="region" aria-label="About this copy" data-pagefind-ignore><div class="ftf-in">'
            '<a class="ftf-ia" href="https://archive.org/"><img src="%s_rebuilt/internet-archive.png" alt="Internet Archive" width="34" height="34"></a>'
            '<p class="ftf-what"><strong>%s</strong> A copy of the Feed the Future website, rebuilt from pages the Wayback Machine saved. '
            'Not an official U.S. government website. This page was saved on %s: <a href="%s">see it in the Wayback Machine</a>.%s</p>'
            '<p class="ftf-links"><a href="%sabout-this-rebuild/">About this rebuild</a><a href="%ssearch/">Search</a>'
            '<a href="%sall-pages/">All pages</a><a href="%sdocuments/">Documents</a></p>'
            "</div></div>"
        ) % (BASE, e(pages.TITLE + "."), fmt_day(rec["ts"]), e(WB.format(ts=rec["ts"], url=rec["url"]), True), extra, BASE, BASE, BASE, BASE)

    def page(self, k, rec):
        raw = read_page(os.path.join(DATA, rec["raw"]))
        soup = BeautifulSoup(raw, "html.parser")
        base, ts = rec["url"], rec["ts"]
        m = self.meta[k]
        def fix(mm):                                    # an address of the site left in a script or an unusual attribute
            if mm.group(1):
                return mm.group(0)                      # already a Wayback Machine address
            u = mm.group(2)
            esc = "\\/" in u
            r = self.rewrite(u.replace("\\/", "/"), base, ts)
            if r.startswith("/"):
                r = pages.LIVE + r
            return r.replace("/", "\\/") if esc else r
        for bt in soup.find_all("base"):
            bt.decompose()
        for s in soup.find_all("script"):
            if DROP_SCRIPTS.search((s.get("src") or "") + s.get_text()):
                s.decompose()
            elif s.string and LEFT.search(s.string):
                s.string = LEFT.sub(fix, s.string)
            elif s.get("src"):
                full = urljoin(base, s["src"].strip())
                if not own(full) and (host(full) not in SCRIPT_HOSTS or ext_key(full) not in self.held):
                    s.decompose()                       # a script from another host: kept only if it is a plain library we hold
                    self.stats["other-host scripts left out"] += 1
        for ns in soup.find_all("noscript"):
            if "googletagmanager" in str(ns):
                ns.decompose()
        for l in soup.find_all("link"):
            rel = " ".join(l.get("rel") or []).lower()
            href = l.get("href") or ""
            if rel in DROP_RELS or DROP_SCRIPTS.search(href) or (rel == "alternate" and ("wp-json" in href or "/feed" in href or "oembed" in href)):
                l.decompose()
            elif "stylesheet" in rel:
                full = urljoin(base, href.strip())
                if not own(full) and (host(full) not in STYLE_HOSTS or ext_key(full) not in self.held):
                    l.decompose()
                    self.stats["other-host style sheets left out"] += 1
            elif rel == "canonical":
                l["href"] = pages.LIVE + self.href(rec)
        for ul in soup.select("ul.social-share"):
            ul.decompose()                              # share buttons need the live site and the live networks
        for tag in list(soup.find_all(["link", "script"])):
            u = tag.get("src") if tag.name == "script" else (tag.get("href") if "stylesheet" in " ".join(tag.get("rel") or []).lower() else None)
            if u and own(urljoin(base, u.strip())):
                full = urljoin(base, u.strip())
                k2 = canon(key(full))
                r2 = self.held.get(k2) or (self.held.get(self.versions.nearest(k2, ts)) if k2 not in self.caps else None)
                if r2 is None:
                    tag.decompose()                     # no saved copy of this style sheet or script: a link to a Wayback replay page would not load either
                    self.stats["style sheets and scripts with no saved copy, left out"] += 1
        for tag in soup.find_all(True):
            what = "img" if tag.name in ("img", "source", "image") else ("frame" if tag.name in ("iframe", "frame", "embed", "object") else "link")
            for a in ATTRS:
                v = tag.get(a)
                if v and isinstance(v, str):
                    tag[a] = self.rewrite(v, base, ts, what if a != "href" or tag.name == "link" else "link")
            for a in SETS:
                if tag.get(a):
                    parts = []
                    for part in tag[a].split(","):
                        bits = part.strip().split()
                        if bits:
                            parts.append(" ".join([self.rewrite(bits[0], base, ts, "img")] + bits[1:]))
                    tag[a] = ", ".join(parts)
            if tag.get("style"):
                tag["style"] = CSSURL.sub(lambda mm: "url(%s)" % self.rewrite(mm.group(1), base, ts, "img"), tag["style"])
            for a, v in list(tag.attrs.items()):       # data-* settings, meta content and the like
                if a not in ATTRS and a not in SETS and a != "style" and isinstance(v, str) and LEFT.search(v):
                    tag[a] = LEFT.sub(fix, v)
        for st in soup.find_all("style"):
            if st.string:
                st.string = CSSURL.sub(lambda mm: "url(%s)" % self.rewrite(mm.group(1), base, ts, "img"), st.string)
        for form in soup.find_all("form"):
            action = urljoin(base, form.get("action") or base)
            sp = urlsplit(action)
            if host(action) in SITE_HOSTS:
                form["action"] = BASE + "search/"
                form["method"] = "get"
                for name, val in LIST_TYPE.get(sp.path.rstrip("/").lower(), []):
                    form.append(BeautifulSoup('<input type="hidden" name="%s" value="%s">' % (name, val), "html.parser"))
        main = soup.find("main") or soup.find(id="main")
        if main is not None and rec["g"] == "page" and not m["listing"]:
            main["data-pagefind-body"] = ""
            bits = []
            for n, vals in m["filters"].items():
                bits += ['<span data-pagefind-filter="%s:%s"></span>' % (n, html.escape(v, True)) for v in vals]
            if m["date"]:
                bits.append('<span data-pagefind-sort="date:%s" data-pagefind-meta="date:%s"></span>' % (m["date"], m["date"]))
            bits.append('<span data-pagefind-meta="saved:%s"></span>' % fmt_day(ts))
            main.append(BeautifulSoup('<div hidden>%s</div>' % "".join(bits), "html.parser"))
            self.stats["pages in the search index"] += 1
        if soup.body is None:
            self.stats["pages without a body, left as saved"] += 1
            return raw
        bars = BeautifulSoup(rebuilt_strip.html(SERVICE) + self.note_html(k, rec), "html.parser")
        first = soup.body.find(True, recursive=False)
        if first is not None and first.name == "a" and "skip" in " ".join(first.get("class") or []).lower():
            first.insert_after(bars)                    # the site's own "skip to content" link stays the first stop for the keyboard
        else:
            soup.body.insert(0, bars)
        soup.body.append(BeautifulSoup(pages.footer(self.now), "html.parser"))
        head_add = BeautifulSoup(rebuilt_strip.css_tag() + '<link rel="stylesheet" href="%s_rebuilt/rebuilt.css">' % BASE, "html.parser")
        if soup.head is not None:
            soup.head.append(head_add)
        else:
            soup.body.insert(0, head_add)
        return str(soup)

    # ---------------------------------------------------------------- everything
    def place(self, rec, data=None):
        dst = os.path.join(self.out, rec["path"])
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if data is not None:
                with open(dst, "w", encoding="utf-8") as f:
                    f.write(data)
            else:
                src = os.path.join(DATA, rec["raw"])
                try:
                    os.link(src, dst)
                except OSError:
                    shutil.copyfile(src, dst)
            return True
        except (OSError, IOError) as ex:
            self.stats["could not place (name clash)"] += 1
            print("  could not place", rec["path"], type(ex).__name__, flush=True)
            return False

    def run(self, search=True):
        shutil.rmtree(self.out, ignore_errors=True)
        os.makedirs(self.out)
        page_recs = {k: r for k, r in self.held.items() if r["g"] in ("page", "page-list")}
        print(time.strftime("%T"), "reading", len(page_recs), "pages", flush=True)
        for k, rec in page_recs.items():
            soup = BeautifulSoup(read_page(os.path.join(DATA, rec["raw"])), "html.parser")
            self.read_meta(k, rec, soup)
        print(time.strftime("%T"), "writing pages", flush=True)
        for i, (k, rec) in enumerate(page_recs.items(), 1):
            self.place(rec, self.page(k, rec))
            if i % 500 == 0:
                print(time.strftime("%T"), i, "pages", flush=True)
        print(time.strftime("%T"), "placing files", flush=True)
        for k, rec in self.held.items():
            if k in page_recs:
                continue
            if rec["g"] == "other-host" and host(rec["url"]) not in STYLE_HOSTS:
                continue                                # copied by an earlier run; not used
            if "css" in (rec.get("mime") or "") or rec["path"].endswith(".css"):
                css = open(os.path.join(DATA, rec["raw"]), encoding="utf-8", errors="replace").read()
                css = CSSURL.sub(lambda mm: mm.group(0) if mm.group(1).startswith("data:") else "url(%s)" % self.rewrite(mm.group(1), rec["url"], rec["ts"], "img"), css)
                self.place(rec, css)
            else:
                self.place(rec)
        pages.write_all(self)
        if search:
            subprocess.run([sys.executable, "-m", "pagefind", "--site", self.out, "--force-language", "en"], check=True)
        if os.path.exists(PUBLIC):
            shutil.rmtree(PUBLIC + ".old", ignore_errors=True)
            os.rename(PUBLIC, PUBLIC + ".old")
        os.rename(self.out, PUBLIC)
        shutil.rmtree(PUBLIC + ".old", ignore_errors=True)
        print(time.strftime("%T"), "built ->", PUBLIC, dict(self.stats), flush=True)


if __name__ == "__main__":
    Build().run(search="nosearch" not in sys.argv[1:])
