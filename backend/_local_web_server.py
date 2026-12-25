import http.server, socketserver, urllib.request, urllib.error, os

PORT = 3000
ROOT = r"C:\Users\awaji\keiba-m-system\.local_preview"

class ProxyHTTPHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def do_GET(self):
        if self.path.startswith("/api/") or self.path == "/health":
            self._proxy()
        else:
            # Next.js 静的エクスポートの .html フォールバック対応
            clean_path = self.path.split("?")[0]
            local_file = os.path.join(ROOT, clean_path.lstrip("/").replace("/", os.sep))
            if not os.path.exists(local_file) and os.path.exists(local_file + ".html"):
                self.path = clean_path + ".html"
            super().do_GET()

    def do_POST(self):
        if self.path.startswith("/api/"):
            self._proxy()
        else:
            self.send_error(404)

    def _proxy(self):
        url = f"http://127.0.0.1:8000{self.path}"
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length > 0 else None
        req = urllib.request.Request(url, data=body, method=self.command)
        if self.headers.get("Content-Type"):
            req.add_header("Content-Type", self.headers["Content-Type"])
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = resp.read()
                self.send_response(resp.status)
                self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                self.end_headers()
                self.wfile.write(data)
        except Exception as e:
            self.send_response(502)
            self.end_headers()
            self.wfile.write(str(e).encode("utf-8"))

with socketserver.ThreadingTCPServer(("", PORT), ProxyHTTPHandler) as httpd:
    print(f"Serving local UI + /api proxy on http://localhost:{PORT}")
    httpd.serve_forever()
