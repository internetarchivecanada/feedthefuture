"""Summarise pdf_fetch.tsv: how many PDFs are whole, cut short or not PDFs, by group, and what else the index holds for the cut ones.
    python3 -I pdf_report.py
"""
import sqlite3, collections
db = sqlite3.connect('inventory.db')
MAIN = 'gov,feedthefuture)'; S3 = 'com,amazonaws,us-gov-west-1,s3,cg-281711fb-71ea-422c-b02c-ef79f539e9d2)'
listed = {l.split('\t')[0] for l in open('pdf_list.tsv')}
seen = {}
for l in open('pdf_fetch.tsv'):
    r = (l.rstrip('\n').split('\t') + [''] * 9)[:9]
    seen[r[0]] = r
def group(k):
    if k.startswith(S3): return '1 uploads host'
    e = db.execute('select era from url where urlkey=?', (k,)).fetchone()[0]
    return {'2018-2025 WordPress site': '2 main host, WordPress era', '2012-2018 Drupal site': '3 Drupal era', '2010-2011 hand-made pages': '4 2010-2011'}[e]
def state(r):
    key, ts, served, st, size, sha, head, eof, note = r
    if st != '200': return 'no answer (%s)' % st
    if head != '1': return 'not a PDF'
    if eof == '1': return 'whole'
    return 'cut at exactly 1 MiB' if size == '1048576' else 'no end marker'
tot = collections.Counter(k for k in map(group, listed))
c = collections.Counter(); bad = []
for k, r in seen.items():
    if k not in listed: continue
    s = state(r); c[(group(k), s)] += 1
    if s != 'whole': bad.append((group(k), s, k, r))
print('checked %d of %d listed' % (sum(c.values()), len(listed)))
for g in sorted(tot):
    print(' ', g, 'listed', tot[g], {s: n for (gg, s), n in c.items() if gg == g})
print('bytes kept:', sum(int(r[4] or 0) for r in seen.values()))
for g, s, k, r in sorted(bad):
    others = db.execute("select ts, substr(digest,1,8), length from cap where urlkey=? and status='200' and ts!=? order by length desc limit 3", (k, r[1])).fetchall()
    twin = None
    if k.startswith(S3):
        twin = db.execute("select ts, length from cap where urlkey=? and status='200' order by length desc limit 1", (MAIN + '/wp-content' + k.split(')', 1)[1],)).fetchone()
    print('  %s | %s | %s | %s bytes | %s | other OK captures of the same address (ts, digest, stored size): %s | same file at the earlier address: %s' % (g[2:], s, k.split(')', 1)[1][:90], r[4], r[8][:50], others, twin))
