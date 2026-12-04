"""Audit the built site in public/: broken internal links, and anything a page would load from outside.

    python3 tools/audit.py

Checks every page for
  - links, images, scripts and style sheets that point inside the rebuild (/feedthefuture/...) but to a file that is not there
  - addresses that would load from the live web (anything that is not this site, the Wayback Machine, or a link a reader follows by choice)
  - pages without a title, a main landmark, a lang attribute or exactly one h1 (counted per page)
Prints counts and the first examples of each problem.
"""
import collections, os, re, sys
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")
BASE = "/feedthefuture/"
LOAD = {("link", "href"), ("script", "src"), ("img", "src"), ("source", "src"), ("source", "srcset"), ("iframe", "src"), ("img", "srcset"), ("video", "src"), ("audio", "src"), ("embed", "src"), ("object", "data")}


class P(HTMLParser):
    def __init__(s):
        super().__init__(convert_charrefs=True)
        s.refs, s.h1, s.main, s.title, s.lang, s._t = [], 0, 0, "", None, False

    def handle_starttag(s, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            s.lang = a.get("lang")
        if tag == "h1":
            s.h1 += 1
        if tag == "main" or a.get("role") == "main":
            s.main += 1
        if tag == "title":
            s._t = True
        for k, v in attrs:
            if v and ((tag, k) in LOAD or (tag == "a" and k == "href") or (tag == "form" and k == "action")):
                if k == "srcset":
                    for part in v.split(","):
                        if part.strip():
                            s.refs.append((tag, k, part.strip().split()[0]))
                else:
                    s.refs.append((tag, k, v))

    def handle_endtag(s, tag):
        if tag == "title":
            s._t = False

    def handle_data(s, d):
        if s._t:
            s.title += d


def exists(path):
    p = unquote(path)
    full = os.path.join(ROOT, p[len(BASE):])
    return os.path.isfile(full) or os.path.isfile(os.path.join(full, "index.html"))


def main():
    pages = 0
    broken, live, structure = collections.Counter(), collections.Counter(), collections.Counter()
    ex = collections.defaultdict(list)
    for d, _, files in os.walk(ROOT):
        if "pagefind" in d.split(os.sep):
            continue
        for f in files:
            if not f.endswith(".html"):
                continue
            path = os.path.join(d, f)
            rel = "/" + os.path.relpath(path, ROOT)
            pages += 1
            p = P()
            p.feed(open(path, encoding="utf-8", errors="replace").read())
            if not p.title.strip():
                structure["no title"] += 1; ex["no title"].append(rel)
            if not p.lang:
                structure["no lang"] += 1; ex["no lang"].append(rel)
            if p.main != 1:
                structure["main landmarks != 1"] += 1; ex["main landmarks != 1"].append(rel)
            if p.h1 != 1:
                structure["h1 count != 1"] += 1; ex["h1 count != 1"].append(rel + " (%d)" % p.h1)
            for tag, attr, v in p.refs:
                v = v.strip()
                if not v or v.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
                    continue
                u = urljoin("https://wayback-labs.sf.archive.org" + BASE + os.path.relpath(path, ROOT).replace("index.html", ""), v)
                sp = urlsplit(u)
                if sp.netloc == "wayback-labs.sf.archive.org":
                    if sp.path.startswith(BASE) and not exists(sp.path):
                        broken[(tag, attr)] += 1; ex["broken " + tag].append("%s -> %s" % (rel, v[:90]))
                    elif not sp.path.startswith(BASE) and sp.path not in ("/usaid-rebuilt/", "/usaid-rebuilt/search/") and not sp.path.startswith("/usaid-rebuilt/") and not re.match(r"^/[a-z0-9-]+/$", sp.path):
                        broken[(tag, attr, "outside")] += 1; ex["outside " + tag].append("%s -> %s" % (rel, v[:90]))
                elif sp.netloc in ("web.archive.org", "archive.org"):
                    pass
                elif (tag, attr) in LOAD:
                    live[(tag, sp.netloc)] += 1; ex["loads from " + sp.netloc].append(rel)
                elif "feedthefuture.gov" in sp.netloc or "amazonaws.com" in sp.netloc:
                    live[("a", sp.netloc)] += 1; ex["live link " + sp.netloc].append("%s -> %s" % (rel, v[:90]))
    print("pages:", pages)
    print("broken internal references:", dict(broken) or "none")
    print("loads from the live web:", dict(live) or "none")
    print("page structure:", dict(structure) or "all pages have a title, lang, one main and one h1")
    for k, v in ex.items():
        print("  ", k, len(v), v[:5])


if __name__ == "__main__":
    main()
