# DPR Research Workspace

A local, single-researcher workspace for human-directed scholarly inquiry and document preparation, using Groq and/or OpenRouter models. Projects keep separate documents, sources, discussions, decisions, and version histories.

## DPR governance upgrade

See [governance upgrade](docs/governance-upgrade.md) for the implemented facilitator policy, scholarly scrutiny changes, tests and limitations.

## Distributed inquiry in Chat

See the [research dashboard guide](docs/research-dashboard.md) for the workspace, execution settings, and the seven milestone walkthroughs.

New Chat requests run through a deterministic Planner. A definition or basic explanation uses one Domain Expert. Exploratory design, source analysis, and methodology questions select complementary roles. In a multi-role inquiry, participants draft initial positions without seeing the others' positions. The scheduler then prioritizes addressed questions, serious objections and requests for evidence. Each contribution has a type and traceable links. A reply moves an objection to review. Closing it requires an assessment and a justification. The Synthesizer reports working agreements, unresolved disagreement and missing evidence. Working agreement does not establish scientific correctness.

Open **Discussion** to read the actual turns and their reply links. **Reasoning record** shows claims, objection assessments, alternatives and decisions requiring scholar acceptance. **Discussion controls** can address a role, remove it from future turns, redirect the request, or conclude with a synthesis. Pausing or redirecting discards any result that returns from the superseded run. Ask for source-only analysis to limit factual claims to supplied passages. **Show paper beside chat** opens the current manuscript for reference. **Use discussion in Paper** starts a separate writing request with the existing approval workflow. The full graph and scheduler events are available in **Export reasoning audit**.

New sessions store their role configuration and actual provider use in the audit. Model overrides follow the pattern `DPR_ROLE_SKEPTIC_PROVIDER=groq` and `DPR_ROLE_SKEPTIC_MODEL=<your model ID>`. Other configurable model-backed role names are `DOMAIN_EXPERT`, `METHODOLOGIST`, `EVIDENCE`, `ALTERNATIVE`, `SYNTHESIS`, and `DOCUMENTATION`. Roles without overrides use the configured provider preference and default model. Set `DPR_INQUIRY_WORKERS` to 1–5 to change the number of parallel initial calls (default 2). Restart after changing these settings.

## Adaptive research workflow

New sessions select an execution level from the request, paper scope and scientific risk. A unique known typo can reach a paper proposal without calling a model. A paragraph rewrite normally uses a writer and one reviewer. Scientific interpretation and numerical edits receive independent evidence and scientific reviews of the same frozen candidate. The audit records the route, exact proposal, findings and provider attempts.

In **Paper**, inspect the proposal and diff in **Decisions**, then allow, reject or request revision. Opt-in auto-save uses the same acceptance and version checks. An eligible interpretive dispute can be saved with an explicit researcher justification. Use **Add study record** in Discussion controls to supply missing observations and trigger fresh review.

The default allows two automated revisions and 40 provider attempts per execution window. Continuing an interrupted request preserves completed reviews. A disputed candidate requires a researcher decision or revision request. Existing sessions keep their original workflow. For the execution diagram, policies, recovery details and reproducible comparison, see the [adaptive workflow guide](docs/adaptive-workflow.md).

## Free evidence discovery

The application uses the public Crossref REST API to discover scholarly records, then attempts to retrieve accessible linked HTML, PDFs, or plain text. No search subscription or additional API key is required. Model calls still consume the configured providers' quota or credits.

Crossref is a scholarly metadata index, not a general web search engine or a full-text library. Discovery may miss relevant material, and publisher pages may provide only an abstract, access notice, or no extractable content. Search metadata and snippets are not accepted as evidence of findings. Retrieved text is labeled `retrieved_text`, not certified full text. Upload original papers when automatic retrieval is insufficient.

Each task allows at most three search queries and five document retrieval attempts across its revision cycles. Failures are recorded visibly. Retrieval is bounded by time, size, and redirects; only public HTTP(S) destinations on standard ports are allowed. The connection uses the validated address to prevent DNS rebinding. No authentication, paywall bypass, or scanned-PDF OCR is implemented.

Sources retain title, URL/DOI when available, retrieval time, and a content hash. Uploaded and retrieved sources are divided into stable passages. Relevant passages are selected for the task and its unresolved objections. Claims record their kind, source, passage identifier, and quotation. An exact quotation match establishes passage existence, not semantic support; the evidence reviewer and panel must assess interpretation and omitted claims.

Evidence changes invalidate pending approval. The current implementation conservatively binds approval to the project's source snapshot; adding even unrelated evidence may require fresh review.

## Inspecting the work

The right panel has **Discussion**, **Decisions**, **Memory**, and **Activity** tabs. Expandable task details show the route, review outcome, drafts, structured findings and retrieval failures. Historical consensus sessions retain their votes. Source passages can be inspected from proposals or the project source list. **Export reasoning audit** includes sessions, working memory, and source text/provenance.

Memory records claims, assumptions, alternatives, open questions, and researcher decisions. Corrections retain history and clear previous citation assessments. Stale claims are excluded from model memory context; other stale notes carry an explicit marker. Prior conversations and model memory are editorial context, not evidence.

Whole-document review reads each section in bounded chunks, checkpoints coverage and synthesizes the passage findings. Adaptive sessions use one reader per chunk and apply the high-risk review path to the final report. **Mark reviewed** applies only to the reviewed document version.

Complete transcripts remain stored even when model context is shortened. Large exact candidates or target sections can exceed the safe context ceiling; narrow the task in that case. The source retrieval and review process cannot guarantee detection of all errors or shared model biases.

## Start

Python 3.10+; no Python packages required. Frontend development/builds require Node.js 22.12+ and npm. PDF extraction additionally needs `pdftotext` (Poppler).

```bash
cp .env.example .env
npm ci
npm run build
python3 server.py
```

Configure `GROQ_API_KEY`, `OPEN_ROUTER_API_KEY` (or `OPENROUTER_API_KEY`) in `.env`. Either provider works alone. Placeholder keys are rejected. Existing process environment variables take precedence; restart after configuration changes. Never paste keys into the web page or commit them.

Open `http://127.0.0.1:8765`. The database defaults to `workspace.sqlite3`; set `DPR_DB` to use another location. Set `PORT` to change the port. Run one server process per database on loopback only. No authentication or multi-user authorization is provided.

For frontend development, run `npm run dev` with the Python server running. Vite proxies `/api` to port 8765. Production assets in `static/` are included so `python3 server.py` can serve the app without Node at runtime. Rebuild after frontend edits.

## Documents and projects

- **Delete chat** removes a request, its discussion, decisions, activity, and working memory; saved document edits and text already copied into other chats remain. **Delete project** removes the project and all its workspace records. Both actions ask for confirmation and require active requests to be paused or stopped. Deleting the last project creates an empty replacement. Existing backup files are not erased.
- Create and switch projects using the top bar. The URL retains the selected project. Background work stays in its originating project.
- **Edit Markdown** writes directly; a first-line `#` sets the title and `##` starts sections. Direct human edits create versions and do not run agent approval. Changed blocks lose old claim annotations.
- Writing requests can append text, replace blocks or sections, create sections, set titles, and move sections. Simple structural edits follow the paper approval policy.
- Select a unique passage within a block to request a bounded edit. Changes outside the selection are rejected. Ambiguous or cross-block selections need a narrower request.
- **Add reference** places a source mention in the prompt and prioritizes its source ID, keeping duplicate filenames distinct.
- Inspect before/after text and diffs, reject proposals, or request revision. Saved changes have version history, undo, and restore-as-new-version support.
- **Export Markdown** exports the current prose. Claim provenance remains in the reasoning audit; this version does not generate a formatted bibliography. The legacy LaTeX export endpoint remains available.

Rendering uses React Markdown with GFM support. Raw HTML is escaped and unsafe links are disabled. Images are represented by alt text; equation rendering and journal templates are not provided. PDF extraction supports text-based PDFs rather than scanned pages or structured table extraction.

## Providers

`DPR_PROVIDER=auto` tries Groq first and OpenRouter second for every request stage. Set it to `groq` or `openrouter` to change that shared preference. `DPR_GROQ_MODEL` and `DPR_OPENROUTER_MODEL` set provider-wide fallback models; they do not assign different jobs to participants. `DPR_AGENT_1_PROVIDER` / `DPR_AGENT_1_MODEL` and corresponding Agent 2/3 settings set initial panel defaults. Edit individual models in the paused session's panel or before creating a request. A failed preferred provider can fall back to the other configured provider. Actual models/providers and fallback warnings are recorded. The UI checks key presence, not authentication, model availability, or credits.

Pause to edit or request recommendations for the two-to-five-member panel. Changing the panel invalidates pending approvals and requires the new panel to review the work. Relevant paper text, source passages, and reasoning are transmitted to configured model providers. Public search queries go to Crossref and source retrieval contacts publishers; source files and transcripts are stored locally.

## Persistence and API compatibility

`scholarship.py` manages sessions and controls; `adaptive.py` routes new work and checks candidate eligibility; `protocol.py` shares evidence and draft preparation and retains the legacy workflow; `evidence.py` handles retrieval, passages, and citation diagnostics; `core.py` owns documents and commits; `providers.py` handles model transport; `server.py` exposes project-scoped APIs.

Adaptive execution adds fields to existing JSON records in SQLite and requires no SQL migration. The existing legacy import retains its backup behavior. Session schema 2 remains readable; new tasks additionally carry `protocol_version: 1`. Historical sessions and saved documents remain inspectable. Pending proposals without the new protocol marker require a fresh revision before saving. Restart recovery marks active work interrupted; continuation is explicit.

Existing project-scoped upload, session, decision, document, source, and audit endpoints remain. `POST /api/sessions/{id}/continue_pending` resumes checkpointed work with a replenished budget; it does not change the objective. Session responses add `phase`, `current_speaker`, `answer_task`, and actual provider metadata. Tasks add evidence preparation, candidate history, issues, mandatory evidence assessment, and an evidence snapshot. Source responses expose retrieval provenance; claim citations add `passage_id` and claims add `kind`.

## Validation

```bash
python3 -m unittest discover -s tests -v
python3 tests/evaluate_workflow.py
npm test
npm run build
```

Tests use temporary databases and mocked model/search/retrieval responses. They cover sequential handoff, exact candidate approval, dissent, missing/invalid evidence assessments, invalid quotations, source changes, stale memory, budget continuation, review coverage, project isolation, and document safety. Browser tests use Chromium and temporary local servers; they skip if Chromium is unavailable.

`python3 check_providers.py` performs an opt-in live provider check; `--models`, `--workflow`, and `--writing-intent` provide additional diagnostics. These use provider quota/credits. Live model quality, real-world source-retrieval coverage, and researcher learning benefits have not been established by the mocked tests.

The original reasoning workflow is an independent adaptation of [Multi-Agent-Reasoning](https://github.com/Skanda-P-R/Multi-Agent-Reasoning/tree/3bf193915b3a557637b7c8e6867e1c9a369bbd0e). UI primitives in `frontend/components/ui/` are adapted from shadcn/ui under the included MIT license.
