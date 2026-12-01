"""Exercise the real review transport, checkpoints and Paper save with simulated HTTP responses."""

from contextlib import ExitStack
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import adaptive
import core
import providers
import scholarship as sessions
import server


class ReviewRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        directory = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.stack.enter_context(patch.object(core, "DB", Path(directory) / "test.sqlite3"))
        self.stack.enter_context(
            patch.dict(
                os.environ,
                {
                    "OPEN_ROUTER_API_KEY": "test-only",
                    "DPR_EXECUTION_POLICY": "adaptive",
                    "DPR_OPENROUTER_MODEL": "openrouter/free",
                    "DPR_ROUTE_ATTEMPTS": "2",
                },
                clear=True,
            )
        )
        self.stack.enter_context(patch.object(sessions.time, "sleep"))
        core.ensure_projects()
        self.paper = core.save_markdown(
            "# Pilot\n\n## Introduction\n\nWe describe enrollment.", core.paper()["id"]
        )
        core.put(
            "evidence", dict(id="pilot-log", title="Enrollment log", text="Twelve participants enrolled.")
        )

    def continue_pending(self, session_id):
        handler = object.__new__(server.Handler)
        handler.path = f"/api/sessions/{session_id}/continue_pending?project=default"
        handler.rfile = io.BytesIO(b"{}")
        handler.headers = {"Content-Length": "2"}
        handler.send = Mock()
        handler.do_POST()
        body, *status = handler.send.call_args.args
        return status[0] if status else 200, body

    def response(self, data, finish="stop"):
        choice = {"finish_reason": finish, "message": {"content": json.dumps(data)}}
        return io.BytesIO(json.dumps({"choices": [choice]}).encode())

    def report(self, ref):
        return {
            "summary": "One wording suggestion.",
            "findings": [
                dict(
                    category="editorial_suggestion",
                    severity="minor",
                    location="First sentence",
                    description="Clarify the cohort label.",
                    remedy="Consider naming the cohort.",
                    evidenceReferences=[ref],
                )
            ],
        }

    def test_length_then_bad_citation_then_valid_resume_commits_only_remaining_edit(self):
        section_id = self.paper["sections"][0]["id"]
        science_calls = []

        def respond(request, **kwargs):
            wire = json.loads(request.data)
            prompt = wire["messages"][0]["content"]
            payload = json.loads(wire["messages"][1]["content"])
            if "Break the user's instruction" in prompt:
                return self.response(
                    {
                        "tasks": [
                            dict(operation="set_title", title="Enrollment pilot", instruction="Update title"),
                            dict(
                                operation="revise_section",
                                section_id=section_id,
                                instruction="Clarify enrollment",
                                depends_on=[0],
                            ),
                        ]
                    }
                )
            if "primary writer" in prompt:
                passage = payload["sources"][0]
                return self.response(
                    dict(
                        operation="replace_section",
                        section_id=section_id,
                        text=passage["text"],
                        rationale="Report documented enrollment.",
                        objections=[],
                        claims=[
                            dict(
                                kind="observation",
                                text=passage["text"],
                                citations=[
                                    dict(
                                        source_id=passage["source_id"],
                                        passage_id=passage["id"],
                                        quote=passage["text"],
                                    )
                                ],
                            )
                        ],
                    )
                )
            if adaptive.ROLE_PROMPTS["evidence_auditor"] in prompt:
                return self.response({"summary": "Supported by the log.", "findings": []})
            self.assertIn(adaptive.ROLE_PROMPTS["scientific_reviewer"], prompt)
            science_calls.append((wire["max_tokens"], prompt, payload))
            passage = payload["sources"][0]
            if len(science_calls) == 1:
                # Even syntactically complete JSON must be discarded on finish_reason=length.
                return self.response(self.report("from-incomplete-response"), finish="length")
            if len(science_calls) == 2:
                return self.response(self.report(passage["source_id"]))
            return self.response(self.report(passage["id"]))

        self.stack.enter_context(patch.object(providers.request, "urlopen", side_effect=respond))
        validator = self.stack.enter_context(patch.object(adaptive, "findings", wraps=adaptive.findings))
        job = sessions.create(
            "Set the title to Enrollment pilot and refine the introduction for clarity.",
            "revise",
            allow_all=True,
        )
        sessions.execute(job["id"])
        paused = sessions.get(job["id"])
        title, edit = paused["tasks"]
        self.assertEqual(
            (title["status"], edit["status"], paused["status"]), ("committed", "created", "paused")
        )
        self.assertEqual(paused["phase"], "reviewing_scientific_reviewer")
        self.assertEqual(list(edit["reviews"]), ["evidence_auditor"])
        self.assertEqual(len(edit["candidate_history"]), 1)
        self.assertIn("outside the evidence context: pilot-log", paused["summary"])
        self.assertNotIn("Provider unavailable", paused["summary"])
        failures = [e for e in paused["activity"] if e["kind"] == "provider_error"]
        self.assertEqual([e["failure_category"] for e in failures], ["output_limit", "invalid_response"])
        self.assertEqual([c[0] for c in science_calls], [3000, 6000])
        self.assertIn("previous generation reached its output cap", science_calls[1][1])
        self.assertEqual(
            [c.args[0] for c in validator.call_args_list if c.args[1] == "scientific_reviewer"],
            [self.report("pilot-log")],
        )
        interim = core.paper()
        self.assertEqual(interim["id"], title["version"])
        self.assertEqual(interim["number"], self.paper["number"] + 1)
        self.assertEqual(interim["sections"], self.paper["sections"])

        # Queue via the same POST as the UI, delivering the worker after the duplicate click.
        with patch.object(sessions, "launch") as worker:
            status, checkpoint = self.continue_pending(job["id"])
            self.assertEqual((status, checkpoint["status"]), (200, "queued"))
            self.assertEqual(self.continue_pending(job["id"])[0], 400)
        worker.assert_called_once_with(job["id"])
        sessions.execute(worker.call_args.args[0])
        finished = sessions.get(job["id"])
        saved_title, saved_edit = finished["tasks"]
        self.assertEqual((finished["round"], finished["calls"], finished["status"]), (2, 1, "completed"))
        self.assertEqual(saved_title["version"], title["version"])
        self.assertEqual(saved_edit["candidate_id"], edit["candidate_id"])
        self.assertEqual(saved_edit["candidate_history"], edit["candidate_history"])
        self.assertEqual(saved_edit["reviews"]["evidence_auditor"], edit["reviews"]["evidence_auditor"])
        self.assertEqual(science_calls[2][2], science_calls[0][2])
        self.assertIn("Correct the previous response", science_calls[2][1])
        passage_id = science_calls[2][2]["sources"][0]["id"]
        self.assertTrue(all(passage_id in prompt for _, prompt, _ in science_calls))
        review = saved_edit["reviews"]["scientific_reviewer"]
        self.assertEqual(review["findings"][0]["evidenceReferences"], [passage_id])
        self.assertEqual(review["candidate_id"], edit["candidate_id"])
        self.assertEqual(core.paper()["title"], "Enrollment pilot")
        self.assertEqual(core.paper()["sections"][0]["blocks"][0]["text"], "Twelve participants enrolled.")
        self.assertEqual(core.paper()["parent"], title["version"])
        self.assertEqual(core.paper()["number"], self.paper["number"] + 2)
        self.assertEqual(self.continue_pending(job["id"])[0], 400)
        sessions.execute(job["id"])
        self.assertEqual(core.paper()["id"], saved_edit["version"])

    def test_review_rejects_trimmed_passage_on_every_attempt(self):
        job = sessions.create("Check the evidence", "discuss")
        job["status"] = "running"
        core.put("job", job)
        sources = [dict(id=i, source_id="pilot-log", text="s" * 1800) for i in ("supplied:0", "trimmed:0")]
        context = dict(proposal={"text": "x" * 21000}, sources=sources, candidate_id="fixed")
        task = {"candidate_id": "fixed"}
        sent = []

        def respond(request, **kwargs):
            wire = json.loads(request.data)
            system, body = [msg["content"] for msg in wire["messages"]]
            sent.append((system, json.loads(body)))
            return self.response(self.report("trimmed:0"))

        with patch.object(providers.request, "urlopen", side_effect=respond):
            with self.assertRaisesRegex(providers.ProviderError, "outside the evidence context"):
                adaptive.review(sessions, job, task, "evidence_auditor", job["panel"][1], context)
        self.assertEqual(len(sent), 2)
        for system, body in sent:
            self.assertEqual([p["id"] for p in body["sources"]], ["supplied:0"])
            self.assertIn('list of passage IDs: ["supplied:0"]', system)
        self.assertIn("Correct the previous response", sent[1][0])
        attempts = [e for e in sessions.get(job["id"])["activity"] if e["kind"] == "provider_error"]
        self.assertEqual([e["passage_ids"] for e in attempts], [["supplied:0"], ["supplied:0"]])
        self.assertTrue(all(e["candidate_id"] == "fixed" for e in attempts))
