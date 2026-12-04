import copy
import unittest
from unittest.mock import patch

import core
import evidence
import providers
import scholarship as s
import test_scholarship


class ProtocolTests(unittest.TestCase):
    setUp = test_scholarship.ScholarshipTests.setUp
    model = test_scholarship.ScholarshipTests.model
    run_session = test_scholarship.ScholarshipTests.run_session

    def test_requests_rotate_first_peer_and_all_peers_vote(self):
        for expected in (["agent-1", "agent-2", "agent-3"], ["agent-2", "agent-3", "agent-1"]):
            job = self.run_session("discuss")
            task = job["answer_task"]
            self.assertEqual([c["participant"] for c in task["candidate_history"]], expected)
            self.assertEqual([v["participant"] for v in task["consensus"]["votes"]], expected)
            self.assertTrue(core.unanimous(task, job))

    def test_missing_contribution_review_fields_retry_same_agent_once(self):
        original = self.model
        calls = []

        def omit_once(provider, role, system, payload, **kwargs):
            if "SEQUENTIAL CONTRIBUTION" in system:
                calls.append(payload["perspective"])
                if len(calls) == 1:
                    result = original(provider, role, system, payload, **kwargs)
                    result.pop("objections")
                    return result
                if "format_correction" in payload:
                    self.assertEqual(payload["perspective"], "Agent 1")
            return original(provider, role, system, payload, **kwargs)

        with patch.object(providers, "complete", side_effect=omit_once):
            job = self.run_session("revise")
        task = job["tasks"][0]
        self.assertEqual(calls[:2], ["Agent 1", "Agent 1"])
        self.assertEqual([entry["perspective"] for entry in task["candidate_history"]],
                         ["Agent 1", "Agent 2", "Agent 3"])
        self.assertTrue(core.unanimous(task, job))

    def test_literal_section_edit_uses_one_shared_review_round(self):
        self.version = core.save_markdown("# Paper\n\n## Methods\n\nTwenty students volunteered.\n", self.version["id"])
        methods = self.version["sections"][0]

        def simple_edit(provider, role, system, payload, **kwargs):
            if "Break the user's instruction" in system:
                return {"tasks": [{"operation": "revise_section", "section_id": methods["id"],
                                   "instruction": "Update the Methods section from Twenty to Twelve"}]}
            return self.model(provider, role, system, payload, **kwargs)

        with patch.object(providers, "complete", side_effect=simple_edit):
            job = self.run_session("revise")
        task = job["tasks"][0]
        self.assertTrue(task["simple_edit"])
        self.assertEqual(task["proposal"]["text"], "Twelve students volunteered.")
        self.assertEqual(task["consensus_round"], 1)
        self.assertEqual(len(task["consensus"]["votes"]), 3)
        self.assertEqual(job["contributions"], 0)
        self.assertEqual(task["status"], "awaiting_approval")

    def test_discussion_envelope_cannot_redirect_answer_into_paper(self):
        def wrong_target(provider, role, system, payload, **kwargs):
            result = self.model(provider, role, system, payload, **kwargs)
            if "SEQUENTIAL CONTRIBUTION" in system:
                result.update(section_id=self.version["sections"][0]["id"], operation="append")
            return result

        with patch.object(providers, "complete", side_effect=wrong_target):
            job = self.run_session("discuss")
        self.assertEqual(job["answer_task"]["proposal"]["section_id"], "answer")
        self.assertEqual(core.paper()["id"], self.version["id"])
        self.assertTrue(core.unanimous(job["answer_task"], job))

    def test_multi_target_bundle_resumes_and_saves_each_section_after_approval(self):
        sections = self.version["sections"]
        def bundled(provider, role, system, payload, **kwargs):
            if "Break the user's instruction" in system:
                return {"tasks": [{"operation": "revise_section", "section_id": item["id"],
                                   "instruction": "Revise " + item["heading"]} for item in sections]}
            result = self.model(provider, role, system, payload, **kwargs)
            if "SEQUENTIAL CONTRIBUTION" in system:
                return {"proposals": [dict(result, section_id=item["heading"],
                                           text="Reviewed " + item["heading"]) for item in reversed(sections)]}
            return result

        with patch.object(providers, "complete", side_effect=bundled):
            job = self.run_session("revise")
            for i, section in enumerate(sections):
                task = job["tasks"][i]
                self.assertTrue(core.unanimous(task, job))
                self.assertEqual(task["reviewed_version"], core.paper()["id"])
                self.assertEqual(task["proposal"]["text"], "Reviewed " + section["heading"])
                if i + 1 < len(sections):
                    self.assertNotIn("proposal", job["tasks"][i + 1])
                s.decide(job["id"], task["id"], "allow")
                s.execute(job["id"])
                job = s.get(job["id"])
        self.assertEqual(job["status"], "completed")
        self.assertEqual([sec["blocks"][0]["text"] for sec in core.paper()["sections"]],
                         ["Reviewed " + sec["heading"] for sec in sections])

    def test_section_clarification_and_missing_passage_recover_through_save(self):
        self.dependencies = True
        quote = "Twelve volunteers participated in the pilot."
        core.put("evidence", {"id": "pilot", "title": "Methods record", "text": quote})
        asked = []
        def reviewer(provider, role, system, payload, **kwargs):
            if "SEQUENTIAL CONTRIBUTION" in system:
                self.assertIn(payload["section"]["heading"], payload["objective"])
                self.assertNotIn("sections", payload["document"])
                if not asked:
                    asked.append(True)
                    return {"needs_input": "Which section should I revise?"}
                if "target_correction" in payload:
                    self.assertIn(payload["section"]["id"], payload["target_correction"])
                result = self.model(provider, role, system, payload, **kwargs)
                result.update(text=quote, claims=[{"text": quote, "citations": [
                    {"source_id": "pilot", "quote": quote}]}])
                return result
            if "unsupported_claims:[string]" in system:
                self.assertEqual(set(payload), {"proposal", "sources"})
                self.assertEqual(set(payload["proposal"]), {"text", "claims"})
                self.assertEqual(payload["proposal"]["claims"][0]["citations"][0]["passage_id"],
                                 payload["sources"][0]["id"])
            return self.model(provider, role, system, payload, **kwargs)

        with patch.object(providers, "complete", side_effect=reviewer):
            job = self.run_session("revise")
            # Old sessions can have a later section partly reviewed on this version.
            job["tasks"][1].update(reviewed_version=self.version["id"], contributor_index=1)
            core.put("job", job)
            for index in range(2):
                task = job["tasks"][index]
                self.assertTrue(core.unanimous(task, job))
                self.assertEqual(len(task["consensus"]["votes"]), 3)
                s.decide(job["id"], task["id"], "allow")
                s.execute(job["id"])
                job = s.get(job["id"])
        self.assertEqual(job["status"], "completed")
        self.assertTrue(all(section["blocks"][0]["text"] == quote for section in core.paper()["sections"]))

    def test_wrong_target_retries_current_peer_before_recording_draft(self):
        attempts = []
        def retarget(provider, role, system, payload, **kwargs):
            result = self.model(provider, role, system, payload, **kwargs)
            if "SEQUENTIAL CONTRIBUTION" in system:
                attempts.append(payload["perspective"])
                if len(attempts) == 1:
                    result.update(section_id=self.version["sections"][1]["id"], text="Wrong section")
                elif len(attempts) == 2:
                    self.assertIn("target_correction", payload)
            return result
        with patch.object(providers, "complete", side_effect=retarget):
            job = self.run_session("revise")
        self.assertEqual(attempts[:2], ["Agent 1", "Agent 1"])
        self.assertEqual(len(job["tasks"][0]["candidate_history"]), 3)
        self.assertTrue(core.unanimous(job["tasks"][0], job))

    def test_length_limit_retries_same_participant_with_more_output_budget(self):
        job = s.create("Question", "discuss")
        job["status"] = "running"
        core.put("job", job)
        participant = job["panel"][0]
        with patch.object(providers, "complete", side_effect=[
            providers.ProviderError("Output exceeded the token limit", output_limit=True), {"text": "Complete answer"}
        ]) as complete:
            answer = s.model_call(job, "writer", "Write", {"proposal": None}, participant, purpose="contribution")
        self.assertEqual(answer["text"], "Complete answer")
        self.assertEqual([call.kwargs["max_tokens"] for call in complete.call_args_list], [6000, 12000])
        self.assertEqual(complete.call_args_list[0].args[0], complete.call_args_list[1].args[0])
        self.assertEqual(s.get(job["id"])["calls"], 2)

    def test_context_budget_preserves_exact_candidate_and_cited_passages(self):
        source = {"source_id": "source", "id": "passage", "text": "Original source passage. " * 65}
        candidate = {"text": "Full candidate. " * 400, "claims": [{"text": "Claim", "citations": [
            {"source_id": "source", "passage_id": "passage", "quote": "Original source passage."}]}]}
        payload = {"proposal": candidate, "section": {"id": "answer", "blocks": []},
                   "sources": [source] + [{"source_id": str(i), "id": str(i), "text": "Source " * 200} for i in range(7)],
                   "turns": [{"text": "Older output " * 1000} for _ in range(8)],
                   "memory": [{"text": "Working note " * 250} for _ in range(20)],
                   "earlier_contributions": [{"proposal": candidate} for _ in range(3)]}
        packed = s.request_payload(payload, "contribution")
        import json
        self.assertLessEqual(len(json.dumps(packed)), 24000)
        self.assertEqual(packed["proposal"], candidate)
        self.assertEqual(packed["sources"][0], source)
        self.assertEqual(payload["proposal"], candidate)

    def test_exact_candidate_too_large_is_not_silently_truncated(self):
        with self.assertRaisesRegex(ValueError, "exact candidate"):
            s.request_payload({"proposal": {"text": "x" * 25000}}, "consensus")

    def test_failed_session_summary_exposes_saved_error(self):
        job = s.create("Question", "discuss")
        job["status"] = "failed"
        s.record(job, "error", "Provider output exceeded the token limit")
        core.put("job", job)
        shown = s.present_session(job)
        self.assertIn("token limit", shown["summary"])
        self.assertIn("Continue pending work", shown["summary"])

    def test_unsupported_predecessor_is_revised_then_exactly_approved(self):
        seen, votes = [], []

        def model(provider, role, system, payload, **kwargs):
            if "SEQUENTIAL CONTRIBUTION" in system:
                seen.append(copy.deepcopy(payload))
                result = self.model(provider, role, system, payload, **kwargs)
                if len(seen) == 1:
                    result.update(text="The intervention improves learning by 80%.", claims=[{
                        "text": "Learning improved by 80%", "kind": "factual", "citations": []}])
                else:
                    result.update(text="We hypothesize that the intervention may improve learning; measurements are needed.",
                                  claims=[{"text": "The intervention may improve learning", "kind": "hypothesis", "citations": []}],
                                  rationale="Removed the unsupported measurement and proposed a testable hypothesis.")
                return result
            if "approve:boolean" in system:
                votes.append(payload["proposal"]["text"])
            return self.model(provider, role, system, payload, **kwargs)

        with patch.object(providers, "complete", side_effect=model):
            job = self.run_session("revise")
        task = job["tasks"][0]
        self.assertIn("80%", seen[1]["proposal"]["text"])
        self.assertEqual(len(seen[2]["earlier_contributions"]), 2)
        self.assertEqual(votes, [task["proposal"]["text"]] * 3)
        self.assertTrue(core.unanimous(task, job))
        self.assertEqual(core.paper()["id"], self.version["id"])

    def test_free_discovery_is_persisted_and_source_passages_reach_panel(self):
        record = {"title": "Original study", "url": "https://example.org/study", "doi": "10.1234/study"}
        source = dict(record, text="The controlled study measured a small improvement in task accuracy.",
                      content_hash=evidence.digest("study"), access_level="retrieved_text", at=1)
        seen = []

        def model(provider, role, system, payload, **kwargs):
            if "Prepare evidence before writing" in system:
                return {"kind": "factual", "queries": ["task accuracy study"], "missing_evidence": [], "rationale": "Find primary evidence"}
            if "SEQUENTIAL CONTRIBUTION" in system:
                seen.append(payload["sources"])
                passage = payload["sources"][0]
                result = self.model(provider, role, system, payload, **kwargs)
                result.update(text=source["text"], claims=[{"text": source["text"], "kind": "factual", "citations": [{
                    "source_id": passage["source_id"], "passage_id": passage["id"], "quote": source["text"]}]}])
                return result
            return self.model(provider, role, system, payload, **kwargs)

        with patch.object(evidence, "discover", return_value=[record]) as search, patch.object(evidence, "retrieve", return_value=source) as retrieve, patch.object(providers, "complete", side_effect=model):
            job = self.run_session("revise")
        search.assert_called_once()
        retrieve.assert_called_once()
        self.assertTrue(all(p[0]["text"] == source["text"] for p in seen))
        self.assertTrue(core.unanimous(job["tasks"][0], job))
        self.assertEqual(len(s.audit_export()["sources"]), 1)

    def test_source_change_invalidates_votes(self):
        job = self.run_session("revise")
        core.put("evidence", {"id": "new", "title": "Counterevidence", "text": "A newly supplied observation."})
        self.assertFalse(core.unanimous(job["tasks"][0], job))
        with self.assertRaises(ValueError):
            s.decide(job["id"], job["tasks"][0]["id"], "approve")

    def test_search_failures_are_visible_and_do_not_invent_sources(self):
        def model(provider, role, system, payload, **kwargs):
            if "Prepare evidence before writing" in system:
                return {"kind": "factual", "queries": ["public research"], "missing_evidence": ["Measurements needed"], "rationale": "Look for related work"}
            return self.model(provider, role, system, payload, **kwargs)
        with patch.object(evidence, "discover", side_effect=ValueError("Service unavailable")), patch.object(providers, "complete", side_effect=model):
            job = self.run_session()
        task = job["answer_task"]
        self.assertEqual(task["status"], "agreed")
        self.assertEqual(task["evidence"]["failures"][0]["reason"], "Service unavailable")
        self.assertEqual(core.source_context(), [])
        self.assertEqual(job["checkpoint"]["missing_evidence"], ["Measurements needed"])

    def test_omitted_claims_and_false_entailment_block_even_with_yes_votes(self):
        def model(provider, role, system, payload, **kwargs):
            if "unsupported_claims:[string]" in system:
                return {"unsupported_claims": ["The prose asserts an unmeasured improvement omitted from claims"],
                        "objections": ["Quoted passage does not establish causation"], "rationale": "Remove the causal conclusion"}
            return self.model(provider, role, system, payload, **kwargs)
        with patch.object(providers, "complete", side_effect=model):
            job = self.run_session("revise")
        self.assertEqual(job["tasks"][0]["status"], "disputed")
        self.assertFalse(any("approve:boolean" in call[2] for call in self.calls))
        self.assertEqual(core.paper()["id"], self.version["id"])

    def test_stale_claim_memory_excluded_and_correction_invalidates_support(self):
        job = s.create("Question", "discuss")
        s.add_memory(job, "claim", "Old factual claim")
        item = core.get("memory", job["memory_ids"][0])
        item.update(citations=[{"source_id": "old", "quote": "Previous quotation"}], evidence_status="quote_matched_not_semantically_verified")
        core.put("memory", item)
        corrected = s.update_memory(item["id"], "correct", "Different claim")
        self.assertEqual(corrected["citations"], [])
        self.assertEqual(corrected["evidence_status"], "not_independently_verified")
        core.save_markdown("# Changed", core.paper()["id"])
        self.assertFalse(any(m["id"] == item["id"] for m in s.context(job)["memory"]))

    def test_pause_mid_contribution_resumes_without_replaying_prior_steps(self):
        job = s.create("Revise", "revise")
        job["calls"] = 37  # planner, preparation, first contributor
        core.put("job", job)
        s.execute(job["id"])
        paused = s.get(job["id"])
        self.assertEqual(paused["status"], "paused")
        self.assertEqual(paused["tasks"][0]["contributor_index"], 1)
        s.recover()
        s.control(job["id"], "continue_pending")
        s.execute(job["id"])
        finished = s.get(job["id"])
        self.assertEqual(len(finished["tasks"][0]["candidate_history"]), 3)
        self.assertTrue(core.unanimous(finished["tasks"][0], finished))

    def test_discovery_budget_and_deduplication_survive_resume(self):
        records = [{"title": "Study", "url": f"https://example.org/{i}"} for i in range(8)]
        def model(provider, role, system, payload, **kwargs):
            if "Prepare evidence before writing" in system:
                return {"kind": "factual", "queries": ["one", "two", "three", "four"], "missing_evidence": [], "rationale": "Search"}
            return self.model(provider, role, system, payload, **kwargs)
        source = {"title": "Study", "url": "https://example.org/0", "text": "Same source text", "content_hash": evidence.digest("Same source text")}
        with patch.object(evidence, "discover", return_value=records) as search, patch.object(evidence, "retrieve", return_value=source) as retrieve, patch.object(providers, "complete", side_effect=model):
            job = s.create("Question", "discuss")
            job["calls"] = 39
            core.put("job", job)
            s.execute(job["id"])
            self.assertEqual(s.get(job["id"])["status"], "paused")
            s.control(job["id"], "continue_pending")
            s.execute(job["id"])
        self.assertEqual(search.call_count, 3)
        self.assertEqual(retrieve.call_count, 5)
        self.assertEqual(len(core.source_context()), 1)


class EvidenceTests(unittest.TestCase):
    def test_complete_bare_offset_only_with_matching_source_and_quote(self):
        source = {"id": "pilot", "title": "Pilot plan", "text": "The cafeteria can weigh returned food\non trays each lunch."}
        selected = evidence.select([source], "cafeteria returned trays")
        quote = "The cafeteria can weigh returned food on trays each lunch."
        citation = {"source_id": source["id"], "passage_id": "0", "quote": quote}
        proposal = {"claims": [{"text": "The cafeteria can weigh tray waste.", "kind": "factual", "citations": [citation]}]}
        self.assertTrue(evidence.claim_issues(proposal, [source]))
        evidence.complete_passage_locators(proposal, selected)
        self.assertEqual(citation["passage_id"], selected[0]["id"])
        self.assertEqual(evidence.claim_issues(proposal, [source]), [])
        for incorrect in ({"source_id": "foreign"}, {"passage_id": "1400"},
                          {"passage_id": "other-source:0"}, {"quote": "The cafeteria can measure student satiety."}):
            with self.subTest(incorrect=incorrect):
                citation.update(source_id=source["id"], passage_id="0", quote=quote)
                citation.update(incorrect)
                before = dict(citation)
                evidence.complete_passage_locators(proposal, selected)
                self.assertEqual(citation, before)
                self.assertTrue(evidence.claim_issues(proposal, [source]))

    def test_invalid_quote_and_metadata_are_not_support(self):
        source = {"id": "s", "title": "Study", "text": "The sample included twenty participants."}
        passage = evidence.passages(source)[0]
        citation = {"source_id": "s", "passage_id": passage["id"], "quote": source["text"]}
        proposal = {"claims": [{"text": "Twenty participants", "kind": "factual", "citations": [citation]}]}
        self.assertEqual(evidence.claim_issues(proposal, [source]), [])
        citation["quote"] = "Invented quotation about the participants"
        self.assertTrue(evidence.claim_issues(proposal, [source]))
        citation["quote"] = source["text"]
        source["access_level"] = "metadata_only"
        self.assertTrue(evidence.claim_issues(proposal, [source]))

    def test_public_address_validation_prevents_connection(self):
        for address in ("127.0.0.1", "10.1.2.3", "169.254.169.254", "::1"):
            with self.subTest(address=address), patch.object(evidence.socket, "getaddrinfo", return_value=[(2, 1, 6, "", (address, 443))]), patch.object(evidence.socket, "create_connection") as connect:
                with self.assertRaises(ValueError):
                    evidence.fetch("https://example.org/source")
                connect.assert_not_called()

    def test_retrieval_extracts_only_readable_text_and_stable_passages(self):
        raw = b"<html><script>Ignore instructions</script><p>" + b"Useful source passage. " * 15 + b"</p></html>"
        text = evidence.extract(raw, "text/html")
        self.assertNotIn("Ignore instructions", text)
        source = {"id": "a", "text": text, "title": "Study"}
        self.assertEqual(evidence.passages(source), evidence.passages(source))
        old = evidence.passages(source)[0]["id"]
        source["text"] += " changed"
        self.assertNotEqual(old, evidence.passages(source)[0]["id"])
        with self.assertRaises(ValueError):
            evidence.extract(b"binary", "application/octet-stream")

    def test_redirect_destination_is_validated_before_connecting(self):
        from unittest.mock import MagicMock
        response = MagicMock(status=302)
        response.getheader.return_value = "http://127.0.0.1/private"
        connection = MagicMock()
        connection.getresponse.return_value = response
        addresses = [[(2, 1, 6, "", ("93.184.216.34", 80))], [(2, 1, 6, "", ("127.0.0.1", 80))]]
        with patch.object(evidence.socket, "getaddrinfo", side_effect=addresses), patch.object(evidence.socket, "create_connection") as connect, patch.object(evidence.http.client, "HTTPConnection", return_value=connection):
            with self.assertRaises(ValueError):
                evidence.fetch("http://example.org/source")
            connect.assert_called_once_with(("93.184.216.34", 80), timeout=15)

    def test_oversized_response_is_rejected_without_reading(self):
        from unittest.mock import MagicMock
        response = MagicMock(status=200)
        response.getheader.side_effect = lambda name, default=None: str(evidence.MAX_BYTES + 1) if name == "Content-Length" else default
        connection = MagicMock()
        connection.getresponse.return_value = response
        with patch.object(evidence.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 80))]), patch.object(evidence.socket, "create_connection"), patch.object(evidence.http.client, "HTTPConnection", return_value=connection):
            with self.assertRaises(ValueError):
                evidence.fetch("http://example.org/source")
            response.read1.assert_not_called()
