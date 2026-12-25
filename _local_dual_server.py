import http.server, socketserver, pathlib

OUT_DIR = pathlib.Path(r"C:\Users\awaji\keiba-m-system\frontend\out").resolve()
DATA_DIR = pathlib.Path(r"C:\Users\awaji\keiba-m-system\frontend\public\data").resolve()
PREFIX = "/keiba-m-system"

class DualPathHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(OUT_DIR), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        super().end_headers()

    def translate_path(self, path):
        clean = path.split("?", 1)[0].split("#", 1)[0]
        if clean == PREFIX or clean.startswith(PREFIX + "/"):
            clean = clean[len(PREFIX):] or "/"
        # /data/... は常に最新の public/data を直接参照
        if clean.startswith("/data/"):
            rel = clean[len("/data/"):]
            cand = DATA_DIR / rel
            if cand.exists():
                return str(cand)
        full = pathlib.Path(super().translate_path(clean))
        if not full.exists() and not full.suffix:
            html_cand = full.with_suffix(".html")
            if html_cand.exists():
                return str(html_cand)
        return str(full)

    def log_message(self, format, *args):
        pass

socketserver.TCPServer.allow_reuse_address = True
with socketserver.TCPServer(("127.0.0.1", 3000), DualPathHandler) as httpd:
    httpd.serve_forever()
