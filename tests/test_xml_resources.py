"""Exercise XML retrieval with a loopback server and temporary local files."""

import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


class XmlResourceTests(unittest.TestCase):
    def test_resources(self):
        """Check one request per resource, including a DTD and linked HTML."""
        requests = []
        routes = {
            "/a/doc.xml": ("application/xml", """<!DOCTYPE r SYSTEM '../id.dtd'>
                <r xmlns:xlink='http://www.w3.org/1999/xlink'>
                <i key='one'/><a xlink:type='simple' xlink:href='page'/></r>"""),
            "/id.dtd": ("application/xml-dtd", "<!ATTLIST i key ID #REQUIRED>"),
            "/a/page": ("text/html; charset=utf-8", "<p>Café"),
            "/big": ("text/xml", "<large/>"),
        }

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                if self.path == "/redirect":
                    self.send_response(302)
                    self.send_header("Location", "/forbidden")
                elif self.path in routes:
                    self.send_response(200)
                    self.send_header("Content-Type", routes[self.path][0])
                else:
                    self.send_response(404)
                self.end_headers()
                if self.path in routes:
                    self.wfile.write(routes[self.path][1].encode())

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server, tempfile.TemporaryDirectory() as tmp:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                for size in (0, 1023, 1024, 1025):
                    Path(tmp, str(size)).write_bytes(b"a" * size)
                Path(tmp, "local.html").write_bytes(b"\xef\xbb\xbf<p>local")
                result = subprocess.run(
                    [sys.executable, "-m", "ocotillo", str(Path(__file__).with_name("xml_resources.scm")),
                     f"http://127.0.0.1:{server.server_port}", tmp],
                    capture_output=True, text=True, timeout=40,
                )
            finally:
                server.shutdown()
                worker.join()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(requests, ["/a/doc.xml", "/id.dtd", "/a/page", "/missing", "/redirect", "/big"])
