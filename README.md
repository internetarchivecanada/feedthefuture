# FeedTheFuture.gov, Rebuilt

feedthefuture.gov was the website of Feed the Future, which the site described as "the U.S. Government's global
hunger and food security initiative". It stopped serving its own pages in January 2025. This repository rebuilds the
last version of the site (the WordPress site, saved October 2018 to January 2025) as a static site, from the copies
the Wayback Machine saved: about 2,250 pages, the files they use, and the PDFs of the site's earlier versions.

Live: https://wayback-labs.sf.archive.org/feedthefuture/ (studio service `feedthefuture`, static).
It is one of the sites of USAID, Rebuilt (https://wayback-labs.sf.archive.org/usaid-rebuilt/).

## What the Wayback Machine shows about the site (times in UTC)

Read from the capture index (CDX), pulled in full on 2026-12-03, and from captures read that day.

| When | What |
|---|---|
| 2010-05-23 | first capture of feedthefuture.gov (hand-made pages until late 2011; a Drupal site 2012-01 to 2018-04) |
| 2018-10-25 | first capture of a WordPress file: the version rebuilt here |
| 2025-01-24 21:19:21 | last capture of the full home page |
| 2025-01-24 21:29:41 | first capture answering `404 Not Found: Requested route ('www.feedthefuture.gov') does not exist.` |
| 2025-01-25 08:03:21 | the home page shows "This site is temporarily unavailable."; six inner pages still showed their own content until 10:23:02 |
| 2025-01-31 20:58:46 | the home page answers "not found" from here on |
| 2025-04-07 to 2025-04-15 | the site answered again (notice on the home page; 40 inner pages with their own content on April 14) |
| 2025-09-03 | last capture of the main site (not found) |
| 2025-09-05 / 2025-09-30 | uploads host: last OK capture / first "not found" |
| 2026-12-03 | the name does not resolve (our check, two public resolvers) |

Uploads (images, PDFs) were served from `www.feedthefuture.gov/wp-content/uploads/` until 2019 and then from
`cg-281711fb-71ea-422c-b02c-ef79f539e9d2.s3.us-gov-west-1.amazonaws.com/uploads/`. The rebuild puts both under
`wp-content/uploads/`.

## How it was built

Written by Claude (Anthropic's AI model, in Claude Code) at the direction of Mark Graham, Internet Archive,
December 2026. Python 3.12; requests, BeautifulSoup, surt, Pagefind.

1. **Inventory** (`inventory/`): `cdx_pull.py` saves the whole capture index for feedthefuture.gov (239 index pages)
   and for the uploads host (9); `load.py` and `summarise.py` load it into SQLite with one row per address;
   `pdf_fetch.py` downloads every PDF and tests it for being cut short. Run the index and replay requests from the
   studio: from a laptop the index answered "temporarily offline" again and again.
2. **Worklist** (`python -m ftf.worklist`): writes `src/captures.jsonl.gz` (every address with a good copy, the
   captures to try, best first) and `src/seeds.tsv` (where to start). A good copy answered 200 and is not the
   "temporarily unavailable" notice; pages must be from before 2025-01-26. `src/sitemap_listed.tsv` is the list of
   pages in the site's own sitemaps as captured 2024-11-03 to 2024-11-07.
3. **Copy** (`python -m ftf.copy run`): fetches each address as archived (`id_`), checks it for its type (a page must
   be a real page; a PDF must start and end like one and not be exactly 1 MiB), tries the next capture if the check
   fails, and follows pages and style sheets to the files they use. Results: `data/manifest.jsonl`, `data/raw/`,
   `data/missing.jsonl`. Safe to stop and start again.
4. **Build** (`python -m ftf.build`): writes `public/`. Links point inside the rebuild, or at the Wayback Machine for
   anything not held. Every saved page gets the shared "USAID, Rebuilt" bar, a band saying when it was saved, and the
   Labs footer. Tracking scripts, share buttons and scripts from other hosts (maps, widgets) are removed; plain
   libraries and fonts from a short list of hosts are copied in. `ftf/pages.py` makes the pages the rebuild adds:
   About, search, all pages, documents, what is not saved, 404 and `sitemap.xml`.

`ftf/rebuilt_strip.py` is a copy of `shared/rebuilt_strip.py` from the usaid-rebuilt repository. Never edit it here.

## Running it on your own Mac

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m ftf.copy run        # several GB from the Wayback Machine; much faster from the studio
.venv/bin/python -m ftf.build
python3 tools/serve.py                  # http://localhost:8431/feedthefuture/
```

## On the studio

The studio dir `/opt/services/feedthefuture` is a checkout of this repository; deploy with `deploy-tile` (see
DEPLOY.md in the waybacklabs repository). `data/` and `public/` are not in git: they are made on the studio.

```sh
tools/studio.sh copy      # python -m ftf.copy run, in the service dir
tools/studio.sh build     # python -m ftf.build: rewrites public/
```

A deploy changes the code only. Run `tools/studio.sh build` after a deploy that changes how pages are built.

## For the USAID, Rebuilt hub

- studio service name: `feedthefuture`
- short menu name: `FeedTheFuture.gov`
- group: The websites
- search: a Pagefind index at `/feedthefuture/pagefind/pagefind.js` covering the text of its pages; its own search
  page is `search/?q={q}`
