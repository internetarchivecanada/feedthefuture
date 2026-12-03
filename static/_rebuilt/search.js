// Search for FeedTheFuture.gov, Rebuilt. Reads the question and filters from the page address, asks the Pagefind
// index, and lists the matches. It accepts the rebuild's own filter names (type, country, year, tag, sector, rtype,
// topic, atype) and the original site's names for them (countries[], sel_country[], tag[], sectors[], and so on),
// so the site's own filter forms and tag links work here unchanged.
const BASE = "{BASE}";
const NAMES = {
  q: "q", s: "q", type: "type", types: "type", country: "country", countries: "country", sel_country: "country",
  year: "year", sel_year: "year", tag: "tag", sector: "sector", sectors: "sector", rtype: "rtype",
  resource_type: "rtype", sel_rtype: "rtype", topic: "topic", sel_topic: "topic", atype: "atype", article_type: "atype",
};
const WORDS = { type: "Kind of page", country: "Country", year: "Year", tag: "Tag", sector: "Sector", rtype: "Kind of resource", topic: "Topic", atype: "Kind of article" };
const PAGE = 20;

const $ = (id) => document.getElementById(id);
const status = $("ftf-status"), list = $("ftf-results"), more = $("ftf-more"), active = $("ftf-active");

function readAddress() {
  const want = { q: "", filters: {} };
  for (const [rawName, rawValue] of new URLSearchParams(location.search)) {
    const name = NAMES[rawName.replace(/\[\d*\]$/, "").toLowerCase()];
    const value = rawValue.trim();
    if (!name || !value) continue;
    if (name === "q") { want.q = value; continue; }
    const v = value.toLowerCase();
    (want.filters[name] ||= []);
    if (!want.filters[name].includes(v)) want.filters[name].push(v);
  }
  return want;
}

function addressFor(want, drop) {
  const p = new URLSearchParams();
  if (want.q) p.set("q", want.q);
  for (const [name, values] of Object.entries(want.filters))
    for (const v of values) if (!(drop && drop[0] === name && drop[1] === v)) p.append(name, v);
  const s = p.toString();
  return BASE + "search/" + (s ? "?" + s : "");
}

function sitePath(url) {            // only addresses inside this rebuild become links
  try {
    const u = new URL(url, location.origin);
    return u.origin === location.origin && u.pathname.startsWith(BASE) ? u.pathname + u.hash : null;
  } catch { return null; }
}

function excerptNodes(text) {       // the index marks matched words with <mark>; everything else is plain text
  const doc = new DOMParser().parseFromString("<body>" + text, "text/html");
  const out = document.createDocumentFragment();
  for (const node of doc.body.childNodes) {
    if (node.nodeType === 1 && node.tagName === "MARK") {
      const m = document.createElement("mark");
      m.textContent = node.textContent;
      out.append(m);
    } else out.append(document.createTextNode(node.textContent));
  }
  return out;
}

function niceDate(iso) {
  const m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(iso || "");
  if (!m) return "";
  return new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric", timeZone: "UTC" });
}

async function main() {
  const want = readAddress();
  $("q").value = want.q;
  let labels = {};
  try { labels = await (await fetch(BASE + "_rebuilt/labels.json")).json(); } catch { /* names fall back to the raw values */ }
  const label = (name, v) => (labels[name] && labels[name][v]) || v;

  let pagefind;
  try {
    pagefind = await import(BASE + "pagefind/pagefind.js");
    await pagefind.options({ excerptLength: 32 });
  } catch {
    status.textContent = "The search index could not be loaded. Every page is listed under All pages.";
    return;
  }

  // fill the three menus from what the index holds
  const available = await pagefind.filters();
  const fill = (id, name, sorter) => {
    const sel = $(id), have = Object.keys(available[name] || {});
    have.sort(sorter || ((a, b) => label(name, a).localeCompare(label(name, b))));
    for (const v of have) {
      const o = document.createElement("option");
      o.value = v; o.textContent = label(name, v);
      sel.append(o);
    }
    const chosen = (want.filters[name] || [])[0];
    if (chosen && have.includes(chosen)) sel.value = chosen;
  };
  const kinds = ["article", "resource", "press", "country", "photo", "video", "page"];
  fill("f-type", "type", (a, b) => kinds.indexOf(a) - kinds.indexOf(b));
  fill("f-country", "country");
  fill("f-year", "year", (a, b) => b.localeCompare(a));

  // filters in force, each with a link that removes it
  active.textContent = "";
  for (const [name, values] of Object.entries(want.filters)) {
    for (const v of values) {
      const a = document.createElement("a");
      a.href = addressFor(want, [name, v]);
      a.textContent = "Remove filter: " + WORDS[name] + " is " + label(name, v);
      active.append(a);
    }
  }

  const hasFilters = Object.keys(want.filters).length > 0;
  if (!want.q && !hasFilters) {
    status.textContent = "Type a word or a phrase, or choose a kind of page, a country or a year.";
    return;
  }
  status.textContent = "Searching…";
  const filters = {};
  for (const [name, values] of Object.entries(want.filters)) filters[name] = values.length > 1 ? { any: values } : values[0];
  const options = { filters };
  if (!want.q) options.sort = { date: "desc" };
  const found = await pagefind.search(want.q || null, options);
  const total = found.results.length;
  const about = want.q ? " for “" + want.q + "”" : "";
  status.textContent = total === 0 ? "No pages found" + about + "." : (total === 1 ? "1 page found" : total.toLocaleString("en-US") + " pages found") + about + ".";
  let shown = 0;
  async function showMore(event) {
    const batch = await Promise.all(found.results.slice(shown, shown + PAGE).map((r) => r.data()));
    let firstNew = null;
    for (const d of batch) {
      const path = sitePath(d.url);
      if (!path) continue;
      const li = document.createElement("li");
      const h = document.createElement("h2");
      const a = document.createElement("a");
      a.href = path;
      a.textContent = (d.meta && d.meta.title) || path;
      h.append(a);
      const meta = document.createElement("p");
      meta.className = "ftf-meta";
      const kind = d.filters && d.filters.type ? label("type", d.filters.type[0]) : "";
      const bits = [kind, niceDate(d.meta && d.meta.date), d.meta && d.meta.saved ? "saved " + d.meta.saved : ""].filter(Boolean);
      meta.textContent = bits.join(" · ");
      const ex = document.createElement("p");
      ex.append(excerptNodes(d.excerpt || ""));
      li.append(h, meta, ex);
      list.append(li);
      firstNew ||= a;
    }
    shown += batch.length;
    // after "Show more results" the keyboard goes to the first new result, so it is never left on a button that has gone
    if (event && firstNew) firstNew.focus();
    more.hidden = shown >= total;
  }
  more.addEventListener("click", showMore);
  await showMore();
}

main();
