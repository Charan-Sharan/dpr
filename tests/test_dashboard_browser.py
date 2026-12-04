"""Exercise the built workspace against the real HTTP handler and an isolated database."""
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

import core
import server


BROWSER = os.getenv("DPR_TEST_CHROMIUM") or shutil.which("chromium")


@unittest.skipUnless(BROWSER, "Chromium is not installed")
class DashboardBrowserTests(unittest.TestCase):
    def test_select_passage_in_parallel_and_explore_the_saved_graph(self):
        from test_inquiry import InquiryTests

        browser_env = dict(os.environ)
        fixture = InquiryTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        manuscript = "# Pilot\n\n## Results\n\nThe method reliably improves outcomes.\n\n## Notes\n\nUnrelated draft content."
        core.save_markdown(manuscript, core.paper()["id"])

        class Handler(server.Handler):
            def do_GET(self):
                if self.path == "/__dashboard":
                    return self.send(Path(__file__).with_name("dashboard_browser.html").read_bytes(),
                                     content_type="text/html")
                return super().do_GET()

            def log_message(self, *_):
                pass

        with tempfile.TemporaryDirectory() as directory, server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as httpd:
            worker = threading.Thread(target=httpd.serve_forever)
            worker.start()
            try:
                result = subprocess.run([BROWSER, "--headless", "--no-sandbox", "--disable-gpu",
                                         "--disable-background-networking", "--no-proxy-server", "--no-first-run",
                                         "--user-data-dir=" + directory, "--dump-dom", "--virtual-time-budget=40000",
                                         f"http://127.0.0.1:{httpd.server_port}/__dashboard"],
                                        capture_output=True, encoding="utf-8", errors="replace", timeout=65,
                                        env={key: value for key, value in browser_env.items() if "API_KEY" not in key})
                marker = re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)
                self.assertEqual(result.returncode, 0, result.stderr[-2000:])
                outcome = marker.group(1) if marker else result.stdout[:1500]
                self.assertTrue(outcome.startswith("PASS:"), outcome + "\n" + result.stderr[-1000:])
            finally:
                httpd.shutdown()
                worker.join()
