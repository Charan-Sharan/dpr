"""Consensus must fail closed and bind every vote to one exact candidate."""
import copy
import unittest
from unittest.mock import patch

import core
import providers
import scholarship as s
import server
import test_scholarship


class ConsensusTests(unittest.TestCase):
    setUp = test_scholarship.ScholarshipTests.setUp
    model = test_scholarship.ScholarshipTests.model
    run_session = test_scholarship.ScholarshipTests.run_session
    def test_dissent_blocks_manual_and_automatic_save(self):
        original = self.model
        def dissent(provider, role, system, payload, **kwargs):
            if "approve:boolean" in system and payload["perspective"] == "Skeptic":
                return {"approve": False, "objections": ["Scope is ambiguous"], "rationale": "Narrow the scope"}
            return original(provider, role, system, payload, **kwargs)
        with patch.object(providers, "complete", side_effect=dissent):
            job = s.create("Revise introduction", "revise", allow_all=True)
            s.execute(job["id"])
        job = s.get(job["id"])
        task = job["tasks"][0]
        self.assertEqual(task["status"], "disputed")
        self.assertEqual(task["consensus_round"], 3)
        self.assertEqual(len(task["consensus"]["votes"]), 3)
        self.assertEqual(len(task["attempts"]), 2)
        self.assertEqual(job["status"], "awaiting_input")
        with self.assertRaisesRegex(ValueError, "Every panel member"):
            s.decide(job["id"], task["id"], "allow")
        with self.assertRaises(ValueError):
            core.commit(task, job)
        self.assertEqual(core.paper()["id"], self.version["id"])

    def test_revised_candidate_requires_fresh_votes_from_entire_panel(self):
        original = self.model
        def revise(provider, role, system, payload, **kwargs):
            if "block_id:null|string,text,claims" in system:
                result = original(provider, role, system, payload, **kwargs)
                if payload.get("previous_feedback"):
                    result["text"] = "A narrower proposed research scope."
                return result
            if "approve:boolean" in system and payload["perspective"] == "Skeptic" and payload["proposal"]["text"] == "A proposed research scope.":
                return {"approve": False, "objections": ["Narrow the scope"], "rationale": "Too broad"}
            return original(provider, role, system, payload, **kwargs)
        with patch.object(providers, "complete", side_effect=revise):
            job = s.create("Revise introduction", "revise", allow_all=True)
            s.execute(job["id"])
        task = s.get(job["id"])["tasks"][0]
        self.assertEqual(task["status"], "committed")
        self.assertEqual(task["consensus_round"], 2)
        self.assertTrue(all(v["approve"] for v in task["consensus"]["votes"]))
        self.assertNotEqual(task["attempts"][0]["consensus"]["fingerprint"], task["consensus"]["fingerprint"])
        self.assertIn("narrower", core.markdown(core.paper()))

    def test_changed_candidate_or_panel_invalidates_approval(self):
        job = self.run_session("revise")
        for field in ("text", "panel", "missing_vote", "duplicate_vote"):
            with self.subTest(field=field):
                altered = copy.deepcopy(job)
                task = altered["tasks"][0]
                if field == "text":
                    task["proposal"]["text"] += " Unreviewed addition."
                elif field == "panel":
                    altered["panel"][0]["model"] = "another-model"
                elif field == "missing_vote":
                    task["consensus"]["votes"].pop()
                else:
                    task["consensus"]["votes"][-1] = task["consensus"]["votes"][0]
                core.put("job", altered)
                with self.assertRaises(ValueError):
                    s.decide(altered["id"], task["id"], "allow")
                self.assertEqual(core.paper()["id"], self.version["id"])

    def test_no_implicit_approval_from_missing_or_malformed_vote(self):
        original = self.model
        def invalid(provider, role, system, payload, **kwargs):
            if "approve:boolean" in system and payload["perspective"] == "Domain specialist":
                return {"approve": "true", "objections": [], "rationale": "Looks fine"}
            return original(provider, role, system, payload, **kwargs)
        with patch.object(providers, "complete", side_effect=invalid):
            job = self.run_session("revise")
        self.assertFalse(core.unanimous(job["tasks"][0], job))
        self.assertEqual(job["tasks"][0]["status"], "disputed")
        self.assertEqual(core.paper()["id"], self.version["id"])

    def test_exact_long_candidate_reaches_every_voter(self):
        original = self.model
        proposed = "A proposed research scope. " * 230
        seen = []
        def long_candidate(provider, role, system, payload, **kwargs):
            if "block_id:null|string,text,claims" in system:
                return {"section_id": payload["section"]["id"], "operation": "replace_section", "text": proposed, "claims": []}
            if "approve:boolean" in system:
                seen.append(payload["proposal"]["text"])
            return original(provider, role, system, payload, **kwargs)
        with patch.object(providers, "complete", side_effect=long_candidate):
            job = self.run_session("revise")
        self.assertEqual(seen, [proposed] * 3)
        self.assertTrue(core.unanimous(job["tasks"][0], job))

    def test_shared_discussion_reaches_paper_and_stays_project_scoped(self):
        discussion = self.run_session("discuss")
        job = self.run_session("revise")
        drafts = [c for c in self.calls if "block_id:null|string,text,claims" in c[2]]
        self.assertTrue(any(e["text"] == discussion["turns"][0]["text"] for e in drafts[-1][3]["shared_discussion"]))
        self.assertTrue(job["shared_context"])
        project = core.create_project("Separate")
        with core.project_scope(project["id"]):
            self.assertEqual(s.shared_history(), [])
            with self.assertRaises(ValueError):
                s.create("Use another project's discussion", "revise", context_session_id=discussion["id"])

    def test_resume_keeps_completed_votes_and_finishes_missing_vote(self):
        job = s.create("Revise introduction", "revise")
        job["calls"] = 36  # plan + draft + two votes, then pause
        core.put("job", job)
        s.execute(job["id"])
        paused = s.get(job["id"])
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(len(paused["tasks"][0]["consensus"]["votes"]), 2)
        self.assertEqual(core.paper()["id"], self.version["id"])
        # Simulate a replenished call budget without changing the candidate.
        paused["calls"] = 0
        core.put("job", paused)
        s.control(job["id"], "resume")
        s.execute(job["id"])
        finished = s.get(job["id"])
        self.assertEqual(finished["calls"], 1)
        self.assertTrue(core.unanimous(finished["tasks"][0], finished))

    def test_chat_api_forces_discussion_and_legacy_run_uses_consensus(self):
        for interface in ("chat", "paper", None):
            with self.subTest(interface=interface):
                handler = object.__new__(server.Handler)
                handler.path = "/api/run"
                handler.body = lambda: dict(prompt="Write a section", interface=interface, mode="revise")
                responses = []
                handler.send = lambda value, status=200: responses.append((value, status))
                with patch.object(s, "launch"):
                    handler.post_response()
                job, status = responses[0]
                self.assertEqual(status, 202, job)
                self.assertEqual(job["schema"], s.SCHEMA)
                self.assertEqual(job["mode"], "discuss" if interface == "chat" else "revise")
                s.control(job["id"], "stop")

    def test_new_researcher_input_clears_previous_votes(self):
        job = self.run_session("revise")
        updated = s.control(job["id"], "inject", "Focus only on prospective methods")
        task = updated["tasks"][0]
        self.assertNotIn("consensus", task)
        self.assertEqual(task["status"], "created")
        self.assertEqual(len(task["attempts"]), 1)
        self.assertEqual(core.paper()["id"], self.version["id"])


if __name__ == "__main__":
    unittest.main()
