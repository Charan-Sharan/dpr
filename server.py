"""Local single-researcher web API for the DPR workspace."""
import json
import mimetypes
import os
import subprocess
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

import core
import evidence
import scholarship

ROOT = Path(__file__).parent


class Handler(BaseHTTPRequestHandler):
    def send(self, value, status=200, content_type="application/json"):
        data = json.dumps(value).encode() if content_type == "application/json" else value
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type + ("; charset=utf-8" if content_type.startswith("text/") else ""))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # React cancels polling when switching projects or leaving the page.
            # The disconnected client cannot receive another error response.
            return

    def body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length > 8_000_000:
            raise ValueError("Upload exceeds 8 MB")
        return json.loads(self.rfile.read(length))

    def do_GET(self):
        try:
            if urlparse(self.path).path == "/api/projects":
                core.ensure_projects()
                return self.send(core.all_items("project"))
            project_id = parse_qs(urlparse(self.path).query).get("project", ["default"])[0]
            with core.project_scope(project_id):
                self.get_response()
        except ValueError as exc:
            return self.send({"error": str(exc)}, 400)

    def get_response(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/projects":
                return self.send(core.all_items("project"))
            if path == "/api/state":
                # A commit between these reads would mix the old paper with the new history.
                with core.LOCK:
                    paper = core.paper()
                    versions = core.all_items("version")
                try:
                    settings = scholarship.workspace_settings()
                except ValueError as exc:
                    settings = {"error": str(exc)}
                return self.send({"project": dict(core.get("project", core.PROJECT.get()), dpr_enabled=True), "projects": core.all_items("project"),
                                  "scholarship": scholarship.snapshot(),
                                  "providers": core.providers.status(),
                                  "workspace_settings": settings,
                                  "paper": paper, "sources": [{k: v for k, v in e.items() if k != "text"} for e in core.all_items("evidence")],
                                  "jobs": [scholarship.compact_inquiry(core.present_job(job)) for job in core.all_items("job")], "events": core.all_items("event"),
                                  "versions": [{k: v[k] for k in ("id", "number", "prompt", "at")} for v in versions]})
            if path == "/api/sessions":
                return self.send(scholarship.snapshot())
            if path == "/api/audit":
                return self.send(scholarship.audit_export())
            if path.startswith("/api/sessions/"):
                parts = path.split("/")
                session = scholarship.present_session(scholarship.get(parts[3]))
                if len(parts) == 5 and parts[4] == "events":
                    after = int(parse_qs(urlparse(self.path).query).get("after", ["0"])[0])
                    return self.send([e for e in session["activity"] if e["seq"] > after])
                if len(parts) == 5 and parts[4] == "reasoning":
                    return self.send({"reasoning": session.get("reasoning"), "turns": session["turns"]})
                return self.send(scholarship.compact_inquiry(session))
            if path == "/api/latex":
                return self.send(core.latex(core.paper()).encode(), content_type="text/plain")
            if path == "/api/markdown":
                return self.send(core.markdown(core.paper()).encode(), content_type="text/markdown")
            if path.startswith("/api/source/"):
                source = core.get("evidence", path.split("/")[-1])
                return self.send(source or {"error": "Not found"}, 200 if source else 404)
            if path.startswith("/api/version/"):
                version = core.get("version", path.split("/")[-1])
                return self.send(version or {"error": "Not found"}, 200 if version else 404)
            path = "/index.html" if path == "/" else path
            file = (ROOT / "static" / path.lstrip("/")).resolve()
            if not file.is_relative_to((ROOT / "static").resolve()) or not file.is_file():
                return self.send({"error": "Not found"}, 404)
            return self.send(file.read_bytes(), content_type=mimetypes.guess_type(file)[0] or "application/octet-stream")
        except Exception as exc:
            return self.send({"error": str(exc)}, 400)

    def do_POST(self):
        try:
            project_id = parse_qs(urlparse(self.path).query).get("project", ["default"])[0]
            with core.project_scope(project_id):
                self.post_response()
        except ValueError as exc:
            return self.send({"error": str(exc)}, 400)

    def post_response(self):
        try:
            data = self.body()
            path = urlparse(self.path).path
            if path == "/api/projects":
                return self.send(core.create_project(data.get("name")), 201)
            if path == "/api/projects/delete":
                return self.send(core.delete_project())
            if path == "/api/scholarship":
                return self.send(scholarship.settings(data.get("enabled")))
            if path == "/api/workspace_settings":
                return self.send(scholarship.update_workspace_settings(data))
            if path == "/api/memory":
                return self.send(scholarship.update_memory(data.get("id"), data.get("action"), data.get("text", "")))
            if path.startswith("/api/sessions/"):
                parts = path.split("/")
                session_id = parts[3]
                if len(parts) != 5:
                    raise ValueError("Specify a session action")
                action = parts[4]
                if action == "delete":
                    return self.send(scholarship.delete_session(session_id))
                if action == "decide":
                    job = scholarship.decide(session_id, data.get("task_id"), data.get("choice"), data.get("rationale", ""), data.get("fingerprint"))
                else:
                    job = scholarship.control(session_id, action, data.get("text", ""), data.get("panel"), data.get("reply_to"),
                                              data.get("recipient_agent_id"), data.get("message_type"))
                if job["status"] == "queued":
                    scholarship.launch(job["id"])
                return self.send(job)
            if path in ("/api/sessions", "/api/run"):
                interface = data.get("interface")
                if interface not in (None, "chat", "paper"):
                    raise ValueError("Choose the chat or paper interface")
                mode = "discuss" if interface == "chat" else data.get("mode", "revise" if interface == "paper" else "auto")
                if interface == "paper" and mode not in ("revise", "review"):
                    raise ValueError("Choose revise or review in paper mode")
                job = scholarship.create(data.get("prompt"), mode, data.get("selection"),
                                         data.get("source_ids"), data.get("allow_all", False),
                                         data.get("context_session_id"), distributed=True)
                scholarship.launch(job["id"])
                return self.send(job, 202)
            if path == "/api/evidence":
                title = str(data.get("title", "")).strip()[:200]
                body = str(data.get("text", ""))
                if not title or not body.strip() or len(body) > 500000:
                    raise ValueError("Provide a title and up to 500,000 characters of evidence")
                item = {"id": core.uid(), "title": title, "text": body, "at": core.time.time()}
                core.put("evidence", item)
                return self.send(item, 201)
            if path == "/api/evidence/pdf":
                import base64
                title = str(data.get("title", "")).strip()[:200]
                raw = base64.b64decode(data.get("base64", ""), validate=True)
                if not title or len(raw) > 8_000_000 or not raw.startswith(b"%PDF"):
                    raise ValueError("Provide a PDF up to 8 MB")
                with tempfile.TemporaryDirectory() as directory:
                    pdf = Path(directory) / "source.pdf"
                    pdf.write_bytes(raw)
                    try:
                        proc = subprocess.run(
                            [evidence.pdftotext_path(), "-enc", "UTF-8", "-layout", str(pdf), "-"],
                            capture_output=True, encoding="utf-8", errors="replace", timeout=20,
                        )
                    except FileNotFoundError:
                        raise ValueError("PDF uploads require Poppler's pdftotext. Add it to PATH or set DPR_PDFTOTEXT in .env.") from None
                    extracted = proc.stdout or ""
                    if proc.returncode or not extracted.strip():
                        raise ValueError("PDF text extraction failed; paste its text instead")
                    item = {"id": core.uid(), "title": title, "text": extracted[:500000], "at": core.time.time()}
                core.put("evidence", item)
                return self.send(item, 201)
            if path == "/api/decide":
                existing = core.get("job", data["job_id"])
                if existing and existing.get("schema") == scholarship.SCHEMA:
                    job = scholarship.decide(data["job_id"], data["task_id"], data["choice"], data.get("rationale", ""), data.get("fingerprint"))
                    if job["status"] == "queued":
                        scholarship.launch(job["id"])
                    return self.send(job)
                raise ValueError("Legacy proposal: request a fresh revision with unanimous agent review")
            if path == "/api/undo":
                return self.send(core.undo())
            if path == "/api/restore":
                return self.send(core.restore_version(data.get("version_id")))
            if path == "/api/markdown":
                return self.send(core.save_markdown(data.get("markdown"), data.get("base_version")))
            if path == "/api/title":
                name = str(data.get("title", "")).strip()[:200]
                if not name:
                    raise ValueError("Title required")
                with core.LOCK, core.connect() as db:
                    version = core.paper()
                    new = dict(version, id=core.uid(), number=version["number"] + 1,
                               parent=version["id"], at=core.time.time(), prompt="Changed title", title=name)
                    core.put("version", new, db)
                    core.put("meta", {"id": "current", "version": new["id"]}, db)
                    db.commit()
                return self.send(new)
            return self.send({"error": "Not found"}, 404)
        except Exception as exc:
            return self.send({"error": str(exc)}, 400)


if __name__ == "__main__":
    scholarship.migrate()
    scholarship.recover()
    core.paper()
    port = int(os.environ.get("PORT", "8765"))
    print(f"DPR workspace: http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
