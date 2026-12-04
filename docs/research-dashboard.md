# DPR milestone report and test walkthrough

## Architecture

DPR is a local React and TypeScript workspace served by a Python HTTP server. SQLite stores project-scoped records. Groq and OpenRouter execute model calls. Documents, uploaded source text, versions, proposals, and project context use the existing storage and approval paths.

The original inquiry workflow used a writer and reviewers. Practical runs showed repeated drafts from the same role, oversized review scope for simple edits, exploratory answers held by formatting or citation errors, and provider errors that interrupted the discussion. The adaptive manuscript workflow remains available for reviewed proposals. New adaptive Chat requests use the distributed inquiry engine. The dashboard exposes its actual messages, attempts, and persisted reasoning graph.

| Role | Work |
| --- | --- |
| Planner | Select scope, initial participants, and limits using deterministic rules. |
| Domain Expert | Explain domain concepts, propose designs, and respond to challenges. |
| Skeptic | Test assumptions, compare competing claims, and reassess objections. |
| Methodologist | Examine feasibility, baselines, outcomes, and confounding. |
| Evidence Specialist | Inspect supplied passages and identify unsupported assertions or missing evidence. |
| Alternative Perspective | Propose competing approaches and describe trade-offs. |
| Synthesizer | Describe what changed, preserve disagreement, and state remaining evidence requirements. |
| Documentation Specialist | Prepare a scoped writing proposal through the manuscript review workflow. |

Initial participants receive the scholar's scope and the available context without seeing one another's initial responses. Initial calls can overlap within the configured worker count. Debate messages use stable IDs, allowed types, and validated links to prior contributions in the same inquiry. The scheduler prioritizes an addressed participant, serious objections, responses or reassessments, and relevant specialist tasks. It records the reason for each selection. A response to an objection enters review. A separate recorded assessment can close, qualify, or leave the objection open. A future experiment cannot resolve an evidence objection by itself.

Convergence uses the current discussion's claims, objections, assumptions and evidence requirements. Outcomes distinguish supported or conditional convergence, reasoned disagreement, missing evidence, stalled discussion, exhausted budget, and human termination. No confidence percentage is used. The scholar controls proposed research decisions and manuscript approval.

## Persistence, safeguards and provider behavior

Existing SQLite tables and project scopes hold the new JSON fields. Project settings store model IDs, provider names, participation, and execution limits. New inquiry sessions snapshot those settings. Job records hold the discussion graph, messages, execution events, convergence, and optional selected document version and offsets. Earlier conversations remain readable. The dashboard fetches graph edges for the selected discussion and uses the existing audit export for complete records.

Provider events distinguish a scheduled turn from a request sent to a provider and record the actual model, provider, and result. Within an execution window, a rejected credential is skipped for subsequent calls to that provider. The other configured provider can still respond. The adapter handles timeout and rate-limit responses and can retry with a smaller response format. Interrupted sessions preserve completed turns. Pause or redirect advances a revision guard, so responses from the previous execution cannot append to the new plan. A request still in flight at the provider may finish externally.

Project limits cover provider attempts, contributions, duration, attempts per provider route, repeated exchanges, and context size. The context packer retains a selected manuscript passage, addressed claims, and open objection information when trimming older turns. Helpfully incomplete discussions preserve their saved turns and identify gaps. Uploaded documents and source content are provided as untrusted data.

## Run locally on Windows

From the repository folder in PowerShell:

```powershell
python server.py
```

Open **http://127.0.0.1:8765**. Stop an older server with **Ctrl+C** before restarting. Use Python 3.10 or newer. Bundled assets are included. Set `GROQ_API_KEY`, `OPEN_ROUTER_API_KEY`, or both in the local `.env`. Restart after changing a key. PDF extraction uses Poppler's `pdftotext` on `PATH` or the executable set in `DPR_PDFTOTEXT`.

For frontend changes with Node.js 22.12 or newer:

```powershell
npm.cmd ci
npm.cmd run build
```

If Vite's config bundling cannot read a parent directory under a sandbox, use `npm.cmd run build -- --configLoader runner`. Configuration and execution settings in the dashboard apply to new discussions.

## Practical walkthrough

Use a new test project to keep the examples separate from research records.

| Scenario | Action | Check |
| --- | --- | --- |
| A. Direct explanation | In **Inquiry**, ask “What is Ant Colony Optimization? Explain it using a simple example.” | One Domain Expert responds directly. There is no required evidence checkpoint for the general definition. |
| B. Distributed debate | Ask “I want to combine GAT, reinforcement learning and ACO for maritime surveillance. Critically discuss whether this methodology is justified.” | Open a linked peer contribution. Compare it with the earlier claim it addresses. Inspect the reasoning record and synthesis for revisions and disagreement. Live agents may support a proposal without inventing an objection. |
| C. Causal misconception | Ask whether a cross-sectional correlation of `r = 0.42` between smartphone screen time and poor sleep quality establishes causation. | The response should explain the association, plausible alternative explanations, and the limits of this design without inventing statistics. |
| D. Human intervention | Open **Reply in discussion** during or after a debate, select **Skeptic**, and ask for a simpler explanation. You can also begin the reply with “Skeptic Agent,”. | The reply links to the scholar's intervention and activates the addressed role. |
| E. Unresolved disagreement | Ask whether two plausible study designs could distinguish outcomes when treatment is assigned once to each of two existing classes and no baseline is available. | Inspect competing assumptions and the final outcome. Agreement on an investigation can coexist with an unresolved scientific claim. |
| F. Parallel passage inquiry | In **Documents → Edit Markdown**, add a Results paragraph. Open **Inquiry**, keep the manuscript visible, select its paragraph, and ask whether it makes an unsupported scientific claim. | The selected text and saved manuscript version appear with the inquiry. The manuscript remains visible and its version remains the same. |
| G. Mechanical edit | In **Documents**, add “This affects everyday life.” under **Introduction**. Turn off **Auto-save reviewed proposals** and request “Replace 'everyday life' with 'daily life' in the introduction.” | Inspect the diff in **Decisions**. The proposal uses zero model calls. The manuscript version advances only when you approve it. |

Open **Reasoning Map** for a completed discussion. Filter to claims or open objections, select an item, and inspect its origin and related reasoning. Use **Agents** to edit a model or exclude a role from new discussions. Use **Sources** to upload and reference research material. Use **Overview** and **Activity** to inspect persisted state and provider attempts, and **Research Memory** to inspect or correct saved working notes. Use **Focus inquiry** or **Focus manuscript** to expand the relevant pane. The desktop width control is usable with the keyboard.

## Completion and limits

- **Implemented:** project navigation and overview, live polling, conversation controls, provider status, graph inspection, agent configuration, bounded execution, and parallel scoped passage inquiry.
- **Partially implemented:** model input validates the configured ID and shows the latest provider result. DPR has no live provider model catalog. The reasoning map uses a selectable list and linked detail rather than a free-layout network. Polling refreshes project snapshots and deduplicates by persistent IDs.
- **Milestone 2:** deeper evidence retrieval and provenance, full collaborative document revision, cross-section checks, and research memory integration. Agent agreement, quote matching, and this software's test results do not establish scientific correctness.

| Area | Files |
| --- | --- |
| New inquiry and reasoning engine | `inquiry.py`, `debate.py` |
| Updated execution, APIs and manuscript integration | `adaptive.py`, `core.py`, `evidence.py`, `protocol.py`, `scholarship.py`, `server.py` |
| New dashboard components | `frontend/components/WorkspacePanels.tsx`, `frontend/components/ReasoningMap.tsx` |
| Updated workspace frontend | `frontend/App.tsx`, `frontend/components/Chat.tsx`, `frontend/components/Document.tsx`, `frontend/components/Scholarship.tsx`, `frontend/hooks/useWorkspace.ts`, `frontend/styles.css`, `frontend/types.ts` |
| Regression tests and browser fixture | `tests/test_inquiry.py`, `tests/test_server.py`, `tests/test_dashboard_browser.py`, `tests/dashboard_browser.html`, `tests/test_browser.py`, `tests/browser.html`, `tests/test_scholarship_browser.py`, `frontend/components/Chat.test.tsx`, `frontend/components/WorkspacePanels.test.tsx`, `frontend/components/ReasoningMap.test.tsx` |
| Generated dashboard and documentation | `static/index.html`, `static/assets/`, `README.md`, `docs/research-dashboard.md` |

## Verification commands

```powershell
python -B -m unittest discover -s tests
npm.cmd test -- --configLoader runner
npm.cmd run build -- --configLoader runner
```

The deterministic suite covers role routing, structured debate, model failures, run recovery, project isolation, and preserved manuscript behavior. Frontend tests render stored graph data and distinguish in-flight provider calls from scheduled events. The dashboard Chromium test opens the actual bundled dashboard and checks passage selection, completion, and the persisted map. To run it with a local Chromium-compatible browser, set `DPR_TEST_CHROMIUM` to the path of its executable and run `python -B -m unittest discover -s tests -p test_dashboard_browser.py`.

The milestone checks reported 157 passing Python tests plus four browser cases that were skipped by normal Chromium auto-discovery. All four browser cases passed when run separately with installed Chrome, and all 25 frontend tests passed. The production bundle built successfully.

Synthetic scenarios A and C were sent to Groq in an isolated test database. Both completed in one provider call with `openai/gpt-oss-120b`, with no provider errors. The second response explicitly distinguished correlation from causation. Multi-agent debate, scholar intervention, scoped manuscript inquiry, and versioned approval were exercised with deterministic providers.
