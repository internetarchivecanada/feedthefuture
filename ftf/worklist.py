"""From the capture index (inventory/inventory.db) write the two lists the copy job works from.

    python3 -m ftf.worklist

src/captures.jsonl.gz   one line per address that has a good copy: its key, the good captures to try (best first),
                        whether the site's own November 2024 sitemaps listed it, and whether it was later seen
                        answering "not found"
src/seeds.tsv           the addresses to start from, with the group each belongs to

Good copy: answered 200 (or a repeat record of a 200 answer with the same content), and is not the "This site is
temporarily unavailable" notice. Pages must have been captured before END; files may be newer, but a capture from
before END is preferred. Dates are explained in inventory/summarise.py and in the README.
"""
import gzip, json, os, re, sqlite3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.path.join(ROOT, "inventory", "inventory.db")
SRC = os.path.join(ROOT, "src")
MAIN = "gov,feedthefuture)"
UP = "com,amazonaws,us-gov-west-1,s3,cg-281711fb-71ea-422c-b02c-ef79f539e9d2)"
WP_FROM = "20181025000000"
END = "20250126000000"
NOTICE = ("OZMEJMRC", "RX6J6DBM")
ROUTE404 = "62EXOP6P"
OUTAGE = "20250124212900"
PG_ONLY = re.compile(r"^pg=\d+$")
# never pages of the site itself: WordPress's embed variants, its programming interface, feeds, the admin area
SKIP_PAGE = re.compile(r"/embed$|^/wp-|^/xmlrpc|/feed$|^/search$|^/not_found$|%0a|%20sent|\s")
FEED = re.compile(r"json|^(application|text)/xml|rss\+xml|atom\+xml")      # not image/svg+xml, not Office files
JUNK = re.compile(r"['\"<>{}|\\^`]|%27|%22|%3c|%3e|/\.well-known/")


def is_pdf(key, mime):
    return "pdf" in (mime or "") or key.split("?", 1)[0].endswith(".pdf")


def main():
    db = sqlite3.connect(DB)
    listed = {}
    sm = os.path.join(SRC, "sitemap_listed.tsv")
    for line in open(sm):
        k, name = line.rstrip("\n").split("\t")
        listed[k] = name
    out = gzip.open(os.path.join(SRC, "captures.jsonl.gz"), "wt", encoding="utf-8")
    seeds = open(os.path.join(SRC, "seeds.tsv"), "w", encoding="utf-8")
    counts = {}

    def flush(key, rows):
        host, path = key.split(")", 1)
        host += ")"
        q = path.split("?", 1)[1] if "?" in path else ""
        if JUNK.search(path):
            return
        ok = {r[4]: r[2] for r in rows if r[3] == "200"}      # digest -> mime of a 200 capture
        good = [(r[0], r[1], ok.get(r[4]) or r[2], r[5] or 0) for r in rows
                if (r[3] == "200" or (r[2] == "warc/revisit" and r[4] in ok)) and not r[4].startswith(NOTICE)]
        if not good:
            return
        mime = good[-1][2]
        page = "html" in mime
        pdf = is_pdf(key, mime)
        if host == MAIN:
            wp = [g for g in good if g[0] >= WP_FROM]
            if page:
                wp = [g for g in wp if g[0] < END]
                if not wp or SKIP_PAGE.search(path.split("?", 1)[0]) or (q and not PG_ONLY.match(q)):
                    return
                good = wp
                group = "page" if not q else "page-list"
            elif pdf and not wp:
                if path.startswith("/printpdf"):
                    return                     # Drupal's automatic PDF renderings of pages, not documents
                group = "earlier-doc"
            elif not wp:
                return                          # style sheets, scripts and images of the earlier versions
            elif path.startswith(("/wp-json", "/xmlrpc", "/wp-admin")) or FEED.search(mime):
                return                          # WordPress's programming interface, feeds and sitemaps
            else:
                good = wp
                group = "upload-old" if path.startswith("/wp-content/uploads/") else "asset"
        else:
            if "html" in mime or FEED.search(mime):
                return                          # the storage service's own listings and error answers
            group = "upload"
        before = sorted([g for g in good if g[0] < END], reverse=True)
        after = sorted([g for g in good if g[0] >= END])
        cands = (before + after)[:8]
        rec = {"k": key, "g": group, "c": [[t, o, m, n] for t, o, m, n in cands]}
        if host == MAIN and page:
            if key in listed:
                rec["sm"] = 1
            newest = good[-1][0]
            for r in rows:
                if newest < r[0] < OUTAGE and r[3] in ("404", "410") and not r[4].startswith(ROUTE404):
                    rec["gone"] = r[0]
                    break
        out.write(json.dumps(rec, ensure_ascii=False) + "\n")
        counts[group] = counts.get(group, 0) + 1
        if group in ("page", "page-list", "upload", "earlier-doc"):
            seeds.write(key + "\t" + group + "\n")
        elif group == "upload-old":
            # the same upload at its pre-2019 address: a seed only when the uploads host has no good copy of it
            twin = UP + path[len("/wp-content"):]
            t = db.execute("select 1 from cap where urlkey=? and status='200' limit 1", (twin,)).fetchone()
            if not t:
                seeds.write(key + "\tupload-old\n")
                counts["upload-old seeds"] = counts.get("upload-old seeds", 0) + 1

    for host in (MAIN, UP):
        cur = db.execute("select urlkey, ts, original, mime, status, digest, length from cap where urlkey >= ? and urlkey < ? order by urlkey, ts",
                         (host, host + "￿"))
        last, rows = None, []
        for r in cur:
            if r[0] != last:
                if rows:
                    flush(last, rows)
                last, rows = r[0], []
            rows.append(r[1:])
        if rows:
            flush(last, rows)
    out.close()
    seeds.close()
    for k in sorted(counts):
        print("%-18s %6d" % (k, counts[k]))


if __name__ == "__main__":
    main()
