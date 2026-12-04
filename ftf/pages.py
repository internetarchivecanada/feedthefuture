"""The pages the rebuild adds to the saved site: About, search, the complete lists, documents, what is not saved,
the "not found" page and sitemap.xml. Called by ftf/build.py.
"""
import collections, html, json, os, re, shutil, time
from urllib.parse import quote

from . import rebuilt_strip
from .common import BASE, DATA, ROOT, SERVICE, WB, canon

TITLE = "FeedTheFuture.gov, Rebuilt"
DESC = ("The website of Feed the Future, the U.S. Government’s global hunger and food security initiative, "
        "rebuilt from pages the Wayback Machine saved before it went offline in January 2025.")
LIVE = "https://wayback-labs.sf.archive.org"
FEEDBACK = "mailto:info@archive.org?subject=" + quote(TITLE, safe="")
CLAUDE = ("This site was made by Claude, an AI model made by Anthropic, working in Claude Code at the direction of "
          "Mark Graham (Internet Archive). Mark Graham decided what it should be and what it should cover; Claude did "
          "the research and wrote the code.")
# The accessibility statement goes on the page only after the checks pass; until then this stays empty.
A11Y = ""
SECTION_NAMES = [("article", "Stories and news"), ("resource", "Resources"), ("country", "Country pages"), ("press", "Press items"),
                 ("photo", "Photos"), ("video", "Videos")]
DOC_EXT = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|zip|csv)$", re.I)
e = html.escape


def n(x):
    return "{:,}".format(x)


def day(ts):
    return time.strftime("%B %-d, %Y", time.strptime(ts[:8], "%Y%m%d"))


def nice_date(iso):
    try:
        return time.strftime("%B %-d, %Y", time.strptime(iso, "%Y-%m-%d"))
    except ValueError:
        return ""


def size(b):
    if b >= 1e6:
        return "%.1f MB" % (b / 1e6)
    return "%d KB" % max(1, round(b / 1e3))


def footer(now, own=False):
    """The Labs footer. On a saved page the site's own <footer> is already the page's footer landmark, so ours is a
    labelled region there; on the rebuild's own pages it is the <footer>."""
    z = time.strftime("%z", now)
    iso = time.strftime("%Y-%m-%dT%H:%M", now) + z[:3] + ":" + z[3:]
    shown = time.strftime("%B %-d, %Y, %-I:%M %p %Z", now)
    a11y = ("<p>%s</p>" % e(A11Y)) if A11Y else ""
    return (
        '<%s id="ftf-foot" data-pagefind-ignore><div class="ftf-in">'
        "<p>A Wayback Machine Labs experiment, Internet Archive.</p>"
        "<p>Not an official Feed the Future, USAID or U.S. government website.</p>"
        '<p>Feedback? <a href="%s">Email us</a></p>'
        "<p>%s</p>%s"
        '<p>Last updated <time datetime="%s">%s</time>. <a href="%sabout-this-rebuild/">About this rebuild</a></p>'
        "</div></%s>"
    ) % ("footer" if own else 'div role="region" aria-label="About this rebuild"', e(FEEDBACK, True), e(CLAUDE), a11y, iso, shown, BASE,
         "footer" if own else "div")


def shell(b, title, body, desc=DESC, path=""):
    """One of our own pages. `title` is its <h1>; the browser title adds the rebuild's name."""
    full = TITLE if title == TITLE else "%s | %s" % (title, TITLE)
    return (
        '<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>%s</title><meta name=\"description\" content=\"%s\">"
        '<link rel="canonical" href="%s%s%s">%s<link rel="stylesheet" href="%s_rebuilt/rebuilt.css"></head>'
        '<body class="ftf-own"><a class="ftf-skip" href="#main">Skip to main content</a>%s'
        '<header class="ftf-head"><div class="ftf-in">'
        '<a class="ftf-ia" href="https://archive.org/"><img src="%s_rebuilt/internet-archive.png" alt="Internet Archive" width="40" height="40"></a>'
        '<p class="ftf-site"><a href="%sabout-this-rebuild/">%s</a></p>'
        '<nav aria-label="This rebuild"><a href="%s">Home page, as saved</a><a href="%sabout-this-rebuild/">About this rebuild</a>'
        '<a href="%ssearch/">Search</a><a href="%sall-pages/">All pages</a><a href="%sdocuments/">Documents</a></nav>'
        "</div></header>\n<main id=\"main\">\n<h1>%s</h1>\n%s\n</main>\n%s</body></html>\n"
    ) % (e(full), e(desc, True), LIVE, BASE, path, rebuilt_strip.css_tag(), BASE, rebuilt_strip.html(SERVICE), BASE, BASE, e(TITLE),
         BASE, BASE, BASE, BASE, BASE, e(title), body, footer(b.now, own=True))


def put(b, path, text):
    dst = os.path.join(b.out, path)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "w", encoding="utf-8") as f:
        f.write(text)


def link(b, rec):
    return b.href(rec)


# ---------------------------------------------------------------------- the lists
def entry(b, k, rec, m):
    d = nice_date(m["date"]) if m.get("date") else ""
    return '<li><a href="%s">%s</a>%s <span class="ftf-saved">saved %s</span></li>' % (
        e(link(b, rec), True), e(m["title"] or rec["path"]), (' <span class="ftf-date">%s</span>' % d) if d else "", day(rec["ts"]))


def by_year(b, items):
    """items: [(key, rec, meta)] -> headings per year, newest first; undated last"""
    groups = collections.defaultdict(list)
    for k, rec, m in items:
        groups[m["date"][:4] if m.get("date") else ""].append((k, rec, m))
    out, nav = [], []
    for y in sorted(groups, reverse=True):
        rows = sorted(groups[y], key=lambda x: (x[2].get("date") or "", x[2]["title"]), reverse=True)
        label = y or "No date on the page"
        hid = "y" + (y or "none")
        nav.append('<a href="#%s">%s</a>' % (hid, label))
        out.append('<h2 id="%s">%s <span class="ftf-count">%s</span></h2><ul class="ftf-list">%s</ul>' % (hid, label, n(len(rows)), "".join(entry(b, *r) for r in rows)))
    return '<p class="ftf-jump">%s</p>%s' % (" ".join(nav), "".join(out))


def lists(b):
    pages = [(k, r, b.meta[k]) for k, r in b.held.items() if r["g"] == "page" and k in b.meta]
    items = {s: [x for x in pages if x[2]["section"] == s and x[2]["item"]] for s, _ in SECTION_NAMES}
    items["country"] = [x for x in pages if x[2]["section"] == "country" and x[1]["path"].count("/") == 2]
    used = {x[0] for v in items.values() for x in v}
    other = sorted([x for x in pages if x[0] not in used and not x[2]["listing"]], key=lambda x: (x[2]["title"] or x[1]["path"]).lower())
    listing = sorted([x for x in pages if x[0] not in used and x[2]["listing"]], key=lambda x: x[1]["path"])
    counts = {s: len(v) for s, v in items.items()}

    put(b, "all-pages/stories/index.html", shell(b, "All stories and news", (
        '<p class="ftf-lede">Every story, news item, blog post and press release in this rebuild: %s pages, newest first by the date printed on the page. '
        "The site showed these a few at a time, behind filters that needed its server; this complete list was made for the rebuild from the saved pages.</p>%s"
        % (n(counts["article"]), by_year(b, items["article"]))), path="all-pages/stories/"))
    put(b, "all-pages/resources/index.html", shell(b, "All resources", (
        '<p class="ftf-lede">Every resource page in this rebuild: %s pages, newest first by the date printed on the page. Each one describes a report, '
        "fact sheet, strategy, newsletter or other document, and most link to the file itself. This list was made for the rebuild from the saved pages. "
        'The files themselves are listed under <a href="%sdocuments/">Documents</a>.</p>%s'
        % (n(counts["resource"]), BASE, by_year(b, items["resource"]))), path="all-pages/resources/"))

    def block(sid, label, rows, sort_title=True):
        if not rows:
            return ""
        rows = sorted(rows, key=lambda x: (x[2]["title"] or x[1]["path"]).lower()) if sort_title else rows
        return '<h2 id="%s">%s <span class="ftf-count">%s</span></h2><ul class="ftf-list">%s</ul>' % (sid, e(label), n(len(rows)), "".join(entry(b, *r) for r in rows))

    body = (
        '<p class="ftf-lede">Every page in this rebuild, by kind. The site itself had no single list of its pages; this one was made for the rebuild from the saved pages.</p>'
        '<ul class="ftf-big"><li><a href="stories/">All stories and news</a> <span class="ftf-count">%s</span></li>'
        '<li><a href="resources/">All resources</a> <span class="ftf-count">%s</span></li></ul>'
        % (n(counts["article"]), n(counts["resource"]))
        + block("countries", "Country pages", items["country"])
        + block("other", "Other pages", other)
        + block("press", "Press items", items["press"])
        + block("photos", "Photos", items["photo"])
        + block("videos", "Videos", items["video"])
        + block("lists", "The site’s own list pages (page 2, 3 and so on of its lists)", listing, sort_title=False)
    )
    put(b, "all-pages/index.html", shell(b, "All pages", body, path="all-pages/"))
    return counts, len(other), len(listing)


# ---------------------------------------------------------------------- documents
def documents(b):
    docs = [(k, r) for k, r in b.held.items() if DOC_EXT.search(r["path"]) and r["g"] in ("upload", "earlier-doc")]

    def rows(items):
        out = []
        for k, r in sorted(items, key=lambda x: x[1]["path"].lower()):
            name = os.path.basename(r["path"])
            from_pages = []
            for pk in b.docs.get(k, [])[:4]:
                pr, pm = b.held.get(pk), b.meta.get(pk)
                if pr and pm:
                    from_pages.append('<a href="%s">%s</a>' % (e(link(b, pr), True), e(pm["title"] or pr["path"])))
            more = len(b.docs.get(k, [])) - len(from_pages)
            note = ' <span class="ftf-warn">Incomplete: the only saved copies are cut short.</span>' if r.get("note", "").startswith("INCOMPLETE") else ""
            out.append('<tr><td><a href="%s">%s</a>%s</td><td>%s</td><td>%s</td><td>%s</td><td><a href="%s" aria-label="Saved copy of %s in the Wayback Machine">Wayback Machine</a></td></tr>' % (
                e(link(b, r), True), e(name), note, "; ".join(from_pages) + (" and %d more" % more if more > 0 else ""), size(r["bytes"]), day(r["ts"]),
                e(WB.format(ts=r["ts"], url=r["url"]), True), e(name, True)))
        return "".join(out)

    head = '<thead><tr><th scope="col">File</th><th scope="col">Linked from</th><th scope="col">Size</th><th scope="col">Saved</th><th scope="col">Source</th></tr></thead>'
    wp = [d for d in docs if d[1]["g"] == "upload"]
    old = [d for d in docs if d[1]["g"] == "earlier-doc"]
    body = (
        '<p class="ftf-lede">Every document file in this rebuild: PDFs, spreadsheets, slide decks and other files, each the copy the Wayback Machine saved. '
        '“Linked from” names the pages of the rebuilt site that link to the file.</p>'
        '<p class="ftf-jump"><a href="#site">Documents of the site as last saved (%s)</a> <a href="#earlier">Documents from earlier versions of the site, 2010 to 2018 (%s)</a></p>'
        '<h2 id="site">Documents of the site as last saved <span class="ftf-count">%s</span></h2>'
        '<div class="ftf-scroll" tabindex="0" role="region" aria-label="Documents of the site as last saved"><table class="ftf-table">%s<tbody>%s</tbody></table></div>'
        '<h2 id="earlier">Documents from earlier versions of the site, 2010 to 2018 <span class="ftf-count">%s</span></h2>'
        "<p>Before October 2018 feedthefuture.gov ran on different software and kept its documents at different addresses. Those earlier versions of the site are not rebuilt here, "
        "but every PDF the Wayback Machine saved from them is. Some are the same documents the later site carried; nothing in the later site’s pages links to these addresses.</p>"
        '<div class="ftf-scroll" tabindex="0" role="region" aria-label="Documents from earlier versions of the site"><table class="ftf-table">%s<tbody>%s</tbody></table></div>'
    ) % (n(len(wp)), n(len(old)), n(len(wp)), head, rows(wp), n(len(old)), head, rows(old))
    put(b, "documents/index.html", shell(b, "Documents", body, path="documents/"))
    return len(wp), len(old)


# ---------------------------------------------------------------------- what is not saved
def missing(b):
    rows = []
    p = os.path.join(DATA, "missing.jsonl")
    if os.path.exists(p):
        rows = [json.loads(l) for l in open(p, encoding="utf-8")]
    own_missing = [r for r in rows if not r.get("ext")]
    other = [r for r in rows if r.get("ext")]
    listed = {}
    sm = os.path.join(ROOT, "src", "sitemap_listed.tsv")
    if os.path.exists(sm):
        for line in open(sm, encoding="utf-8"):
            k, name = line.rstrip("\n").split("\t")
            listed[k] = name
    not_saved = collections.defaultdict(list)
    for k, name in listed.items():
        if k not in b.held:
            not_saved[name].append(k)
    kinds = collections.Counter()

    def kind(u):
        ext = os.path.splitext(u.split("?")[0])[1].lower()
        if ext in (".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp"):
            return "Images"
        if DOC_EXT.search(u.split("?")[0]):
            return "Documents"
        if ext in (".css", ".js", ".woff", ".woff2", ".ttf", ".eot", ".map"):
            return "Style sheets, scripts and fonts"
        return "Other addresses"
    groups = collections.defaultdict(list)
    for r in own_missing:
        groups[kind(r["url"])].append(r)
    parts = []
    for g in ("Documents", "Images", "Style sheets, scripts and fonts", "Other addresses"):
        if not groups[g]:
            continue
        lis = []
        for r in sorted(groups[g], key=lambda x: x["url"]):
            frm = b.held.get(canon(_key(r.get("frm", ""))))
            asked = (' <span class="ftf-saved">asked for by <a href="%s">%s</a></span>' % (e(link(b, frm), True), e((b.meta.get(frm["k"]) or {}).get("title") or frm["path"]))) if frm and frm["g"].startswith("page") else ""
            lis.append('<li><span class="ftf-url">%s</span>%s</li>' % (e(r["url"]), asked))
        parts.append('<h3>%s <span class="ftf-count">%s</span></h3><ul class="ftf-list">%s</ul>' % (g, n(len(lis)), "".join(lis)))
        kinds[g] = len(lis)
    inc = [r for r in b.held.values() if r.get("note", "").startswith("INCOMPLETE")]
    post = [(name, ks) for name, ks in not_saved.items() if "posts-" in name and "partner-" not in name and "social" not in name]
    post_li = "".join('<li><span class="ftf-url">https://www.feedthefuture.gov%s/</span></li>' % e(k.split(")", 1)[1]) for name, ks in sorted(post) for k in sorted(ks))
    partner = len(not_saved.get("wp-sitemap-posts-partner-1.xml", []))
    body = (
        '<p class="ftf-lede">What the saved pages point to, or the site itself listed, that the Wayback Machine has no good copy of. '
        "“No good copy” means the Wayback Machine either never saved the address or only ever got an error or a redirect from it.</p>"
        "<h2>Pages the site listed that were not saved</h2>"
        "<p>The site published lists of its own pages (sitemaps). The Wayback Machine saved those lists between November 3 and November 7, 2024. "
        "Of the articles, resources, pages and country pages they name, these have no good copy:</p><ul class=\"ftf-list\">%s</ul>"
        "<p>The same lists name %s partner entries (addresses beginning <span class=\"ftf-url\">/partner/</span>). The Wayback Machine never saved any of them. "
        "The partners themselves are named on the saved <a href=\"%spartners/\">Partners</a> page.</p>"
        "<h2>Files that saved pages use but the Wayback Machine has no good copy of</h2>%s"
        "%s"
    ) % (post_li or "<li>None.</li>", n(partner), BASE, "".join(parts) or "<p>None.</p>",
         ("<h2>Files kept although incomplete</h2><ul class=\"ftf-list\">%s</ul>" % "".join('<li><a href="%s">%s</a></li>' % (e(link(b, r), True), e(r["path"])) for r in inc)) if inc else "")
    put(b, "not-saved/index.html", shell(b, "What is not saved", body, path="not-saved/"))
    return dict(kinds=kinds, posts=sum(len(ks) for _, ks in post), partner=partner, incomplete=len(inc), other_host=len(other))


def _key(u):
    from .common import key
    return key(u) if u and u.startswith("http") else ""


# ---------------------------------------------------------------------- About
def about(b, counts, n_other, n_listing, n_docs, n_old, miss):
    held = b.held
    pgs = [r for r in held.values() if r["g"] == "page"]
    lst = [r for r in held.values() if r["g"] == "page-list"]
    files = [r for r in held.values() if not r["g"].startswith("page")]
    imgs = sum(1 for r in files if re.search(r"\.(jpe?g|png|gif|svg|webp|ico)$", r["path"], re.I))
    total = sum(r["bytes"] for r in held.values())
    ts = sorted(r["ts"] for r in pgs)
    dates = sorted(m["date"] for m in b.meta.values() if m.get("date"))
    older = sum(1 for k, r in held.items() if r["g"] == "page" and not (b.caps.get(k) or {}).get("sm") and r["ts"][:8] < "20241103" and not b.meta[k]["listing"])
    older_early = sum(1 for k, r in held.items() if r["g"] == "page" and not (b.caps.get(k) or {}).get("sm") and r["ts"][:8] < "20241103"
                      and not b.meta[k]["listing"] and "2019" <= r["ts"][:4] <= "2022")
    fixed = [r for r in held.values() if "newer captures not usable" in r.get("note", "") and r["path"].lower().endswith(".pdf")]
    fixed_li = "".join('<li><a href="%s">%s</a>: the copy used was saved %s</li>' % (e(link(b, r), True), e(os.path.basename(r["path"])), day(r["ts"])) for r in fixed)
    today = time.strftime("%B %-d, %Y", b.now)
    a11y = ("<h2 id=\"accessibility\">Accessibility</h2><p>%s</p>" % e(A11Y)) if A11Y else ""
    body = """
<p class="ftf-lede">%(title)s is a copy of feedthefuture.gov, the website of Feed the Future, which the site described as “the U.S. Government’s global hunger and food security initiative”.
The Wayback Machine saved the site’s pages while it was online. Wayback Machine Labs at the Internet Archive rebuilt the site from those saved pages, so that it can be read and searched again.
It is not an official U.S. government website.</p>
<p>It is one of the sites in <a href="/usaid-rebuilt/">USAID, Rebuilt</a>. The site’s footer linked to the U.S. Agency for International Development (USAID), and its newsletter sign-up ran on USAID’s account.</p>

<h2 id="what-happened">What the saved pages show about the site going offline</h2>
<p>Everything in this list was read from the Wayback Machine’s saved copies. Times are in Coordinated Universal Time. We do not know who changed the site or why.</p>
<ul>
<li><strong>May 23, 2010:</strong> the Wayback Machine first saved feedthefuture.gov. The version of the site rebuilt here, which ran on WordPress, was first saved on October 25, 2018.</li>
<li><strong>January 24, 2025, 21:19:</strong> the last saved copy of the full home page.</li>
<li><strong>January 24, 2025, 21:29:</strong> saved copies begin to show a “not found” error instead of the site’s pages.</li>
<li><strong>January 25, 2025, 08:03:</strong> the home page shows only “This site is temporarily unavailable.” A few inner pages still showed their own content that morning; the last was saved at 10:23.</li>
<li><strong>January 31, 2025:</strong> the home page answers “not found”, and does so at every later visit except the nine days below.</li>
<li><strong>April 7 to April 15, 2025:</strong> the site answered again, with the same “temporarily unavailable” notice on its home page.</li>
<li><strong>September 3, 2025:</strong> the Wayback Machine’s last visit to the home page: “not found”.</li>
<li><strong>December 3, 2026:</strong> when we checked, the name feedthefuture.gov did not resolve at all.</li>
</ul>

<h2 id="what-is-here">What is here</h2>
<ul>
<li><strong>%(pages)s pages</strong>, each the newest good copy the Wayback Machine saved before January 26, 2025: %(articles)s stories and news items, %(resources)s resource pages, %(countries)s country pages,
%(press)s press items, %(photos)s photo pages, %(videos)s video pages and %(other)s other pages. Another %(listing)s are the site’s own list pages (page 2, 3 and so on of its lists).</li>
<li><strong>%(files)s files</strong> those pages use: %(imgs)s images, %(docs)s documents (PDFs, spreadsheets, slide decks), and the site’s style sheets, scripts and fonts.</li>
<li><strong>%(old)s documents from earlier versions of the site</strong> (2010 to 2018), listed under <a href="%(base)sdocuments/#earlier">Documents</a>.</li>
</ul>
<p>The dark band at the top of every saved page says when that page was saved and links to that copy in the <a href="https://web.archive.org/">Wayback Machine</a>, so anyone can check it.
Saved pages are shown as they were; only their links were changed, to point inside this rebuild.</p>
<p>Three lists were made for the rebuild from the saved pages and are not part of the original site: <a href="%(base)sall-pages/">All pages</a>, with
<a href="%(base)sall-pages/stories/">all stories and news</a> and <a href="%(base)sall-pages/resources/">all resources</a>; <a href="%(base)sdocuments/">Documents</a>; and <a href="%(base)snot-saved/">What is not saved</a>.
<a href="%(base)ssearch/">Search</a> covers the text of the saved pages.</p>

<h2 id="dates">Dates covered</h2>
<p>The pages were saved between %(first_saved)s and %(last_saved)s. The dates printed on the stories, news items and resources run from %(first_date)s to %(last_date)s.
Not every page was saved in its last days online: %(y2025)s pages come from copies saved in January 2025, and the rest from earlier copies, as each page’s band says.</p>

<h2 id="topics">Topics covered</h2>
<p>Stories from the countries where Feed the Future worked, news and press releases, country pages, annual progress reports, strategies and country plans,
fact sheets, monitoring guidance, newsletters, and pages for partners.</p>

<h2 id="left-out">What is left out, and what was not saved</h2>
<ul>
<li><strong>Pages and files with no good copy.</strong> %(miss_posts)s pages that the site’s own page lists name, and %(miss_files)s files that saved pages use, have no good copy in the Wayback Machine.
They are listed under <a href="%(base)snot-saved/">What is not saved</a>. Links to them go to the Wayback Machine.</li>
<li><strong>Older pages.</strong> %(older)s of the pages here were not in the site’s own page lists of November 2024; %(older_early)s of them were last saved between 2019 and 2022. Their bands say so. We cannot tell from the saved copies whether the site had taken them down.</li>
<li><strong>Search and filters.</strong> The site’s search, and the filters on its Stories, Resources and Press pages, ran on its server. Here they lead to this rebuild’s own search.</li>
<li><strong>Look and behavior.</strong> Where the Wayback Machine has no good copy of a style sheet or script a page used, that file is left out, and the page can look or behave a little differently from the original. Where it saved the same file only under another version number, the copy nearest in time to the page is used. Scripts from other websites (maps, sign-up forms, social media widgets) are left out.</li>
<li><strong>Things that needed the live site.</strong> Share buttons and visitor-tracking scripts were removed. The newsletter sign-up and the contact form do not work.</li>
<li><strong>Videos.</strong> The site’s videos were on YouTube, not on feedthefuture.gov. Links to them go to the Wayback Machine’s copy of the YouTube address, which may not play.</li>
<li><strong>Links to other websites</strong> go to the Wayback Machine’s copy of that address from about the time the page was saved, not to the live web.</li>
<li><strong>Earlier versions of the site.</strong> The pages of the 2010–2011 site and of the 2012–2018 site are not rebuilt; only their documents are. They can be read in the <a href="https://web.archive.org/web/2017*/feedthefuture.gov">Wayback Machine</a>.</li>
<li><strong>A test copy of the site</strong> at staging.feedthefuture.gov was also saved by the Wayback Machine. It was not used.</li>
<li><strong>Copies from April 2025.</strong> Forty addresses were saved with their own content on April 14, 2025, during the nine days the site answered again. Thirty-nine have an earlier copy, and the earlier copy is the one used. The fortieth is a cut-off filter address (<span class="ftf-url">/topic/policy/?sel_topic[]=poli</span>), which is not included.</li>
</ul>
%(fixed)s

<h2 id="how">How it was built</h2>
<p>The list of saved pages came from the Wayback Machine’s index (its CDX server) on December 3, 2026: 625,265 saved copies of 234,836 addresses on feedthefuture.gov, and 46,754 of 4,218 addresses on the address where the site kept its uploaded files.
Most of those addresses are combinations of search filters and are not pages of their own.
Python programs chose the newest good copy of each page and file, fetched it from the Wayback Machine as saved, checked it (every PDF was tested for being cut short), and rewrote the links.
Search uses Pagefind. The whole rebuild is %(gb).1f GB. The numbers on this page were counted when the site was last built, on %(today)s.</p>

<h2 id="archives">Web archives</h2>
<p>Web archives are welcome to capture this site. If your crawler has trouble capturing it, contact <a href="mailto:info@archive.org">info@archive.org</a>.</p>

<h2 id="who">Who made it</h2>
<p>%(claude)s</p>
<p>The <a href="https://archive.org/">Internet Archive</a> is a nonprofit library. Its <a href="https://web.archive.org/">Wayback Machine</a> saved every page and file shown here.</p>
%(a11y)s
""" % dict(
        title=e(TITLE), base=BASE, pages=n(len(pgs) - n_listing), articles=n(counts["article"]), resources=n(counts["resource"]), countries=n(counts["country"]),
        press=n(counts["press"]), photos=n(counts["photo"]), videos=n(counts["video"]), other=n(n_other), listing=n(n_listing + len(lst)),
        files=n(len(files) - n_old), imgs=n(imgs), docs=n(n_docs), old=n(n_old),
        first_saved=day(ts[0]) if ts else "", last_saved=day(ts[-1]) if ts else "", first_date=nice_date(dates[0]) if dates else "", last_date=nice_date(dates[-1]) if dates else "",
        y2025=n(sum(1 for t in ts if t.startswith("202501"))), miss_posts=n(miss["posts"]), miss_files=n(sum(miss["kinds"].values())), older=n(older), older_early=n(older_early),
        fixed=("<h2 id=\"cut\">PDFs that had been cut short</h2><p>Some saved copies of large PDFs end at exactly 1,048,576 bytes, cut off part-way. "
               "Where the newest copy of a PDF was cut like that, an earlier, complete copy was used instead:</p><ul>%s</ul>" % fixed_li) if fixed else "",
        gb=total / 1e9, today=today, claude=e(CLAUDE), a11y=a11y)
    put(b, "about-this-rebuild/index.html", shell(b, "About this rebuild", body, path="about-this-rebuild/"))


# ---------------------------------------------------------------------- search, 404, sitemap
def search(b):
    labels = {k: v for k, v in b.labels.items()}
    labels["type"] = {"article": "Stories and news", "resource": "Resources", "press": "Press items", "country": "Country pages",
                      "photo": "Photos", "video": "Videos", "page": "Other pages"}
    put(b, "_rebuilt/labels.json", json.dumps(labels, ensure_ascii=False, sort_keys=True))
    body = (
        '<p class="ftf-lede">Search the text of every saved page of feedthefuture.gov. The site’s own search needed its server; this one was made for the rebuild.</p>'
        '<form id="ftf-search" role="search" action="./" method="get">'
        '<div class="ftf-row"><label for="q">Search for</label><input id="q" name="q" type="search" autocomplete="off"><button type="submit">Search</button></div>'
        '<div class="ftf-row ftf-filters">'
        '<label for="f-type">Kind of page</label><select id="f-type" name="type"><option value="">Any</option></select>'
        '<label for="f-country">Country</label><select id="f-country" name="country"><option value="">Any</option></select>'
        '<label for="f-year">Year</label><select id="f-year" name="year"><option value="">Any</option></select>'
        "</div></form>"
        '<p id="ftf-active"></p>'
        '<p id="ftf-status" role="status" aria-live="polite"></p>'
        '<ol id="ftf-results" class="ftf-results"></ol>'
        '<p><button id="ftf-more" type="button" hidden>Show more results</button></p>'
        '<noscript><p>Search needs JavaScript. Without it, every page is listed under <a href="%sall-pages/">All pages</a>.</p></noscript>'
        '<script type="module" src="%s_rebuilt/search.js"></script>'
    ) % (BASE, BASE)
    put(b, "search/index.html", shell(b, "Search", body, path="search/"))


def not_found(b):
    body = ('<p class="ftf-lede">This address is not part of the rebuild. Either the original site had no such page, or the Wayback Machine has no good copy of it.</p>'
            '<p>Try <a href="%ssearch/">Search</a>, the list of <a href="%sall-pages/">all pages</a>, or <a href="%snot-saved/">what is not saved</a>.</p>') % (BASE, BASE, BASE)
    put(b, "404.html", shell(b, "Page not found", body))


def sitemap(b):
    urls = [LIVE + BASE + p for p in ("about-this-rebuild/", "search/", "all-pages/", "all-pages/stories/", "all-pages/resources/", "documents/", "not-saved/")]
    for k, r in b.held.items():
        if r["g"].startswith("page"):
            urls.append(LIVE + b.href(r))
    urls = sorted(set(urls))
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    xml += ["<url><loc>%s</loc></url>" % e(u) for u in urls]
    xml.append("</urlset>")
    put(b, "sitemap.xml", "\n".join(xml) + "\n")
    return len(urls)


def write_all(b):
    src = os.path.join(ROOT, "static", "_rebuilt")
    os.makedirs(os.path.join(b.out, "_rebuilt"), exist_ok=True)
    for name in os.listdir(src):
        if name.startswith("."):
            continue
        text_like = name.endswith((".css", ".js"))
        if text_like:
            put(b, "_rebuilt/" + name, open(os.path.join(src, name), encoding="utf-8").read().replace("{BASE}", BASE))
        else:
            shutil.copyfile(os.path.join(src, name), os.path.join(b.out, "_rebuilt", name))
    counts, n_other, n_listing = lists(b)
    n_docs, n_old = documents(b)
    miss = missing(b)
    about(b, counts, n_other, n_listing, n_docs, n_old, miss)
    search(b)
    not_found(b)
    b.stats["addresses in sitemap.xml"] = sitemap(b)
    b.stats["missing files listed"] = sum(miss["kinds"].values())
