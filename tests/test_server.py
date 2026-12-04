"""Server request and response regression tests."""
import subprocess
import unittest
from unittest.mock import Mock, patch

import server


class PdfUploadTests(unittest.TestCase):
    def setUp(self):
        self.handler = object.__new__(server.Handler)
        self.handler.path = "/api/evidence/pdf"
        self.handler.body = Mock(return_value={"title": "Study", "base64": "JVBERg=="})
        self.handler.send = Mock()

    def test_missing_extractor_reports_how_to_enable_upload(self):
        with patch.object(server.subprocess, "run", side_effect=FileNotFoundError), patch.object(server.core, "put") as put:
            self.handler.post_response()
        self.handler.send.assert_called_once_with({
            "error": "PDF uploads require Poppler's pdftotext. Add it to PATH or set DPR_PDFTOTEXT in .env.",
        }, 400)
        put.assert_not_called()

    def test_missing_extracted_text_reports_extraction_failure(self):
        result = subprocess.CompletedProcess([], 0, stdout=None)
        with patch.object(server.subprocess, "run", return_value=result), patch.object(server.core, "put") as put:
            self.handler.post_response()
        self.handler.send.assert_called_once_with({"error": "PDF text extraction failed; paste its text instead"}, 400)
        put.assert_not_called()

    def test_pdf_extraction_uses_utf8_and_saves_text(self):
        result = subprocess.CompletedProcess([], 0, stdout="Results: café, μg\n")
        executable = r"C:\Program Files\Poppler\pdftotext.exe"
        with patch.dict(server.os.environ, {"DPR_PDFTOTEXT": executable}), \
                patch.object(server.subprocess, "run", return_value=result) as run, patch.object(server.core, "put") as put:
            self.handler.post_response()
        self.assertEqual(run.call_args.args[0][:3], [executable, "-enc", "UTF-8"])
        self.assertEqual(run.call_args.kwargs["encoding"], "utf-8")
        source, status = self.handler.send.call_args.args
        self.assertEqual(status, 201)
        self.assertEqual(source["text"], result.stdout)
        put.assert_called_once_with("evidence", source)


class ResponseTests(unittest.TestCase):
    def test_canceled_response_is_handled_during_headers_or_body(self):
        for exception in (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            for stage in ("headers", "body"):
                with self.subTest(exception=exception, stage=stage):
                    handler = object.__new__(server.Handler)
                    handler.send_response = Mock()
                    handler.send_header = Mock()
                    handler.end_headers = Mock(side_effect=exception() if stage == "headers" else None)
                    handler.wfile = Mock()
                    if stage == "body":
                        handler.wfile.write.side_effect = exception()
                    handler.send({"project": "test"})
                    handler.send_response.assert_called_once_with(200)


if __name__ == "__main__":
    unittest.main()
