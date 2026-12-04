"""Validated discussion messages, reasoning records and next-speaker selection."""
import re

import core
import evidence
import governance

CATEGORIES = set("background factual interpretation assumption hypothesis methodology unverified_observation empirical_observation".split())
SEVERITY = {"minor": 0, "major": 1, "critical": 2}
OPEN_TYPES = {"CHALLENGE", "COUNTER", "DISAGREE", "REQUEST_EVIDENCE"}
TERMINAL = {"RESOLVED", "UNRESOLVED"}
METHODS = {"reasoning", "evidence", "revised_proposal", "future_experiment", "persistent_disagreement"}
CLAIM_FORMAT = (
    "A claim object has content and category, with optional assumptions (up to 4 strings) and evidence_refs. "
    "Valid categories: background, factual, interpretation, assumption, hypothesis, methodology, "
    "unverified_observation, empirical_observation. A proposed experiment is a methodology. "
    "Each evidence reference has source_id, passage_id and an exact quote from the supplied passage. "
)


def response_instructions(stage, multi=False, has_objection=False):
    limits = "Keep text concise. Omit optional fields when empty; do not send nulls or placeholder objects. "
    if stage == "initial":
        if not multi:
            return ("Return a JSON object with text and, if needed, missing_evidence (up to 4 short strings). "
                    "For a source-backed answer, include claims that cite its evidence. " + CLAIM_FORMAT + limits)
        return ("Return a JSON object with text and claims (1 to 3 objects). You may also include missing_evidence "
                "(up to 4 short strings). For a competing approach, you may set message_type to ALTERNATIVE and include "
                "an alternative object with advantages and limitations (short string arrays). "
                "No peer contributions exist yet. Express reservations in text or claim assumptions. "
                "Do not create reply links, target IDs, formal objections, assessments or decisions at this stage. "
                + CLAIM_FORMAT + limits)
    if stage == "synthesis":
        return ("Return text and optional agreements, disagreements and missing_evidence (up to 8 short strings each). "
                "You may also include decisions (up to 4 objects with a short proposal, uncertainty as an array of "
                "up to 8 short strings, and supporting_message_ids copied from the supplied discussion). " + limits)
    instructions = (
        "Return text, message_type and responding_to (copy reply_to.id). Use target_claim_ids only for claims "
        "you actually address from target_claims. Optional missing_evidence is an array of up to 4 short strings. "
        "For PROVIDE_EVIDENCE include evidence_refs. For a new or revised proposal include claims (1 to 3). "
        + CLAIM_FORMAT
    )
    if has_objection:
        instructions += "Set objection_ids to an array containing the supplied objection.id only. Do not create another objection. "
        if stage == "reassess":
            instructions += ("Include assessment with status (RESOLVED, PARTIALLY_ADDRESSED or UNRESOLVED), "
                             "method (reasoning, evidence, revised_proposal, future_experiment or persistent_disagreement), "
                             "and a short justification. Use RESOLVE only for a resolved issue. ")
    elif stage == "challenge":
        instructions += ("For CHALLENGE, COUNTER or DISAGREE, select a claim ID and include objection with "
                         "description, severity (minor, major, critical), required_resolution, and topic "
                         "(methodology, evidence, assumptions, alternatives). For ALTERNATIVE, provide an "
                         "alternative object with advantages and limitations as short string arrays. ")
    return instructions + limits


def recovery_instructions(stage, has_objection):
    if stage == "challenge":
        return "Return only {text:string}. Ask one concrete question that tests the addressed claim. Keep the question under 80 words."
    if stage == "response":
        return "Return only {text:string}. Answer the addressed question or objection directly in up to 100 words."
    if stage == "reassess" and has_objection:
        return ("Return text and assessment with status (RESOLVED, PARTIALLY_ADDRESSED or UNRESOLVED), "
                "method (reasoning, evidence, revised_proposal, future_experiment or persistent_disagreement), "
                "and justification. Keep the assessment open unless the preceding response addresses the concern.")
    if stage == "synthesis":
        return "Return only {text:string}. Summarize what the recorded discussion supports and which issues remain open."
    return None


def normalize_opening(result, multi):
    """Keep only the fields an independent contribution can establish."""
    clean = {key: value for key, value in result.items() if value is not None and key in (
        "text", "content", "message_type", "claims", "evidence_refs", "alternative", "missing_evidence",
    )}
    if not clean.get("text") and isinstance(clean.get("content"), str):
        clean["text"] = clean["content"]
    clean.pop("content", None)
    if not clean.get("text") and isinstance(clean.get("claims"), list):
        claims = clean["claims"]
        if claims and all(isinstance(item, dict) and string(item.get("content"), 1600) for item in claims):
            clean["text"] = "\n\n".join(item["content"] for item in claims)
    clean.setdefault("message_type", "PROPOSE" if multi else "RESPOND")
    if isinstance(clean.get("missing_evidence"), str):
        clean["missing_evidence"] = [clean["missing_evidence"]] if clean["missing_evidence"].strip() else []
    return clean


def normalize_synthesis(result, available):
    """Keep the synthesis even if a provider cannot format optional proposals."""
    clean = {key: value for key, value in result.items() if value is not None and key in (
        "text", "agreements", "disagreements", "missing_evidence",
    )}
    clean["message_type"] = "SYNTHESIZE"
    for field in ("agreements", "disagreements", "missing_evidence"):
        values = clean.get(field, [])
        if isinstance(values, str):
            values = [values]
        if isinstance(values, list):
            clean[field] = list(dict.fromkeys(value.strip() for value in values if string(value)))[:8]
        else:
            clean.pop(field, None)

    proposals = result.get("decisions")
    if proposals is None:
        return clean
    clean["decisions"] = []
    for proposal in proposals if isinstance(proposals, list) else ():
        if len(clean["decisions"]) == 4:
            break
        if not isinstance(proposal, dict):
            continue
        candidate = {key: proposal[key] for key in ("proposal", "uncertainty", "supporting_message_ids") if key in proposal}
        uncertainty = candidate.get("uncertainty")
        if isinstance(uncertainty, str):
            candidate["uncertainty"] = [uncertainty]
        elif uncertainty is None:
            candidate.pop("uncertainty", None)
        try:
            validate_decision(candidate, available)
        except ValueError:
            continue
        clean["decisions"].append(candidate)
    discarded = len(proposals) - len(clean["decisions"]) if isinstance(proposals, list) else 1
    if discarded:
        clean["discarded_decisions"] = discarded
    return clean


def empty():
    return dict(claims={}, objections={}, alternatives={}, decisions={}, edges=[])


def string(value, limit=700):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= limit


def rows(value, field, limit=8):
    items = value.get(field, [])
    if not isinstance(items, list) or len(items) > limit:
        raise ValueError(f"Provide at most {limit} entries in {field}")
    return items


def strings(value, field):
    items = rows(value, field)
    if not all(string(item) for item in items):
        raise ValueError(f"Use short nonempty strings in {field}")
    return items


def ids(value, field, known):
    items = rows(value, field)
    if any(not isinstance(item, str) or item not in known for item in items) or len(items) != len(set(items)):
        raise ValueError(f"Invalid or duplicate {field}; use only IDs from this discussion")
    return items


def validate_decision(decision, available):
    if not isinstance(decision, dict) or not string(decision.get("proposal")):
        raise ValueError("A proposed decision requires proposal text")
    if not ids(decision, "supporting_message_ids", available):
        raise ValueError("Link each proposed decision to its supporting discussion")
    strings(decision, "uncertainty")


def allowed(stage):
    return {
        "initial": {"PROPOSE", "ALTERNATIVE", "RESPOND"},
        "challenge": {"CHALLENGE", "QUESTION", "SUPPORT", "COUNTER", "ALTERNATIVE", "REQUEST_EVIDENCE", "DISAGREE", "PROVIDE_EVIDENCE"},
        "response": {"RESPOND", "SUPPORT", "COUNTER", "PROVIDE_EVIDENCE", "REVISE", "CONCEDE", "DISAGREE"},
        "reassess": {"RESOLVE", "DISAGREE", "QUESTION", "REQUEST_EVIDENCE"},
        "synthesis": {"SYNTHESIZE"},
    }[stage]


def validate(state, available, graph, result, agent, stage, target=None, objection=None):
    if not isinstance(result, dict) or not string(result.get("text"), 6500):
        raise ValueError("Provide substantive contribution text")
    kind = result.get("message_type")
    if not isinstance(kind, str) or kind not in allowed(stage):
        raise ValueError("Allowed message types: " + ", ".join(sorted(allowed(stage))))
    if target:
        if result.get("responding_to") != target["id"]:
            raise ValueError("Copy the addressed message ID into responding_to")
        if "recipient_agent_id" in result and result["recipient_agent_id"] != target.get("agent_id"):
            raise ValueError("The recipient must own the addressed message")
    elif result.get("responding_to") or result.get("recipient_agent_id"):
        raise ValueError("This contribution has no addressed message")
    if any(key in result for key in ("session_id", "message_id", "agent_id", "agent_role", "created_at")):
        raise ValueError("Message identity, author and timestamp are assigned by DPR")
    claim_ids = ids(result, "target_claim_ids", graph["claims"])
    if target:
        reachable = set(target.get("claim_ids", [])) | set(target.get("target_claim_ids", []))
        if objection:
            reachable.update(graph["objections"][objection]["target_claim_ids"])
        if not set(claim_ids) <= reachable:
            raise ValueError("Target only claims involved in the addressed contribution or objection")
    if stage == "initial" and not target and claim_ids:
        raise ValueError("Independent initial contributions cannot target other claims")
    objection_ids = ids(result, "objection_ids", graph["objections"])
    if objection and objection_ids != [objection]:
        raise ValueError("Copy the scheduled objection ID into objection_ids")
    if not objection and objection_ids and not (
            target and set(objection_ids) <= set(target.get("objection_ids", [])) and kind in OPEN_TYPES):
        raise ValueError("These objections are outside the addressed discussion")
    for field in ("missing_evidence", "agreements", "disagreements"):
        strings(result, field)
    passages = {(p["source_id"], p["id"]): p["text"] for p in state["context"]["sources"]}

    def evidence_refs(item):
        refs = rows(item, "evidence_refs")
        for ref in refs:
            if not isinstance(ref, dict) or not all(isinstance(ref.get(k), str) for k in ("source_id", "passage_id", "quote")):
                raise ValueError("Evidence references require a supplied source, passage and quotation")
            passage = passages.get((ref["source_id"], ref["passage_id"]))
            if passage is None or len(ref["quote"]) > 1600 or not evidence.quote_matches(ref["quote"], passage):
                raise ValueError("Quote text must match a passage supplied in this discussion")
        return refs

    refs = evidence_refs(result)
    claims = rows(result, "claims", 4)
    for claim in claims:
        if (not isinstance(claim, dict) or not string(claim.get("content"), 1600)
                or not isinstance(claim.get("category"), str) or claim["category"] not in CATEGORIES):
            raise ValueError("Each claim needs content and a supported category")
        strings(claim, "assumptions")
        support = evidence_refs(claim)
        if state.get("source_only") and claim["category"] == "background":
            raise ValueError("In source-only mode attribute background to a supplied passage or omit it")
        if (state.get("source_only") and claim["category"] in {"factual", "interpretation", "empirical_observation"}
                or claim["category"] == "empirical_observation") and not support:
            raise ValueError("Supply verified project passages for sourced facts or empirical observations")
    if kind in {"PROPOSE", "REVISE", "ALTERNATIVE"} and not claims:
        raise ValueError("A proposal, revision or alternative needs at least one structured claim")
    if stage == "initial" and len(state["plan"]["roles"]) > 1 and not claims:
        raise ValueError("Provide at least one initial claim the other participants can address")
    if kind == "REVISE" and (not claim_ids or any(graph["claims"][key]["author"] != agent for key in claim_ids)):
        raise ValueError("Revise only your own explicitly referenced claim")
    if kind == "PROVIDE_EVIDENCE" and not refs:
        raise ValueError("Provide a verified quotation or respond with the evidence gap")
    concern = result.get("objection")
    if concern is not None:
        if (kind not in OPEN_TYPES or not claim_ids or objection or not isinstance(concern, dict)
                or concern.get("severity") not in tuple(SEVERITY)
                or concern.get("topic") not in ("methodology", "evidence", "assumptions", "alternatives")
                or not string(concern.get("description")) or not string(concern.get("required_resolution"))):
            raise ValueError("An objection needs a target claim, severity, topic, description and required resolution")
    if stage == "challenge" and kind in {"CHALLENGE", "COUNTER", "DISAGREE"} and concern is None and not objection_ids:
        raise ValueError("Open a structured objection or explicitly reopen an addressed objection")
    assessment = result.get("assessment")
    if stage == "reassess" and objection:
        if (not isinstance(assessment, dict) or assessment.get("status") not in ("RESOLVED", "PARTIALLY_ADDRESSED", "UNRESOLVED")
                or assessment.get("method") not in tuple(METHODS) or not string(assessment.get("justification"))):
            raise ValueError("Assess the response with a status, resolution method and justification")
        if (kind == "RESOLVE") != (assessment["status"] == "RESOLVED"):
            raise ValueError("Use RESOLVE only for a resolved objection")
        if kind == "RESOLVE":
            method = assessment["method"]
            if method in {"future_experiment", "persistent_disagreement"}:
                raise ValueError("Future work or disagreement cannot resolve an objection")
            if method == "evidence" and not (refs or target.get("evidence_refs") or any(
                    graph["claims"][key]["evidence_refs"] for key in target.get("claim_ids", []))):
                raise ValueError("An evidence resolution needs verified supporting passages")
            if method == "revised_proposal":
                addressed = graph["objections"][objection]["target_claim_ids"]
                if target.get("message_type") not in {"REVISE", "CONCEDE"} or any(
                        key not in target.get("target_claim_ids", []) or graph["claims"][key]["status"] == "active"
                        for key in addressed):
                    raise ValueError("A revision resolution requires a recorded revision or withdrawal of the disputed claims")
            if method == "reasoning" and graph["objections"][objection]["topic"] == "evidence":
                raise ValueError("An empirical evidence objection needs evidence, revision or an open assessment")
    elif assessment is not None or kind == "RESOLVE":
        raise ValueError("Resolution is only permitted when evaluating a recorded objection response")
    alternative = result.get("alternative")
    if kind == "ALTERNATIVE":
        if not isinstance(alternative, dict):
            raise ValueError("An alternative needs advantages and limitations")
        strings(alternative, "advantages")
        strings(alternative, "limitations")
    decisions = rows(result, "decisions", 4)
    if decisions and stage != "synthesis":
        raise ValueError("Proposed decisions belong in synthesis")
    for decision in decisions:
        validate_decision(decision, available)


def edge(graph, left, relation, right):
    graph["edges"].append(dict(source=left, relationship=relation, target=right))


def record(graph, turn, result, objection=None):
    message_id = turn["id"]
    kind = turn["message_type"]
    target = turn["responding_to"]
    author = turn["agent_id"]
    if target:
        edge(graph, message_id, "responds_to", target)
    for claim in turn["target_claim_ids"]:
        relation = {"SUPPORT": "supports", "PROVIDE_EVIDENCE": "supports", "CHALLENGE": "challenges",
                    "COUNTER": "contradicts", "DISAGREE": "contradicts"}.get(kind, "depends_on")
        edge(graph, message_id, relation, claim)
    for spec in result.get("claims", []):
        key = core.uid()
        item = dict(id=key, author=author, message_id=message_id, content=spec["content"], category=spec["category"],
                    assumptions=spec.get("assumptions", []), evidence_refs=spec.get("evidence_refs", []), status="active", revisions=[])
        graph["claims"][key] = item
        turn["claim_ids"].append(key)
        edge(graph, key, "depends_on", message_id)
        if kind == "REVISE":
            for prior in turn["target_claim_ids"]:
                graph["claims"][prior]["status"] = "superseded"
                graph["claims"][prior]["revisions"].append(key)
                edge(graph, key, "revises", prior)
                edge(graph, key, "supersedes", prior)
    if kind == "CONCEDE":
        for claim in turn["target_claim_ids"]:
            if graph["claims"][claim]["author"] == author:
                graph["claims"][claim]["status"] = "withdrawn"
    if result.get("objection"):
        spec = result["objection"]
        key = core.uid()
        graph["objections"][key] = dict(id=key, author=author, message_id=message_id, target_claim_ids=turn["target_claim_ids"],
                                       description=spec["description"], severity=spec["severity"], topic=spec["topic"],
                                       required_resolution=spec["required_resolution"], responses=[], reviews=[], status="OPEN")
        turn["objection_ids"].append(key)
        for claim in turn["target_claim_ids"]:
            edge(graph, key, "challenges", claim)
    if objection:
        issue = graph["objections"][objection]
        if turn["stage"] == "response":
            issue["responses"].append(message_id)
            issue["status"] = "UNDER_REVIEW"
        elif turn["stage"] == "reassess":
            review = {key: result["assessment"][key] for key in ("status", "method", "justification")}
            review.update(message_id=message_id, assessor=author)
            issue["reviews"].append(review)
            issue["status"] = review["status"]
            if issue["status"] == "RESOLVED":
                edge(graph, message_id, "resolves", objection)
    for issue in graph["objections"].values():
        revised = kind in {"REVISE", "CONCEDE"} and set(issue["target_claim_ids"]) & set(turn["target_claim_ids"])
        reopened = not objection and issue["id"] in result.get("objection_ids", []) and kind in OPEN_TYPES
        if issue["id"] != objection and (revised or reopened):
            issue.update(status="REOPENED", message_id=message_id)
            edge(graph, message_id, "challenges", issue["id"])
    if kind == "ALTERNATIVE":
        graph["alternatives"][message_id] = dict(
            advantages=result["alternative"].get("advantages", []), limitations=result["alternative"].get("limitations", []),
            author=author, message_id=message_id, content=turn["text"], claim_ids=turn["claim_ids"], objection_ids=turn["objection_ids"])
    for decision in result.get("decisions", []):
        key = core.uid()
        graph["decisions"][key] = dict(proposal=decision["proposal"], uncertainty=decision.get("uncertainty", []),
                                       supporting_message_ids=decision["supporting_message_ids"], id=key,
                                       message_id=message_id, acceptance="pending")
        for source in decision["supporting_message_ids"]:
            edge(graph, key, "depends_on", source)


def select(state, graph, turns, roles, eligible, repeat_limit=2):
    recent = [turn["agent_id"] for turn in turns[-3:] if turn.get("stage") != "initial"]
    indexed = {turn["id"]: turn for turn in turns}
    proposals = []
    attempted = state.get("attempted", [])

    def offer(agent, stage, target, reason, priority, objection=None):
        if agent not in eligible or agent == target.get("agent_id"):
            return
        if stage == "challenge" and sum(
                turn.get("stage") == "challenge" and turn.get("agent_id") == agent
                and turn.get("recipient_agent_id") == target.get("agent_id") for turn in turns) >= repeat_limit:
            return
        key = ":".join((agent, stage, target["id"], objection or ""))
        if key not in attempted:
            proposals.append(dict(agent=agent, stage=stage, target=target, reason=reason, objection=objection, key=key, priority=priority - 6 * recent.count(agent)))

    for turn in turns:
        addressed_scholar = turn.get("agent_id") == "scholar" and turn.get("recipient_agent_id")
        asks_peer = turn.get("message_type") == "REQUEST_EVIDENCE" or (
            turn.get("agent_id") != "scholar" and turn.get("message_type") == "QUESTION")
        if (asks_peer or addressed_scholar) and not turn.get("objection_ids"):
            recipient = turn.get("recipient_agent_id")
            if turn["message_type"] == "REQUEST_EVIDENCE" and "evidence" in eligible:
                recipient = "evidence" if turn["agent_id"] != "scholar" or not recipient else recipient
            offer(recipient or next(iter(roles), None), "response", turn, "An addressed question is awaiting a reply", 110)
    for key, issue in graph["objections"].items():
        if issue["status"] in TERMINAL or issue["message_id"] not in indexed:
            continue
        target = indexed[issue["message_id"]]
        priority = 80 + 10 * SEVERITY[issue["severity"]]
        if issue["status"] == "UNDER_REVIEW":
            response = indexed.get(issue["responses"][-1]) if issue["responses"] else None
            if response:
                reviewer = issue["author"] if issue["author"] in eligible else (
                    "evidence" if issue["topic"] == "evidence" else "methodologist" if issue["topic"] == "methodology" else "skeptic")
                if reviewer not in eligible or reviewer == response["agent_id"]:
                    reviewer = next((role for role in eligible if role != response["agent_id"]), None)
                offer(reviewer, "reassess", response, f"Reassess {issue['severity']} {issue['topic']} objection", priority, key)
        elif issue["status"] != "PARTIALLY_ADDRESSED":
            claim_author = graph["claims"][issue["target_claim_ids"][0]]["author"]
            specialist = {"methodology": "methodologist", "evidence": "evidence", "alternatives": "alternative"}.get(issue["topic"], "domain_expert")
            assignee = target.get("recipient_agent_id") if target.get("agent_id") == "scholar" and target.get("recipient_agent_id") in eligible else specialist if issue["topic"] in {"evidence", "methodology", "alternatives"} and specialist in eligible and specialist != issue["author"] else claim_author
            if assignee not in eligible or assignee == target.get("agent_id"):
                assignee = next((role for role in eligible if role != target.get("agent_id")), None)
            offer(assignee, "response", target, f"Address {issue['severity']} {issue['topic']} objection", priority, key)
    initial = [turn for turn in turns if turn.get("stage") == "initial"]
    for agent in ("skeptic", "methodologist", "evidence", "alternative", "domain_expert"):
        if agent not in roles or any(turn.get("agent_id") == agent and turn.get("stage") != "initial" for turn in turns):
            continue
        peers = [turn for turn in initial if turn["agent_id"] != agent and turn.get("claim_ids")]
        if not peers:
            continue
        def priority(turn):
            claims = [graph["claims"][key] for key in turn["claim_ids"]]
            relevant = (agent == "evidence" and any(c["category"] in {"factual", "empirical_observation", "unverified_observation"} and not c["evidence_refs"] for c in claims)
                        or agent == "methodologist" and any(c["category"] in {"hypothesis", "methodology"} for c in claims)
                        or agent == "alternative" and not graph["alternatives"])
            return (bool(relevant), turn["agent_id"] == "domain_expert")
        target = max(peers, key=priority)
        relevance = priority(target)[0]
        if relevance or agent == "skeptic" or not any(t.get("stage") == "challenge" for t in turns):
            offer(agent, "challenge", target, "Review a claim that matches the role" if relevance else "Test the strongest initial proposal", 50 if relevance else 35)
    return governance.choose(state, proposals, eligible, turns)


def convergence(state, graph, turns, terminal=None):
    message_ids = {t["id"] for t in turns}
    involved_claims = {key for t in turns for key in (*t.get("claim_ids", []), *t.get("target_claim_ids", []))}
    involved_objections = {key for t in turns for key in t.get("objection_ids", [])}
    active = [c for c in graph["claims"].values() if c["id"] in involved_claims and c["status"] == "active"]
    scope = [o for o in graph["objections"].values() if o["id"] in involved_objections or o["message_id"] in message_ids]
    open_issues = [o for o in scope if o["status"] != "RESOLVED"]
    gaps = list(dict.fromkeys(gap for turn in turns for gap in turn.get("missing_evidence", [])))
    unsupported = [c["id"] for c in active if c["category"] in {"factual", "unverified_observation"} and not c["evidence_refs"]]
    assumptions = list(dict.fromkeys(a for c in active for a in c["assumptions"]))
    if terminal:
        outcome = terminal
    elif state.get("repetitions", 0) >= state.get("repeat_limit", 2):
        outcome = "stalled_discussion"
    elif gaps or unsupported or (state.get("source_only") and not state.get("context", {}).get("sources")) or any(o["topic"] == "evidence" for o in open_issues):
        outcome = "insufficient_evidence"
    elif any(o["severity"] in {"critical", "major"} for o in open_issues):
        outcome = "reasoned_disagreement"
    elif not open_issues and active and not assumptions and not state.get("failures") and all(
            c["category"] in {"factual", "interpretation", "empirical_observation"} and c["evidence_refs"] for c in active
    ) and any(o["status"] == "RESOLVED" for o in scope):
        outcome = "supported_convergence"
    else:
        outcome = "conditional_convergence"
    return dict(outcome=outcome, unresolved=[o["id"] for o in open_issues],
                addressed=[o["id"] for o in scope if o["status"] == "RESOLVED"],
                unsupported_claims=unsupported, remaining_assumptions=assumptions, missing_evidence=gaps,
                revisions=sum(len(c["revisions"]) for c in graph["claims"].values() if c["id"] in involved_claims),
                alternatives=[key for key in graph["alternatives"] if key in message_ids], repetitions=state.get("repetitions", 0))


def repeated(turns, agent, kind, text):
    normalized = re.sub(r"\W+", " ", text.casefold()).strip()
    return any(turn.get("agent_id") == agent and turn.get("message_type") == kind
               and re.sub(r"\W+", " ", turn["text"].casefold()).strip() == normalized for turn in turns)
