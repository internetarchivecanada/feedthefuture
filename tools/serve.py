"""Serve public/ the way the studio does, for looking at a build on this Mac.

    python3 tools/serve.py [port]        # http://localhost:8431/feedthefuture/

Like the studio's Caddy rule: the site lives under /feedthefuture/, and an address that is not a file gets the
rebuild's own "not found" page with status 404.
"""
import http.server, os, sys
from urllib.parse import unquote, urlsplit

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public")
PREFIX = "/feedthefuture/"


class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        p = unquote(urlsplit(path).path)
        rel = p[len(PREFIX):] if p.startswith(PREFIX) else "\0"
        full = os.path.normpath(os.path.join(ROOT, rel))
        return full if full.startswith(ROOT) else os.path.join(ROOT, "\0")

    def do_GET(self):
        p = urlsplit(self.path).path
        if p in ("/", "/feedthefuture"):
            self.send_response(302); self.send_header("Location", PREFIX); self.end_headers(); return
        f = self.translate_path(self.path)
        if os.path.isdir(f) and not p.endswith("/"):
            self.send_response(301); self.send_header("Location", p + "/"); self.end_headers(); return
        if os.path.isdir(f):
            f = os.path.join(f, "index.html")
        if not os.path.isfile(f):
            body = open(os.path.join(ROOT, "404.html"), "rb").read() if os.path.exists(os.path.join(ROOT, "404.html")) else b"not found"
            self.send_response(404); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        return super().do_GET()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8431
    http.server.ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
