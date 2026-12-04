"""Offline paired workflow ablation. Run: python3 tests/evaluate_workflow.py"""

import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import adaptive
import core
import evidence
import providers
from test_adaptive import AdaptiveTests


def evaluate(policy, request, mode):
    case = AdaptiveTests()
    case.setUp()
    try:
        case.source()
        os.environ["DPR_EXECUTION_POLICY"] = policy if policy in ("adaptive", "legacy") else "adaptive"
        # Offline-only ablations of the independent review stage.
        roles = dict(adaptive.ROLES)
        if policy == "writer_only":
            roles = dict.fromkeys(roles, ())
        if policy == "writer_and_auditor":
            roles = {level: ("evidence_auditor",) if level > 1 else () for level in roles}
        # Hold outputs constant across workflows so call counts are directly comparable.
        observation = "Twelve participants enrolled."
        typo = mode == "revise"
        expected = "Fix the typo. Twenty laptops." if typo else observation

        def fixture(provider, role, system, payload, **kwargs):
            if "Break the user's instruction" in system and typo:
                return {
                    "tasks": [
                        dict(
                            operation="revise_section",
                            section_id=case.version["sections"][-1]["id"],
                            instruction=request,
                        )
                    ]
                }
            if role == "writer" and "block_id:null|string,text,claims" in system:
                source = payload["sources"][0]
                claims = (
                    []
                    if typo
                    else [
                        dict(
                            kind="observation",
                            text=observation,
                            citations=[
                                dict(
                                    source_id=source["source_id"], passage_id=source["id"], quote=observation
                                )
                            ],
                        )
                    ]
                )
                return dict(
                    section_id=payload["section"]["id"],
                    operation="replace_section",
                    text=expected,
                    claims=claims,
                    objections=[],
                    rationale="Applied the requested edit."
                    if typo
                    else "Enrollment is recorded in the study record.",
                )
            return case.model(provider, role, system, payload, **kwargs)

        started = time.monotonic()
        with (
            patch.object(adaptive, "ROLES", roles),
            patch.object(providers, "complete", side_effect=fixture) as transport,
        ):
            if policy == "single_model":
                proposal = providers.complete(
                    "groq",
                    "writer",
                    "Return block_id:null|string,text,claims",
                    dict(
                        objective=request,
                        section=case.version["sections"][-1],
                        sources=evidence.select(core.source_context(), request),
                    ),
                )
                job, task = dict(calls=transport.call_count), dict(status="unreviewed", proposal=proposal)
            else:
                job, task = case.run_job(request, mode)
        text = (task.get("proposal") or {}).get("text", "")
        cited = task.get("proposal", {}).get("claims", [])
        return dict(
            policy=policy,
            request=request,
            calls=job["calls"],
            status=task["status"],
            fixture_text_matches=text == expected,
            gold_observation_correct=None if typo else text == observation,
            citations_match=None
            if typo
            else bool(cited) and not evidence.claim_issues(task["proposal"], core.source_context()),
            human_quality_rating=None,
            paper_preserved=core.paper() == case.version,
            elapsed_ms=round((time.monotonic() - started) * 1000, 1),
            token_usage=None,
            cost=None,
        )
    finally:
        case.doCleanups()


if __name__ == "__main__":
    for request, mode in [
        ("Replace teh with the in Notes", "revise"),
        ("Interpret the pilot results", "discuss"),
    ]:
        for policy in ("single_model", "writer_only", "writer_and_auditor", "adaptive", "legacy"):
            print(json.dumps(evaluate(policy, request, mode)))
