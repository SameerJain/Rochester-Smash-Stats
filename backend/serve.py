"""Shows the site at http://127.0.0.1:4321. Only this computer can open it.

python backend/serve.py
"""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from settings import ROOT

PORT = 4321

# the same rules as the page's own, plus the ones a page can't set for itself
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; "
        "script-src 'self' https://unpkg.com/leaflet@1.9.4/dist/leaflet.js; "
        "style-src 'self' https://unpkg.com/leaflet@1.9.4/dist/leaflet.css; "
        "img-src 'self' data: https://images.start.gg https://tile.openstreetmap.org; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    # OpenStreetMap turns away map tiles asked for without one
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Cache-Control": "no-cache",
}


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        for name, value in HEADERS.items():
            self.send_header(name, value)
        super().end_headers()


if __name__ == "__main__":
    server = ThreadingHTTPServer(
        ("127.0.0.1", PORT), partial(Handler, directory=ROOT / "site")
    )
    print(f"Open http://127.0.0.1:{PORT}")
    server.serve_forever()
