"""Summarise inventory.db (made by load.py) into one row per address (table url) and print the counts.

    python3 summarise.py

What counts as a good copy
  A capture that answered 200, or a repeat record (warc/revisit) whose content digest equals that of a 200 capture
  of the same address, and whose digest is not the "This site is temporarily unavailable" notice.

Dates used (all observed in the capture index and in the captures read on 2026-12-03, times in UTC)
  WP_FROM   2018-10-25  first OK capture of a WordPress file on www.feedthefuture.gov
  OUTAGE    2025-01-24 21:29  first minute in which every capture answered 404 "Requested route does not exist"
  LAST_OWN  2025-01-25 10:23:02  last capture of a page showing its own content before the notice took over
  APRIL     2025-04-07 .. 2025-04-15  the site answered again: notice on the homepage, own content on some inner pages
"""
import os, re, sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "inventory.db")
WP_FROM = "20181025000000"
OUTAGE = "20250124212900"
END = "20250126000000"        # nothing but the notice answered 200 as a page from here until April
APRIL = "20250407000000"
NOTICE = ("OZMEJMRC", "RX6J6DBM")
ROUTE404 = "62EXOP6P"         # the platform's "Requested route does not exist" text: an outage, not a deleted page
MAIN = "gov,feedthefuture)"
STAGING = "gov,feedthefuture,staging)"

EXT = re.compile(r"\.([a-z0-9]{2,5})$")


def kind(mime, key):
    path = key.split(")", 1)[1].split("?", 1)[0] if ")" in key else key
    m = EXT.search(path)
    ext = m.group(1) if m else ""
    mime = mime or ""
    if "pdf" in mime or ext == "pdf":
        return "pdf"
    if mime.startswith("image/") or ext in ("jpg", "jpeg", "png", "gif", "svg", "webp", "ico", "bmp", "tif", "tiff"):
        return "image"
    if "css" in mime or "javascript" in mime or "font" in mime or ext in ("css", "js", "woff", "woff2", "ttf", "eot", "otf", "map"):
        return "style, script or font"
    if mime.startswith("video/") or mime.startswith("audio/") or ext in ("mp4", "mp3", "mov", "wmv", "m4v", "webm", "wav", "flv", "swf"):
        return "video or audio"
    if ext in ("doc", "docx", "xls", "xlsx", "ppt", "pptx", "csv", "zip", "epub", "kmz") or "officedocument" in mime or "msword" in mime or "ms-excel" in mime or "powerpoint" in mime or "zip" in mime:
        return "office file or zip"
    if "html" in mime:
        return "page"
    if "json" in mime or "xml" in mime or "rss" in mime:
        return "feed or data"
    return "other"


def section(key):
    path = key.split(")", 1)[1] if ")" in key else key
    seg = path.split("?", 1)[0].strip("/").split("/", 1)[0]
    return seg or "(home)"


def era(ts):
    if ts is None:
        return None
    if ts < "20120101":
        return "2010-2011 hand-made pages"
    if ts < "20180501":
        return "2012-2018 Drupal site"
    if ts < WP_FROM:
        return "2018 gap"
    return "2018-2025 WordPress site"


def main():
    db = sqlite3.connect(DB)
    db.execute("drop table if exists url")
    db.execute("""create table url(urlkey text primary key, host text, original text, n integer, first_ts text, last_ts text,
        first_good text, good_ts text, good_orig text, good_mime text, good_digest text, good_len integer, max_len integer,
        n_good integer, april_ts text, kind text, section text, has_query integer, era text,
        gone_before text, last_state text)""")
    cur = db.execute("select urlkey, ts, original, mime, status, digest, length from cap order by urlkey, ts")
    batch = []

    def flush(key, rows):
        ok = {r[5]: r[3] for r in rows if r[4] == "200"}                 # digest -> mime of a 200 capture
        isgood = lambda r: (r[4] == "200" or (r[3] == "warc/revisit" and r[5] in ok)) and not r[5].startswith(NOTICE)
        good = [r for r in rows if isgood(r)]
        own = [r for r in good if r[1] < END]
        apr = [r for r in good if r[1] >= APRIL]
        g = own[-1] if own else None
        gm = (ok.get(g[5]) or g[3]) if g else None
        refm = gm or (ok.get(good[-1][5]) if good else None) or rows[-1][3]
        # was the address seen answering "not found" (not the platform outage text) after its last good copy and before the outage?
        gone = None
        if g:
            for r in rows:
                if g[1] < r[1] < OUTAGE and r[4] in ("404", "410") and not r[5].startswith(ROUTE404):
                    gone = r[1]
                    break
        # how the address answered at its last capture before the outage
        before = [r for r in rows if r[1] < OUTAGE]
        ls = None
        if before:
            b = before[-1]
            ls = "ok" if isgood(b) else ("redirect" if b[4].startswith("3") else ("not found" if b[4] in ("404", "410") else "other"))
        host = key.split(")", 1)[0] + ")"
        lens = [r[6] for r in good if r[6]]
        batch.append((key, host, (g or rows[-1])[2], len(rows), rows[0][1], rows[-1][1],
                      good[0][1] if good else None, g[1] if g else None, g[2] if g else None, gm, g[5] if g else None,
                      g[6] if g else None, max(lens) if lens else None, len(good), apr[-1][1] if apr else None,
                      kind(refm, key), section(key), 1 if "?" in key else 0, era(g[1]) if g else None, gone, ls))

    last, rows = None, []
    for r in cur:
        if r[0] != last:
            if rows:
                flush(last, rows)
            last, rows = r[0], []
        rows.append(r)
    if rows:
        flush(last, rows)
    db.executemany("insert into url values(" + ",".join("?" * 21) + ")", batch)
    db.execute("create index url_host on url(host)")
    db.commit()
    print("addresses:", len(batch))


if __name__ == "__main__":
    main()
