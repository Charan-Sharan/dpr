# Adaptive research workflow

## Architecture and scope

The Python standard-library HTTP server dispatches project-scoped Chat, Paper, evidence, decision and history requests. React and TypeScript implement the two views. Vite compiles assets served by the same server. SQLite stores JSON records for sessions, paper versions, sources and memory. One worker per project advances a revision-guarded session. The supported deployment is one server process per database.

Originally, a peer panel successively rewrote the candidate, a separate evidence stage audited it and each panel member voted. The adaptive path reuses the same planner, evidence retrieval, selection checks, transport, session controls and version transactions. The routing and review loop lives in `adaptive.py`. Existing sessions without a saved policy continue on the legacy path. There is no SQL migration or automatic reprocessing of earlier decisions.

## Execution

```mermaid
flowchart TD
    Chat[Chat question] --> Task[Open project-scoped request]
    Paper[Paper edit or document review] --> Task
    Task --> Policy{Session policy}
    Policy -->|Legacy| Legacy[Checkpointed sequential contributions and final votes]
    Policy -->|Adaptive / fast / rigorous| Intent[Resolve intent, edit scope and base version]
    Intent --> Route{Classify scientific risk}
    Route -->|Level 1| Edit[Exact edit, template or writer]
    Route -->|Level 2 or 3| Sources[Select passages and prepare missing evidence]
    Sources -->|Study record needed| Input[Ask researcher for a specific record]
    Input -->|New evidence or instructions| Intent
    Sources --> Draft[Primary writer or sourced numerical patch]
    Edit --> Freeze[Preview patch and freeze candidate ID]
    Draft --> Freeze
    Freeze --> Checks[Validate scope, numbers changed, citations and paper version]
    Checks -->|Higher risk discovered| Escalate[Increase required review]
    Escalate --> Reviews
    Checks -->|Review required| Reviews[Each reviewer sees the same candidate and evidence]
    Reviews --> Findings{Blocking finding?}
    Checks -->|Invalid evidence or patch| Repair
    Findings -->|Missing source| Input
    Findings -->|Major or critical| Repair{Can revise within bounds?}
    Repair -->|Yes| Draft
    Repair -->|Stalled or limit| Dispute[Preserve proposal and show disagreement]
    Dispute -->|Eligible interpretation and signed-off reason| SaveCheck
    Dispute -->|Researcher requests revision| Intent
    Dispute -->|Reject| End[Close proposal]
    Checks -->|Validated simple edit| Ready[Eligible candidate]
    Findings -->|Clear or advisory only| Ready
    Ready -->|Chat or review report| Answer[Deliver answer in discussion]
    Answer -->|Use discussion in Paper| Paper
    Ready -->|Paper, manual| Decision[Inspect diff, evidence and findings]
    Decision -->|Approve| SaveCheck{Current candidate, sources and paper?}
    Decision -->|Reject| End
    Decision -->|Request revision| Intent
    Ready -->|Paper, auto-save| SaveCheck
    SaveCheck -->|Yes| Commit[Write one version and decision atomically]
    SaveCheck -->|No| Conflict[Show conflict and request fresh revision]
    Conflict --> Intent
    Draft -. routes exhausted .-> Pause[Pause with checkpoint]
    Reviews -. routes exhausted .-> Pause
    Pause -->|Explicit continuation| Resume[Resume unfinished stage]
    Resume -->|Draft already frozen| Reviews
    Resume -->|Draft unfinished| Draft
```

A whole-document review first reads 4,000-character chunks, checkpoints coverage, and synthesizes the findings before drafting the report. Evidence planning and planning calls also use the common provider router. The diagram abbreviates those failure paths.

## Classification and responsibilities

| Level | Normal path | Escalation |
| --- | --- | --- |
| 1 | Recognized unique spelling substitution or structural edit, including an exact heading rename. Generated wording receives a preservation check. | Changes to scientific terms, numeric tokens or declared factual claims trigger scientific review. Other unrestricted wording changes receive an independent meaning check. |
| 2 | Primary writer then evidence auditor. For editorial work the auditor checks preservation of meaning and intent. | Changes in scientific quantities or terminology trigger both scientific roles. |
| 3 | Primary writer or deterministic sourced patch, evidence auditor and scientific reviewer. Unknown scientific impact routes here. | Missing evidence, a blocking finding or a stale base stops automatic saving. |

An evidence auditor checks passage support and omitted assertions. A scientific reviewer examines inference, methods, uncertainty and consistency across the paper. Rigorous mode adds a clarity reviewer to qualifying rewrites. Each reviewer receives the original request, relevant paper, candidate and passages. Reviews run serially against independent inputs because the worker and provider budget share mutable checkpoints. Logical role separation can use the same underlying model.

Source references use source and passage IDs, offsets and exact quotes. Available provenance includes upload, retrieval or researcher observation, title, URL, DOI and retrieval time. Prior discussion supplies context. **Add study record** explicitly makes a researcher statement available as evidence. Source-free editorial work can proceed; study measurements need a record. An accessible matching quotation establishes that the passage exists. Interpretation is still subject to review.

## Acceptance, revision and saving

* Every reviewed candidate has a fingerprint bound to the proposal, base version, evidence snapshot, role route, panel, selection and instructions. Each required review must match it.
* Critical and major findings block automatic acceptance. Citation and scope violations are hard failures. Editorial and formatting preferences are advisory. Document validation, review passed and accepted with advice are separate outcomes.
* The primary writer receives the existing candidate and the specific unresolved findings. The default allows two revisions after the first draft. Repeating a rejected candidate or the same substantive objections stops the cycle. Changed candidates conservatively receive fresh required reviews. A researcher can explicitly request another bounded attempt.
* Paper proposals retain the original text, patch and diff. Reviewers see cross-section context for high-risk work. A coordinated patch to existing sections is applied as a single version. Ambiguous cohort matches or matches outside the authorized scope prompt clarification. Explicitly naming sections and the shared cohort permits a coordinated request. New sections and mixed structural operations retain the existing task planning and dependency mechanism.
* Manual approval and auto-save share the commit checks. A stale paper requires a fresh revision, including changes to an unrelated section. A repeated successful decision returns the existing result. Chat answers require a separate Paper request before they can be saved.
* Only fully reviewed, substantive section text with major interpretive objections can be overridden. The author supplies a reason. The candidate ID, reviews, rationale, timestamp and resulting version remain available in the audit. New factual support should be submitted as a study record and reviewed.

## Configuration and recovery

| Setting | Default | Effect |
| --- | --- | --- |
| `DPR_EXECUTION_POLICY` | `adaptive` | `fast` skips optional evidence planning for a source-free moderate rewrite or summary. `rigorous` increases moderate review coverage and may add editorial review. `legacy` preserves the peer workflow. |
| `DPR_MAX_REVISIONS` | 2 | Automated revisions per adaptive candidate attempt, 0–8. |
| `DPR_CALL_LIMIT` | 40 | Provider attempts per explicit execution window, including fallback, 1–200. |
| `DPR_TASK_TIMEOUT` | 900 seconds | Active execution window, checked before provider calls. An in-flight call has its separate HTTP timeout. |
| `DPR_ROUTE_ATTEMPTS` | 2 | Maximum tries per provider/model route, 1–3. |
| `DPR_PROVIDER_TIMEOUT` | 90 seconds | HTTP request timeout. |
| `DPR_PROVIDER`, `DPR_AGENT_N_PROVIDER`, `DPR_AGENT_N_MODEL` | Existing settings | Provider order and panel defaults. Slot 1 writes, slot 2 audits and slot 3 reviews science. Short panels reuse the last member. |

Configure these in the environment or local `.env` and restart the server. The policy, call budget, execution timeout and revision limit are stamped on new sessions. Auto-save continues to use the researcher's Paper control.

On rate limits the router observes the provider's cooldown and tries other configured routes. It retries transient or malformed output within the attempt limit, can increase a truncated output budget, and moves past authentication or credit failures. Provider exhaustion pauses the request. **Continue pending work** replenishes the call budget and preserves frozen drafts and completed reviews. A changed evidence snapshot or paper invalidates pending acceptance. Server restart recovery still requires explicit continuation.

## Evaluation and remaining constraints

Run `python3 tests/evaluate_workflow.py` for JSON-lines measurements from temporary databases and deterministic providers. The typo fixture checks the exact edit and that manual review leaves the paper unchanged. The pilot fixture checks the recorded enrollment count, its actual source passage and that Chat leaves the paper unchanged. Fixed writer responses isolate orchestration costs. The writer-only ablation disables role reviews in the harness while retaining deterministic validation.

| Fixture | Raw model | Writer with validation | Writer + auditor | Adaptive | Legacy |
| --- | ---: | ---: | ---: | ---: | ---: |
| Known typo in Notes | 1 | 0 | 0 | 0 | 9 |
| Interpret supplied pilot record in Chat | 1 | 1 | 2 | 3 | 8 |

The audit includes provider attempts and errors, response usage when supplied, an estimated input size when usage is missing, stage elapsed time, revisions, findings and researcher decisions. Cost and token measurements are unavailable from the fixture providers. Stage elapsed time can include interrupted time. Real provider latency, billed cost, scientific quality, generalization, and researcher correction rates need evaluation on real tasks with independent human grading.

Routing uses English heuristics. Passage retrieval is bounded, and exact quotes still require semantic scrutiny. Matching number words, aliases, units and related cohorts across an arbitrary manuscript remains incomplete. The worker revalidates the entire changed candidate when narrower reuse cannot be justified. Oversized exact context requires a smaller task. Full-text PDF extraction retains character offsets rather than page mappings. Live providers may resolve a routing alias differently across calls.

## Reproducible researcher walkthrough

1. In a disposable project, save a paper with **Abstract** and **Methods** both containing “Twenty participants enrolled.” Add a **Notes** section containing “Fix teh typo. Twenty laptops.”
2. In Paper, turn off auto-save and request “Replace teh with the in Notes”. Open **Decisions**. The level should be 1, the diff should change one word, and the paper should still contain the original spelling. Click **Allow** and check the new version.
3. With no study record attached, request “Change Twenty participants to Twelve participants across the paper”. Expect a request for the corrected enrollment record. In the session's Discussion controls choose **Add study record** and enter “Twelve participants enrolled. Verified from the final enrollment log.” This is a synthetic example for testing.
4. Inspect the resulting evidence and scientific reviews. When the proposal passes, inspect both section edits and allow it. Abstract and Methods should change together in one version. Notes should still mention twenty laptops. A substantive reviewer objection may instead require revision.
5. In Chat ask “What does this enrollment record establish, and what remains unknown about outcomes?” Inspect the answer and confirm the paper version. **Use discussion in Paper** should open a new request for you to submit.
6. For a conflict test, leave a proposal awaiting approval and manually edit the paper. Reopen Decisions. The old candidate should require a revision against the new version. For deterministic recovery, malformed response and override scenarios, run the controlled tests in `tests/test_adaptive.py`.

## Implementation files

| Change | Paths |
| --- | --- |
| Created | `adaptive.py`, `docs/adaptive-workflow.md`, `tests/test_adaptive.py`, `tests/evaluate_workflow.py` |
| Backend and configuration | `core.py`, `evidence.py`, `protocol.py`, `providers.py`, `scholarship.py`, `server.py`, `.env.example`, `README.md` |
| Frontend | `frontend/App.tsx`, `frontend/types.ts`, `frontend/components/Activity.tsx`, `frontend/components/Chat.tsx`, `frontend/components/ProtocolStatus.tsx`, `frontend/components/Scholarship.tsx` |
| Existing tests and browser fixtures | `tests/scholarship_browser.html`, `tests/test_browser.py`, `tests/test_scholarship.py`, `tests/test_scholarship_browser.py` |
| Production build | Updated `static/index.html`. Replaced `static/assets/index-BSm0-2UI.js` with `static/assets/index-B4K-eWSS.js`. |
