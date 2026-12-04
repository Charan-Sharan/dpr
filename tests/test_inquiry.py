"""Distributed inquiry through the existing session and provider interfaces."""
import copy
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import core
import debate
import evidence
import inquiry
import providers
import scholarship as sessions
import server


class InquiryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.start_patch(patch.object(core, "DB", Path(directory.name) / "workspace.sqlite3"))
        self.start_patch(patch.dict(os.environ, {
            "GROQ_API_KEY": "fixture-key", "DPR_ROLE_SKEPTIC_MODEL": "fixture/skeptic",
            "DPR_INQUIRY_WORKERS": "2",
        }, clear=True))
        self.paper = core.paper()
        self.calls = []
        self.transport = self.start_patch(patch.object(providers, "complete", side_effect=self.respond))
        self.barrier = None
        self.fail_synthesis = False

    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def respond(self, provider, role, system, payload, **options):
        self.calls.append((role, copy.deepcopy(payload), options["model_override"]))
        if role == "synthesis":
            if self.fail_synthesis:
                raise providers.ProviderError("Fixture unavailable", status=503)
            return {"message_type": "SYNTHESIZE", "text": "The approaches have different assumptions.",
                    "agreements": ["Test against a simple baseline."], "disagreements": ["Data coverage is unknown."],
                    "decisions": [{"proposal": "Try the simple baseline first.", "uncertainty": ["Generalization"],
                                   "supporting_message_ids": [payload["discussion"][-1]["id"]]}]}
        if "reply_to" in payload:
            target = payload["reply_to"]
            reply = {"responding_to": target["id"],
                     "target_claim_ids": [claim["id"] for claim in payload["target_claims"][:1]]}
            if payload.get("objection"):
                issue = payload["objection"]
                reply["objection_ids"] = [issue["id"]]
                if issue["status"] == "UNDER_REVIEW":
                    return dict(reply, message_type="DISAGREE", text=f"{role}: the concern remains.",
                                assessment={"status": "UNRESOLVED", "method": "persistent_disagreement",
                                            "justification": "The alternative has not been tested."})
                if payload["target_claims"][0]["author"] == role:
                    return dict(reply, message_type="REVISE", text=f"{role}: test a simpler baseline first.",
                                claims=[{"content": "Compare a simpler baseline.", "category": "methodology"}])
            if target.get("stage") == "initial":
                return dict(reply, message_type="CHALLENGE", text=f"{role}: why make the assumption?",
                            objection={"description": "The assumption is untested.", "severity": "critical",
                                       "topic": "assumptions", "required_resolution": "Compare the alternatives."})
            return dict(reply, message_type="RESPOND", text=f"{role}: consider a simpler baseline.")
        if self.barrier is not None and role in ("domain_expert", "skeptic"):
            self.barrier.wait(timeout=5)
        if not payload["debate_requested"]:
            return {"message_type": "RESPOND", "text": f"{role}: the direct answer.",
                    "missing_evidence": ["Field measurements are unavailable."]}
        claim = {"content": f"{role}: evaluate a distinct approach.", "category": "methodology"}
        if role == "alternative":
            return {"message_type": "ALTERNATIVE", "text": claim["content"], "claims": [claim],
                    "alternative": {"advantages": ["Lower cost"], "limitations": ["Less expressive"]}}
        return {"message_type": "PROPOSE", "text": claim["content"], "claims": [claim]}

    def create(self, prompt):
        job = sessions.create(prompt, "discuss", distributed=True)
        sessions.execute(job["id"])
        return sessions.get(job["id"])

    def test_chat_api_routes_simple_question_and_missing_evidence_does_not_block(self):
        handler = object.__new__(server.Handler)
        handler.path = "/api/run"
        handler.body = Mock(return_value={"prompt": "What is Ant Colony Optimization?", "interface": "chat"})
        handler.send = Mock()
        with patch.object(sessions, "launch", side_effect=sessions.execute):
            handler.post_response()
        queued, status = handler.send.call_args.args
        job = sessions.get(queued["id"])
        self.assertEqual(status, 202)
        self.assertEqual(job["status"], "completed", job["summary"])
        self.assertEqual([role for role, _, _ in self.calls], ["domain_expert"])
        self.assertEqual(job["checkpoint"]["missing_evidence"], ["Field measurements are unavailable."])
        self.assertEqual(core.paper(), self.paper)

    def test_independent_calls_overlap_and_discussion_links_real_contributions(self):
        self.barrier = threading.Barrier(2)
        job = self.create("Can we combine reinforcement learning with ACO?")
        self.assertEqual(job["status"], "completed", job["summary"])
        initial = [payload for _, payload, _ in self.calls if "route" in payload]
        self.assertEqual(len(initial), 4)
        self.assertTrue(all(not payload.get("turns") and "discussion" not in payload for payload in initial))
        utterances = {turn["id"]: turn for turn in job["turns"]}
        for stage, preceding in (("challenge", "initial"), ("response", "challenge"), ("reassess", "response")):
            stage_turns = [turn for turn in utterances.values() if turn["stage"] == stage]
            self.assertTrue(stage_turns)
            for turn in stage_turns:
                target = utterances[turn["reply_to"]]
                self.assertEqual(target["stage"], preceding)
                self.assertNotEqual(turn["agent_id"], target["agent_id"])
        self.assertEqual(job["turns"][-1]["role"], "Synthesizer")
        self.assertEqual(job["inquiry"]["convergence"]["outcome"], "reasoned_disagreement")
        objection = next(iter(job["reasoning"]["objections"].values()))
        self.assertEqual(objection["status"], "UNRESOLVED")
        self.assertTrue(objection["responses"])
        self.assertTrue(objection["reviews"])
        self.assertTrue(any(edge["relationship"] == "revises" for edge in job["reasoning"]["edges"]))
        self.assertTrue(any(event["kind"] == "inquiry_schedule" and event.get("target_id") for event in job["activity"]))
        self.assertIn(("skeptic", "fixture/skeptic"), {(role, model) for role, _, model in self.calls})
        self.assertEqual(job["calls"], len(self.calls))
        self.assertEqual(core.paper(), self.paper)

    def test_paused_opening_retries_with_noisy_provider_fields(self):
        self.transport.side_effect = lambda *args, **kwargs: {"text": "No usable claims."}
        job = self.create("How could we design a fair comparison?")
        self.assertEqual(job["status"], "paused")
        self.assertEqual(job["turns"], [])

        def noisy_opening(provider, role, system, payload, **options):
            if "route" not in payload:
                return self.respond(provider, role, system, payload, **options)
            self.assertIn("No peer contributions exist yet", system)
            self.assertNotIn("supporting_message_ids", system)
            claim = {"content": f"{role}: compare both activities at the same time.", "category": "methodology"}
            return {
                "claims": [claim],
                "target_claim_ids": ["claim-from-another-session"],
                "objection_ids": ["made-up-objection"],
                "objection": {},
                "missing_evidence": "We have no pretest results.",
                "evidence_refs": None,
            }

        self.transport.side_effect = noisy_opening
        sessions.control(job["id"], "continue_pending")
        sessions.execute(job["id"])
        saved = sessions.get(job["id"])
        self.assertEqual(saved["status"], "completed", saved["summary"])
        openings = [turn for turn in saved["turns"] if turn.get("stage") == "initial"]
        self.assertEqual(len(openings), 4)
        self.assertTrue(all(turn["message_type"] == "PROPOSE" for turn in openings))
        self.assertTrue(all(not (turn["target_claim_ids"] or turn["objection_ids"]) for turn in openings))
        self.assertTrue(any(turn.get("stage") == "challenge" for turn in saved["turns"]))

    def test_invitation_and_failed_synthesis_resume_without_rerunning_completed_turns(self):
        job = self.create("What is ACO?")
        sessions.control(job["id"], "invite", "skeptic")
        self.fail_synthesis = True
        sessions.execute(job["id"])
        paused = sessions.get(job["id"])
        self.assertEqual(paused["status"], "paused", paused["summary"])
        self.assertEqual(paused["inquiry"]["plan"]["roles"], ["domain_expert", "skeptic"])
        self.assertTrue(paused["inquiry"]["context"]["prior_round_summary"])
        self.fail_synthesis = False
        count = len(self.calls)
        sessions.control(job["id"], "continue_pending")
        sessions.execute(job["id"])
        resumed = sessions.get(job["id"])
        self.assertEqual(resumed["status"], "completed", resumed["summary"])
        self.assertEqual([role for role, _, _ in self.calls[count:]], ["synthesis"])
        self.assertEqual(resumed["turns"][:-1], paused["turns"])

    def test_resume_retries_failed_challenge_and_keeps_synthesis_with_optional_decision_errors(self):
        def unavailable(provider, role, system, payload, **options):
            if role == "skeptic" and "reply_to" in payload or role == "synthesis":
                raise providers.ProviderError("Fixture unavailable", status=503)
            return self.respond(provider, role, system, payload, **options)

        self.transport.side_effect = unavailable
        job = self.create("How could we fairly compare these designs?")
        self.assertEqual(job["status"], "paused", job["summary"])
        self.assertTrue(any(key.startswith("skeptic:challenge:") for key in job["inquiry"]["failures"]))
        completed = [turn["id"] for turn in job["turns"]]

        def repaired(provider, role, system, payload, **options):
            result = self.respond(provider, role, system, payload, **options)
            if role == "skeptic" and "reply_to" in payload:
                result["content"] = result.pop("text")
            if role == "synthesis":
                result["decisions"][0]["uncertainty"] = "The study may not generalize."
                result["decisions"].append({"proposal": "Ignore this proposal.",
                                            "uncertainty": ["Question"] * 9,
                                            "supporting_message_ids": ["a-foreign-message"]})
            return result

        count = len(self.calls)
        self.transport.side_effect = repaired
        sessions.control(job["id"], "continue_pending")
        sessions.execute(job["id"])
        resumed = sessions.get(job["id"])
        self.assertEqual(resumed["status"], "completed", resumed["summary"])
        self.assertEqual([turn["id"] for turn in resumed["turns"][:len(completed)]], completed)
        self.assertTrue(all("route" not in payload for _, payload, _ in self.calls[count:]))
        self.assertTrue(any(turn.get("stage") == "challenge" and turn.get("agent_id") == "skeptic"
                            for turn in resumed["turns"][len(completed):]))
        decisions = list(resumed["reasoning"]["decisions"].values())
        self.assertEqual(len(decisions), 1)
        self.assertEqual(decisions[0]["uncertainty"], ["The study may not generalize."])
        self.assertEqual(resumed["activity"][-2]["discarded_decisions"], 1)

    def test_failed_participant_leaves_partial_result(self):
        def respond(provider, role, system, payload, **options):
            if role == "skeptic":
                raise providers.ProviderError("Fixture unavailable", status=503)
            return self.respond(provider, role, system, payload, **options)

        self.transport.side_effect = respond
        job = self.create("Brainstorm a comparison of the algorithms")
        self.assertEqual(job["status"], "completed", job["summary"])
        self.assertIn("skeptic:initial", job["inquiry"]["failures"])
        self.assertIn("unavailable", job["summary"])

    def test_peer_turn_and_synthesis_recover_automatically_with_smaller_format(self):
        def reply(provider, role, system, payload, **options):
            if role == "skeptic" and payload.get("reply_to", {}).get("stage") == "initial":
                if "Ask one concrete question" in system:
                    return {"text": "What would distinguish the activities from differences between cohorts?"}
                return {"text": ""}
            if role == "synthesis":
                if "Return only {text:string}" in system:
                    return {"text": "The designs need a common comparison."}
                return {"text": None}
            return self.respond(provider, role, system, payload, **options)

        self.transport.side_effect = reply
        job = self.create("How could we design a fair comparison?")
        self.assertEqual(job["status"], "completed", job["summary"])
        self.assertEqual(job["inquiry"]["failures"], {})
        question = next(t for t in job["turns"] if t["agent_id"] == "skeptic" and t["message_type"] == "QUESTION")
        proposal = next(t for t in job["turns"] if t["id"] == question["responding_to"])
        response = next(t for t in job["turns"] if t.get("responding_to") == question["id"])
        self.assertEqual((proposal["agent_id"], proposal["stage"]), ("domain_expert", "initial"))
        self.assertEqual(response["agent_id"], proposal["agent_id"])
        self.assertEqual(job["turns"][-1]["message_type"], "SYNTHESIZE")
        self.assertTrue(any(event["kind"] == "inquiry_schedule" and "Retry" in event["message"]
                            for event in job["activity"]))

    def test_parallel_attempts_share_the_window_budget(self):
        with patch.dict(os.environ, {"DPR_CALL_LIMIT": "1"}):
            job = self.create("Brainstorm competing approaches")
        self.assertEqual(job["status"], "completed", job["summary"])
        self.assertEqual(job["inquiry"]["convergence"]["outcome"], "budget_termination")
        self.assertEqual(job["calls"], 1)
        self.assertEqual(len(job["turns"]), 1)
        self.assertEqual(len(self.calls), 1)

    def test_scholar_intervention_addresses_a_role_and_keeps_decisions_human(self):
        job = self.create("Can we combine two approaches?")
        decision = next(iter(job["reasoning"]["decisions"]))
        self.assertEqual(job["reasoning"]["decisions"][decision]["acceptance"], "pending")
        sessions.control(job["id"], "accept_decision", decision)
        sessions.control(job["id"], "remove_agent", "skeptic")
        target = next(turn for turn in job["turns"] if turn["agent_id"] == "domain_expert")
        sessions.control(job["id"], "turn", "Explain that claim more simply.", reply_to=target["id"],
                         recipient="domain_expert", message_type="QUESTION")
        count = len(self.calls)
        sessions.execute(job["id"])
        revised = sessions.get(job["id"])
        self.assertEqual(revised["status"], "completed", revised["summary"])
        self.assertEqual([role for role, _, _ in self.calls[count:]], ["domain_expert"])
        scholar, response = revised["turns"][-2:]
        self.assertEqual(scholar["responding_to"], target["id"])
        self.assertEqual(response["responding_to"], scholar["id"])
        self.assertEqual(revised["reasoning"]["decisions"][decision]["acceptance"], "accepted")
        with self.assertRaisesRegex(ValueError, "not in this session"):
            sessions.control(job["id"], "turn", "Outside reply", reply_to="another-session-message")
        self.assertEqual(core.paper(), self.paper)

    def test_scholar_challenge_reopens_peer_review(self):
        job = self.create("Can we combine two approaches?")
        target = next(t for t in job["turns"] if t["agent_id"] == "domain_expert" and t.get("claim_ids"))
        sessions.control(job["id"], "turn", "What if the comparison is confounded?", reply_to=target["id"],
                         recipient="domain_expert", message_type="CHALLENGE")
        sessions.execute(job["id"])
        revised = sessions.get(job["id"])
        self.assertEqual(revised["status"], "completed", revised["summary"])
        issue = next(o for o in revised["reasoning"]["objections"].values() if o["author"] == "scholar")
        self.assertTrue(issue["responses"])
        self.assertTrue(issue["reviews"])
        self.assertNotEqual(issue["reviews"][-1]["assessor"], "scholar")
        self.assertTrue(any(d.get("requires_reassessment") for d in revised["reasoning"]["decisions"].values()))

    def test_redirect_discards_the_result_of_an_in_flight_call(self):
        arrived, release = threading.Event(), threading.Event()

        def respond(provider, role, system, payload, **options):
            if "Old objective" == payload.get("objective"):
                arrived.set()
                release.wait(timeout=8)
            return self.respond(provider, role, system, payload, **options)

        self.transport.side_effect = respond
        job = sessions.create("Old objective", "discuss", distributed=True)
        worker = threading.Thread(target=sessions.execute, args=(job["id"],))
        worker.start()
        try:
            self.assertTrue(arrived.wait(timeout=6))
            sessions.control(job["id"], "redirect", "What is the new objective?")
        finally:
            release.set()
            worker.join(timeout=8)
        sessions.execute(job["id"])
        saved = sessions.get(job["id"])
        self.assertEqual(saved["status"], "completed", saved["summary"])
        self.assertEqual([turn["role"] for turn in saved["turns"]], ["researcher", "Domain Expert"])

    def test_source_only_filters_project_passages_and_rejects_fake_quotes(self):
        source = {"id": "chosen", "title": "Selected study", "text": "The trials covered only one location."}
        core.put("evidence", source)
        core.put("evidence", {"id": "other", "title": "Other study", "text": "The trials covered ten locations."})
        job = sessions.create("Use only this paper. What are its limitations?", "discuss", source_ids=["chosen"], distributed=True)
        sessions.execute(job["id"])
        saved = sessions.get(job["id"])
        self.assertTrue(saved["inquiry"]["source_only"])
        self.assertEqual({p["source_id"] for p in saved["inquiry"]["context"]["sources"]}, {"chosen"})
        result = {"message_type": "PROPOSE", "text": "The trials covered one location.",
                  "claims": [{"content": "Only one location.", "category": "factual",
                              "evidence_refs": [{"source_id": "chosen", "passage_id": evidence.passages(source)[0]["id"],
                                                 "quote": "The trials covered ten locations."}]}]}
        with self.assertRaisesRegex(ValueError, "Quote text"):
            debate.validate(saved["inquiry"], set(), saved["reasoning"], result, "domain_expert", "initial")
        result["claims"][0]["evidence_refs"][0]["quote"] = source["text"]
        debate.validate(saved["inquiry"], set(), saved["reasoning"], result, "domain_expert", "initial")
        result["session_id"] = "other-session"
        with self.assertRaisesRegex(ValueError, "identity"):
            debate.validate(saved["inquiry"], set(), saved["reasoning"], result, "domain_expert", "initial")

    def test_proposed_experiment_cannot_resolve_an_objection(self):
        job = self.create("Can we combine both approaches?")
        graph = job["reasoning"]
        objection = next(iter(graph["objections"].values()))
        response = next(t for t in job["turns"] if t["id"] == objection["responses"][0])
        result = {"message_type": "RESOLVE", "text": "Run an experiment next.",
                  "responding_to": response["id"], "objection_ids": [objection["id"]],
                  "assessment": {"status": "RESOLVED", "method": "future_experiment", "justification": "Test it later."}}
        with self.assertRaisesRegex(ValueError, "cannot resolve"):
            debate.validate(job["inquiry"], {response["id"]}, graph, result, objection["author"], "reassess",
                            response, objection["id"])

    def test_route_selection(self):
        cases = {
            "What is Ant Colony Optimization?": "explanation",
            "Can we combine reinforcement learning with ACO?": "exploration",
            "What are the limitations of this uploaded paper?": "source_analysis",
            "Is our proposed methodology scientifically justified?": "methodology",
            "Can we conclude causation from this correlation?": "explanation",
        }
        for prompt, route in cases.items():
            self.assertEqual(inquiry.plan(prompt)[0], route)

    def test_workspace_configuration_is_project_scoped_and_snapshots_new_agents(self):
        default = sessions.workspace_settings()
        project = core.create_project("Configured project")
        with core.project_scope(project["id"]):
            configured = sessions.update_workspace_settings({
                "agents": {"skeptic": {"provider": "openrouter", "model": "fixture/alternate", "enabled": False}},
                "limits": {"contribution_limit": 2, "context_limit": 12000},
            })
            job = sessions.create("Can we compare approaches?", "discuss", distributed=True)
            self.assertEqual(job["agents"]["skeptic"]["model"], "fixture/alternate")
            self.assertIn("skeptic", job["excluded_agents"])
            self.assertEqual(job["context_limit"], 12000)
            self.assertNotIn("fixture-key", repr(configured))
            sessions.update_workspace_settings({"agents": {"skeptic": {"enabled": True, "model": "fixture/new"}}})
            self.assertEqual(sessions.get(job["id"])["agents"]["skeptic"]["model"], "fixture/alternate")
            with self.assertRaisesRegex(ValueError, "Only provider"):
                sessions.update_workspace_settings({"agents": {"skeptic": {"api_key": "forbidden"}}})
        self.assertEqual(sessions.workspace_settings(), default)

    def test_scenario_f_passage_inquiry_sends_exact_scope_and_does_not_edit(self):
        version = core.save_markdown("# Trial\n\n## Results\n\nThe method reliably improves outcomes.\n\n## Appendix\n\nPrivate scratch text.", self.paper["id"])
        section = version["sections"][0]
        block = section["blocks"][0]
        selection = {"version_id": version["id"], "section_id": section["id"], "block_id": block["id"],
                     "text": block["text"], "start": 0, "end": len(block["text"])}
        handler = object.__new__(server.Handler)
        handler.path = "/api/run"
        handler.body = Mock(return_value={"prompt": "Discuss whether this paragraph makes an unsupported scientific claim.",
                                          "interface": "chat", "selection": selection, "allow_all": True})
        handler.send = Mock()
        with patch.object(sessions, "launch", side_effect=sessions.execute):
            handler.post_response()
        queued, status = handler.send.call_args.args
        self.assertEqual(status, 202)
        job = sessions.get(queued["id"])
        self.assertEqual(job["inquiry"]["plan"]["route"], "passage_analysis")
        self.assertEqual(job["selection"], selection)
        self.assertTrue(self.calls and all(payload["document_passage"] == selection for _, payload, _ in self.calls))
        self.assertTrue(all("Private scratch text" not in repr(payload) for _, payload, _ in self.calls))
        self.assertEqual(core.paper(), version)

    def test_scenarios_a_and_c_are_direct_and_keep_the_original_question(self):
        for question in (
            "What is Ant Colony Optimization? Explain it using a simple example.",
            "Our cross-sectional study found r = 0.42 between smartphone screen time and poor sleep quality. Can we conclude that smartphone use causes poor sleep?",
        ):
            self.calls.clear()
            job = self.create(question)
            self.assertEqual(job["status"], "completed", job["summary"])
            self.assertEqual(job["inquiry"]["plan"]["route"], "explanation")
            self.assertEqual(len(self.calls), 1)
            self.assertEqual(self.calls[0][1]["objective"], question)

    def test_scenarios_b_d_e_link_debate_then_address_skeptic(self):
        core.put("evidence", {"id": "fixture-surveillance", "title": "Fixture notes",
                              "text": "The benchmark has no field validation or held-out sites."})
        job = self.create("I want to combine GAT, reinforcement learning and ACO for maritime surveillance. Critically discuss whether this methodology is justified.")
        self.assertEqual(job["status"], "completed", job["summary"])
        self.assertEqual(job["inquiry"]["convergence"]["outcome"], "reasoned_disagreement")
        self.assertTrue(any(t.get("stage") == "challenge" for t in job["turns"]))
        self.assertTrue(job["reasoning"]["objections"])
        sessions.control(job["id"], "turn", "Skeptic Agent, explain your objection more simply.")
        self.calls.clear()
        sessions.execute(job["id"])
        revised = sessions.get(job["id"])
        self.assertEqual(revised["status"], "completed", revised["summary"])
        self.assertEqual([role for role, _, _ in self.calls], ["skeptic"])
        self.assertEqual(revised["turns"][-1]["responding_to"], revised["turns"][-2]["id"])

    def test_contribution_budget_and_wire_context_budget(self):
        sessions.update_workspace_settings({"limits": {"contribution_limit": 2, "context_limit": 8000}})
        job = self.create("Can we compare different approaches?")
        self.assertEqual(job["status"], "completed", job["summary"])
        self.assertEqual(len(job["turns"]), 2)
        self.assertEqual(job["turns"][-1]["message_type"], "SYNTHESIZE")
        self.assertEqual(job["inquiry"]["convergence"]["outcome"], "budget_termination")

    def test_authentication_failure_is_not_retried_across_roles(self):
        providers_attempted = []
        with patch.dict(os.environ, {"OPEN_ROUTER_API_KEY": "alternate-fixture", "DPR_INQUIRY_WORKERS": "1"}):
            def reply(provider, role, system, payload, **options):
                providers_attempted.append(provider)
                if provider == "groq":
                    raise providers.ProviderError("Invalid credentials", status=401)
                return self.respond(provider, role, system, payload, **options)

            self.transport.side_effect = reply
            job = self.create("Can we compare different approaches?")
        self.assertEqual(job["status"], "completed", job["summary"])
        self.assertEqual(providers_attempted.count("groq"), 1)
        self.assertTrue(all(turn["provider"] == "openrouter" for turn in job["turns"]))

    def test_evidence_resolution_and_reopening_change_convergence(self):
        graph = debate.empty()
        quotation = {"source_id": "log", "passage_id": "log:0", "quote": "Both groups completed the assessment."}
        state = {"context": {"sources": [{"source_id": "log", "id": "log:0", "text": quotation["quote"]}]},
                 "plan": {"roles": ["domain_expert", "skeptic"]}}
        turns = []

        def message(message_id, author, stage, kind, target=None, claim_ids=(), objection_ids=()):
            result = dict(id=message_id, agent_id=author, stage=stage, message_type=kind,
                          responding_to=target, text="A recorded contribution.", claim_ids=[],
                          target_claim_ids=list(claim_ids), objection_ids=list(objection_ids), evidence_refs=[])
            turns.append(result)
            return result

        proposal = message("proposal", "domain_expert", "initial", "PROPOSE")
        debate.record(graph, proposal, {"claims": [{"content": quotation["quote"], "category": "factual",
                                                    "evidence_refs": [quotation]}]})
        claim_id = proposal["claim_ids"][0]
        self.assertEqual(debate.convergence(state, graph, turns)["outcome"], "conditional_convergence")

        challenge = message("challenge", "skeptic", "challenge", "CHALLENGE", proposal["id"], [claim_id])
        debate.record(graph, challenge, {"objection": {"description": "Completion needs a record.",
                                                       "required_resolution": "Show the completion log.",
                                                       "severity": "critical", "topic": "evidence"}})
        key = challenge["objection_ids"][0]
        issue = graph["objections"][key]
        self.assertEqual(issue["status"], "OPEN")
        response = message("response", "domain_expert", "response", "PROVIDE_EVIDENCE",
                           challenge["id"], [claim_id], [key])
        response["evidence_refs"] = [quotation]
        debate.record(graph, response, {}, key)
        self.assertEqual(issue["status"], "UNDER_REVIEW")
        self.assertEqual(debate.convergence(state, graph, turns)["outcome"], "insufficient_evidence")

        assessed = {"text": "The log records completion.", "message_type": "RESOLVE",
                    "responding_to": response["id"], "objection_ids": [key],
                    "assessment": {"status": "RESOLVED", "method": "evidence", "justification": "The log covers both groups."}}
        debate.validate(state, {response["id"]}, graph, assessed, "skeptic", "reassess", response, key)
        resolution = message("resolution", "skeptic", "reassess", "RESOLVE", response["id"], [claim_id], [key])
        debate.record(graph, resolution, assessed, key)
        self.assertEqual(debate.convergence(state, graph, turns)["outcome"], "supported_convergence")

        revision = message("revision", "domain_expert", "response", "REVISE", resolution["id"], [claim_id])
        debate.record(graph, revision, {"claims": [{"content": "Only a subgroup completed.", "category": "factual"}]})
        self.assertEqual(issue["status"], "REOPENED")
        self.assertEqual(debate.convergence(state, graph, turns)["outcome"], "insufficient_evidence")

    def test_repeat_detection_matches_rephrased_punctuation_without_affecting_other_roles(self):
        turns = [{"agent_id": "skeptic", "message_type": "QUESTION", "text": "Why assume equality?"}]
        self.assertTrue(debate.repeated(turns, "skeptic", "QUESTION", "WHY assume equality."))
        self.assertFalse(debate.repeated(turns, "domain_expert", "QUESTION", "Why assume equality?"))

    def test_safe_phrase_replacement_is_scoped_and_requires_approval(self):
        version = core.save_markdown("# Paper\n\n## Introduction\n\nIt affects everyday life.\n\n## Results\n\nEveryday life matters.", self.paper["id"])
        job = sessions.create("Replace 'everyday life' with 'daily life' in the introduction.", "revise", distributed=True)
        sessions.execute(job["id"])
        job = sessions.get(job["id"])
        task = job["tasks"][0]
        self.assertEqual((job["calls"], task["status"]), (0, "awaiting_approval"))
        self.assertEqual(core.paper(), version)
        sessions.decide(job["id"], task["id"], "allow", fingerprint=task["candidate_id"])
        self.assertEqual(core.paper()["sections"][0]["blocks"][0]["text"], "It affects daily life.")
        self.assertEqual(core.paper()["sections"][1], version["sections"][1])

    def test_pdf_whitespace_matches_with_the_original_passage_id(self):
        source = {"id": "paper", "text": "Existing studies typically use\n   simulated or proxy data."}
        passage = evidence.passages(source)[0]
        citation = {"source_id": source["id"], "passage_id": passage["id"], "quote": "typically use simulated or proxy data"}
        proposal = {"claims": [{"text": "A claim.", "citations": [citation]}]}
        self.assertEqual(evidence.claim_issues(proposal, [source]), [])
        citation["quote"] = "typically avoid simulated or proxy data"
        self.assertTrue(evidence.claim_issues(proposal, [source]))
