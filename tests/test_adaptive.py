"""End-to-end policies with controlled study records, review responses and failures."""

import copy
import os
import unittest
from unittest.mock import patch

import adaptive
import core
import evidence
import providers
import scholarship as s
import test_scholarship


class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        test_scholarship.ScholarshipTests.setUp(self)
        os.environ.pop("DPR_EXECUTION_POLICY", None)
        self.reports = {}
        self.failure = None
        self.version = core.save_markdown(
            "# Pilot\n\n## Abstract\n\nTwenty participants enrolled.\n\n## Methods\n\nTwenty participants enrolled.\n\n## Notes\n\nFix teh typo. Twenty laptops.",
            self.version["id"],
        )
        self.responses = []

    def model(self, provider, role, system, payload, **kw):
        self.responses.append((role, copy.deepcopy(payload)))
        if role in adaptive.ROLE_PROMPTS:
            if self.failure == role:
                raise providers.ProviderError("Service unavailable", status=503)
            return dict(summary="Reviewed the supplied candidate.", findings=self.reports.get(role, []))
        return test_scholarship.ScholarshipTests.model(self, provider, role, system, payload, **kw)

    def run_job(self, request, mode="revise", auto=False):
        job = s.create(request, mode, allow_all=auto)
        s.execute(job["id"])
        job = s.get(job["id"])
        self.assertNotEqual(job["status"], "failed", job["summary"])
        return job, job.get("answer_task") or job["tasks"][0]

    def source(self):
        core.put(
            "evidence",
            dict(
                id="pilot",
                title="Enrollment record",
                text="Twelve participants enrolled. The count was verified after withdrawals.",
            ),
        )

    def finding(self, role, category, severity="major"):
        self.reports[role] = [
            dict(
                location="First sentence",
                category=category,
                severity=severity,
                description="The source does not establish causality.",
                remedy="Qualify the interpretation.",
            )
        ]

    def test_A_N_spelling_approval_and_duplicate_save(self):
        job, t = self.run_job("Replace teh with the in Notes")
        self.assertEqual((t["routing"]["level"], job["calls"], t["status"]), (1, 0, "awaiting_approval"))
        self.assertEqual(self.version, core.paper())
        for _ in range(2):
            s.decide(job["id"], t["id"], "allow", fingerprint=t["candidate_id"])
        self.assertEqual(core.paper()["number"], self.version["number"] + 1)
        self.assertEqual(core.paper()["sections"][-1]["blocks"][0]["text"], "Fix the typo. Twenty laptops.")

    def test_heading_change_preserves_section_and_blocks(self):
        job, task = self.run_job("Rename the heading Notes to Field notes", auto=True)
        self.assertEqual((job["calls"], task["status"]), (0, "committed"))
        self.assertEqual(
            core.paper()["sections"][-1], dict(self.version["sections"][-1], heading="Field notes")
        )

    def test_named_section_draft_fills_existing_empty_section_after_review(self):
        version = core.save_markdown("# Pilot\n\n## Introduction\n\nOpening paragraph.\n\n## Study Design", self.version["id"])
        text = ("Before measuring plate waste, pair lunches serving the same menu and randomly assign one lunch in each "
                "pair to the smaller default. Compare grams of returned food per meal within each pair.")
        produced = []

        def model(provider, role, system, payload, **options):
            if role == "planner":
                return {"tasks": [{"operation": "create_sections", "headings": ["Study Design"],
                                   "instruction": "Draft the Study Design section"}]}
            if role == "writer":
                draft = text if produced else "## Study Design"
                produced.append(draft)
                return {"operation": "append", "section_id": payload["section"]["id"], "text": draft,
                        "claims": [], "rationale": "Describes the planned procedure.", "objections": []}
            return self.model(provider, role, system, payload, **options)

        core.put("evidence", {"id": "plan", "title": "Pilot plan", "text": "The study has not collected results."})
        prompt = 'Draft a new section titled “Study Design” for this pilot. Describe how lunches will be assigned.'
        with patch.object(providers, "complete", side_effect=model), patch.object(s.time, "sleep"):
            job, task = self.run_job(prompt)
        self.assertEqual(produced, ["## Study Design", text])
        self.assertEqual(task["operation"], "revise_section")
        self.assertEqual(task["section_id"], version["sections"][1]["id"])
        self.assertEqual(task["status"], "awaiting_approval")
        self.assertEqual(task["proposal"]["text"], text)
        self.assertEqual(core.paper(), version)
        s.decide(job["id"], task["id"], "allow", fingerprint=task["candidate_id"])
        self.assertEqual([section["heading"] for section in core.paper()["sections"]], ["Introduction", "Study Design"])
        self.assertEqual(core.paper()["sections"][1]["blocks"][0]["text"], text)

    def test_named_draft_reaches_review_when_writer_cites_verified_bare_offset(self):
        source = {"id": "plan", "title": "Cafeteria pilot",
                  "text": "The cafeteria can record the menu and total weight of uneaten food\nreturned on trays."}
        core.put("evidence", source)
        quote = source["text"].replace("\n", " ")
        prose = "During the pilot we will record each lunch's menu and weigh the uneaten food returned on trays."

        def model(provider, role, system, payload, **options):
            if role == "planner":
                return {"tasks": [{"operation": "revise_section", "heading": "Study Design",
                                   "instruction": "Draft the Study Design section"}]}
            if role == "writer":
                return {"operation": "append", "section_id": payload["section"]["id"], "text": prose,
                        "rationale": "Describes the planned measurements.", "objections": [],
                        "claims": [{"text": prose, "kind": "prospective",
                                    "citations": [{"source_id": source["id"], "passage_id": "0", "quote": quote}]}]}
            return self.model(provider, role, system, payload, **options)

        with patch.object(providers, "complete", side_effect=model):
            job, task = self.run_job('Draft a new section titled “Study Design” for this pilot.')
        self.assertEqual(task["status"], "awaiting_approval")
        self.assertEqual(task["proposal"]["claims"][0]["citations"][0]["passage_id"], evidence.passages(source)[0]["id"])
        self.assertEqual(set(task["reviews"]), {"evidence_auditor", "scientific_reviewer"})
        self.assertEqual(core.paper(), self.version)

    def test_B_F_M_numeric_authority_scope_and_atomic_version(self):
        job, t = self.run_job("Change Twenty participants to Twelve participants across the paper", auto=True)
        self.assertEqual((t["routing"]["level"], t["status"]), (3, "needs_input"))
        self.assertEqual(core.paper(), self.version)
        self.source()
        _, t = self.run_job("Change Twenty participants to Twelve participants in Methods", auto=True)
        self.assertEqual(t["status"], "needs_input")
        self.assertIn("Abstract", t["reason"])
        _, t = self.run_job("Change Twenty participants to Twelve participants across the paper", auto=True)
        self.assertEqual(t["status"], "committed", t["reason"])
        self.assertEqual(core.markdown(core.paper()).count("Twelve participants"), 2)
        self.assertIn("Twenty laptops", core.markdown(core.paper()))
        self.assertEqual(core.paper()["number"], self.version["number"] + 1)

    def test_C_O_chat_frozen_independent_reviews(self):
        self.source()
        job, t = self.run_job("Interpret the results", "discuss", True)
        self.assertEqual(job["status"], "completed")
        self.assertEqual(core.paper(), self.version)
        payloads = [x for role, x in self.responses if role in adaptive.ROLE_PROMPTS]
        self.assertEqual(len(payloads), 2)
        self.assertEqual(payloads[0], payloads[1])
        self.assertNotIn("reviews", payloads[0])
        self.assertTrue(core.ready(t, job))
        with self.assertRaisesRegex(ValueError, "paper-editing request"):
            core.commit(t, job)
        t["proposal"]["text"] += "!"
        self.assertFalse(core.ready(t, job))

    def test_D_G_clearer_paragraph_and_editorial_advice(self):
        self.source()
        self.finding("evidence_auditor", "editorial_suggestion")
        job, t = self.run_job("Rewrite the introduction for clarity")
        # The fixture replaces a sentence with a cohort count. That escalates review.
        self.assertEqual(job["contributions"], 1)
        self.assertEqual(t["outcome"], "accepted_with_advice")
        self.assertEqual(t["status"], "awaiting_approval")

    def test_E_H_I_L_stalled_dispute_and_override(self):
        self.source()
        self.finding("scientific_reviewer", "methodological_concern")
        job, t = self.run_job("Interpret the results", auto=True)
        self.assertEqual(t["status"], "disputed")
        self.assertEqual(job["contributions"], 2)
        self.assertEqual(core.paper(), self.version)
        saved = s.decide(
            job["id"], t["id"], "override", "I accept the pilot interpretation.", t["candidate_id"]
        )
        self.assertIn("scientific_reviewer", core.paper()["researcher_override"]["reviews"])
        self.assertEqual(saved["tasks"][0]["version"], core.paper()["id"])
        self.finding("evidence_auditor", "unsupported_claim")
        job, t = self.run_job("Interpret the results", auto=True)
        self.assertFalse(core.ready(t, job, True))
        self.assertEqual(t["status"], "disputed")

    def test_J_review_failure_resumes_only_unfinished_stage(self):
        self.source()
        self.failure = "scientific_reviewer"
        job, t = self.run_job("Interpret the results")
        self.assertEqual(job["status"], "paused")
        self.assertEqual(list(t["reviews"]), ["evidence_auditor"])
        self.failure = None
        s.control(job["id"], "continue_pending")
        s.execute(job["id"])
        self.assertEqual(s.get(job["id"])["calls"], 1)
        self.assertEqual(s.get(job["id"])["tasks"][0]["status"], "awaiting_approval")

    def test_short_review_rate_limit_retries_same_candidate_after_fallback(self):
        self.source()
        reviews = []

        def model(provider, role, system, payload, **options):
            if role == "scientific_reviewer":
                reviews.append((provider, payload["candidate_id"]))
                if provider == "openrouter":
                    raise providers.ProviderError("Provider unavailable", status=503)
                if len(reviews) == 2:
                    raise providers.ProviderError("Rate limit", retryable=True, delay=1, status=429)
            return self.model(provider, role, system, payload, **options)

        with patch.dict(os.environ, {"OPEN_ROUTER_API_KEY": "test-key", "DPR_ROUTE_ATTEMPTS": "2"}), \
                patch.object(providers, "complete", side_effect=model), patch.object(s.time, "sleep") as sleep:
            job, task = self.run_job("Interpret the results")
        self.assertEqual(task["status"], "awaiting_approval")
        self.assertEqual([provider for provider, _ in reviews], ["openrouter", "groq", "groq"])
        self.assertEqual({candidate for _, candidate in reviews}, {task["candidate_id"]})
        self.assertEqual(sum(role == "evidence_auditor" for role, _ in self.responses), 1)
        self.assertEqual(core.paper(), self.version)
        self.assertTrue(any(event["kind"] == "provider_wait" for event in job["activity"]))
        sleep.assert_called_once()

    def test_long_review_rate_limit_keeps_completed_review_and_pauses(self):
        self.source()

        def model(provider, role, system, payload, **options):
            if role == "scientific_reviewer":
                raise providers.ProviderError("Rate limit", retryable=True, delay=45, status=429)
            return self.model(provider, role, system, payload, **options)

        with patch.object(providers, "complete", side_effect=model), patch.object(s.time, "sleep") as sleep:
            job, task = self.run_job("Interpret the results")
        self.assertEqual(job["status"], "paused")
        self.assertEqual(list(task["reviews"]), ["evidence_auditor"])
        sleep.assert_not_called()

    def test_researcher_record_restarts_review_and_preserves_provenance(self):
        job, t = self.run_job("Change Twenty participants to Twelve participants across the paper", auto=True)
        self.assertEqual(t["status"], "needs_input")
        s.control(
            job["id"], "study_record", "Twelve participants enrolled. Verified from the final enrollment log."
        )
        s.execute(job["id"])
        task = s.get(job["id"])["tasks"][0]
        self.assertEqual(task["status"], "committed")
        records = self.responses[-1][1]["sources"]
        self.assertEqual(records[0]["access_level"], "researcher_observation")

    def test_true_quote_does_not_authorize_contradictory_count(self):
        self.source()
        self.finding("evidence_auditor", "contradictory_evidence")
        self.reports["evidence_auditor"][0].update(
            location="Forty participants enrolled.",
            description="The enrollment record says twelve, but the draft says forty.",
            remedy="Use the count in the record.",
        )

        def model(provider, role, system, payload, **kwargs):
            result = self.model(provider, role, system, payload, **kwargs)
            if role == "writer":
                source = payload["sources"][0]
                result.update(
                    text="Forty participants enrolled.",
                    claims=[
                        dict(
                            text="Forty participants enrolled.",
                            kind="observation",
                            citations=[
                                dict(
                                    source_id=source["source_id"],
                                    passage_id=source["id"],
                                    quote="Twelve participants enrolled.",
                                )
                            ],
                        )
                    ],
                )
            return result

        with patch.object(providers, "complete", side_effect=model):
            job, task = self.run_job("Interpret the pilot results", auto=True)
        self.assertEqual((task["validation"], task["status"]), ("passed", "disputed"))
        self.assertFalse(core.ready(task, job, True))
        self.assertEqual(core.paper(), self.version)

    def test_invalid_reviewer_output_falls_back_without_rewriting(self):
        self.source()

        def model(provider, role, system, payload, **kwargs):
            if role == "scientific_reviewer" and provider == "openrouter":
                return {"summary": "Looks good"}
            return self.model(provider, role, system, payload, **kwargs)

        with patch.object(providers, "complete", side_effect=model), patch.object(s.time, "sleep"):
            job, task = self.run_job("Interpret the pilot results", "discuss")
        self.assertEqual(task["status"], "delivered")
        self.assertEqual(job["contributions"], 1)
        self.assertEqual(task["reviews"]["scientific_reviewer"]["provider"], "groq")
        self.assertTrue(any(e["kind"] == "provider_error" for e in job["activity"]))

    def test_K_stale_save_blocked(self):
        job, t = self.run_job("Replace teh with the in Notes")
        core.save_markdown("# Changed", self.version["id"])
        with self.assertRaisesRegex(ValueError, "Document changed"):
            s.decide(job["id"], t["id"], "allow", fingerprint=t["candidate_id"])
        self.assertEqual(core.paper()["title"], "Changed")

    def test_revision_cap(self):
        os.environ["DPR_MAX_REVISIONS"] = "0"
        self.source()
        self.finding("scientific_reviewer", "methodological_concern")
        job, t = self.run_job("Evaluate the methodology")
        self.assertEqual((job["contributions"], t["status"]), (1, "disputed"))

    def test_moderate_edit_one_writer_one_reviewer(self):
        self.version = core.save_markdown(
            "# Draft\n\n## Introduction\n\nAn initial research scope.", self.version["id"]
        )
        self.source()
        _, task = self.run_job("Rewrite the introduction for clarity")
        self.assertEqual(task["routing"]["level"], 2)
        self.assertEqual(list(task["reviews"]), ["evidence_auditor"])
        self.assertEqual(len(task["candidate_history"]), 1)

    def test_coordinated_scientific_proposal(self):
        self.source()
        targets = self.version["sections"][:2]
        model = self.model

        def coordinated(provider, role, system, payload, **kwargs):
            if "Break the user's instruction" in system:
                return {
                    "tasks": [
                        dict(
                            operation="revise_section", section_id=t["id"], instruction="Correct sample size"
                        )
                        for t in targets
                    ]
                }
            if "Draft a coordinated revision" in system:
                source = payload["sources"][0]
                return {
                    "patches": [
                        dict(
                            section_id=t["id"],
                            block_id=t["blocks"][0]["id"],
                            operation="replace_block",
                            text="Twelve participants enrolled.",
                            claims=[
                                dict(
                                    text="Twelve participants enrolled.",
                                    kind="observation",
                                    citations=[
                                        dict(
                                            source_id=source["source_id"],
                                            passage_id=source["id"],
                                            quote="Twelve participants enrolled.",
                                        )
                                    ],
                                )
                            ],
                        )
                        for t in targets
                    ]
                }
            return model(provider, role, system, payload, **kwargs)

        with patch.object(providers, "complete", side_effect=coordinated):
            job, task = self.run_job("Correct the sample size in the abstract and methods.", auto=True)
        self.assertEqual(len(job["tasks"]), 1)
        self.assertEqual(task["status"], "committed", task["reason"])
        self.assertEqual(core.markdown(core.paper()).count("Twelve participants"), 2)
        self.assertEqual(core.paper()["number"], self.version["number"] + 1)
