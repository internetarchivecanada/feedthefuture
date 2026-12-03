"""Print title, generator, visible text and distinct links of a saved capture.  python3 -I textof.py FILE [maxchars] [maxlinks]"""
import sys, re, gzip
from html.parser import HTMLParser
raw = open(sys.argv[1], 'rb').read()
if raw[:2] == b'\x1f\x8b':
    raw = gzip.decompress(raw)
data = raw.decode('utf-8', 'replace')
mc = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
ml = int(sys.argv[3]) if len(sys.argv) > 3 else 80
t = re.search(r'<title[^>]*>(.*?)</title>', data, re.S | re.I)
print("title:", t.group(1).strip()[:200] if t else None)
for m in re.finditer(r'<meta[^>]+name="generator"[^>]*>', data, re.I):
    print("generator:", m.group(0)[:200])
class P(HTMLParser):
    def __init__(s):
        super().__init__(); s.skip = 0; s.out = []; s.links = []
    def handle_starttag(s, t, a):
        if t in ('script', 'style', 'noscript', 'svg'): s.skip += 1
        if t == 'a':
            h = dict(a).get('href')
            if h and h not in s.links: s.links.append(h)
    def handle_endtag(s, t):
        if t in ('script', 'style', 'noscript', 'svg') and s.skip: s.skip -= 1
    def handle_data(s, d):
        if not s.skip and d.strip(): s.out.append(d.strip())
p = P(); p.feed(data)
print("bytes:", len(raw))
print("TEXT:", ' | '.join(p.out)[:mc])
print("LINKS (%d distinct):" % len(p.links))
for l in p.links[:ml]: print("  ", l[:150])
